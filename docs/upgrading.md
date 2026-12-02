# Upgrading

This page lists what you must change when you move to a newer Quartermaster
release. Each section stands on its own: read the one for your role.

- **[Operators](#deployment)** run the container.
- **[Catalog maintainers](#kit-catalog)** own a kit catalog repository.
- **[Downstream repositories and agents](#repositories-and-agents)** call
  Quartermaster from an `AGENTS.md`-guided coding agent, a hook, or their own
  MCP client.

Every step ends with a **Check** that tells you whether it worked.

## Upgrading from 2026.10.29

This release moves the server to FastMCP 4.2 (MCP Python SDK 2), serves every
kit as an MCP skill, removes the superseded kit-discovery tools and MCP
sampling, and replaces some settings. In short:

| Area | What breaks if you do nothing |
| --- | --- |
| Settings | `QM_SAMPLING_ENABLED` or `QM_CONSERVATIVE_DEFAULT_ENABLED` in a `.env` file stops startup. |
| Settings | `QM_CONSERVATIVE_DEFAULT_ENABLED=false` passed as a container variable is ignored: multi-version kits switch from latest to earliest. |
| MCP tools | Calls to `list_kits`, `select_kits`, `explain_kit_candidate`, `get_kit_outline`, `list_available_traits` and `list_kit_versions` fail. |
| Inference | Clients that relied on MCP sampling now get server-side inference only. |
| `resolve_kits` | `version_advisory.pin_file_hint` is gone (now `pin_hint`); an empty task no longer raises. |
| Kit catalog | Nothing: the on-disk layout is unchanged. A few kits may not be served as skills (see below). |

(deployment)=
### Deployment

#### Step 1: Remove and rename settings

| Before | After |
| --- | --- |
| `QM_SAMPLING_ENABLED=…` | Remove it. To keep LLM-grade trait inference, set `QM_LLM_PROVIDER` (see the operations manual, "Add an external LLM"). |
| `QM_CONSERVATIVE_DEFAULT_ENABLED=true` | `QM_UNPINNED_POLICY=earliest`, or remove it: `earliest` is the default. |
| `QM_CONSERVATIVE_DEFAULT_ENABLED=false` | `QM_UNPINNED_POLICY=latest` |

Look in every place settings come from: the `.env` file, the container's
`environment:` block or `-e` flags, and any orchestrator secrets.

:::{warning}
A removed key behaves differently depending on where it is set. In a `.env`
file it is an unknown key and **stops startup**. As a container environment
variable it is **silently ignored**. That matters for
`QM_CONSERVATIVE_DEFAULT_ENABLED=false`: left as a container variable, kits
that have more than one major switch from their latest to their earliest major
without any error. Replace it with `QM_UNPINNED_POLICY=latest`.
:::

**Check:**

```bash
grep -rnE 'QM_(SAMPLING_ENABLED|CONSERVATIVE_DEFAULT_ENABLED)' \
  .env docker-compose*.yml
```

prints nothing. Also search wherever else you keep the deployment's
configuration.

#### Step 2: Decide on the new optional settings

All of them are optional. Leaving them unset keeps the behaviour described in
the "Default" column.

| Setting | Default | What it does |
| --- | --- | --- |
| `QM_UNPINNED_POLICY` | `earliest` | `earliest` or `latest`: which major a multi-version kit is served at when no pin covers it. |
| `QM_PIN_PROFILES_FILE` | unset | TOML file of server-side pin profiles, matched by a claim of the caller's token. See [Kit version pins](user/version-pins.md#pin-profiles). |
| `QM_KNOWN_TOOLS_FILE` | unset | Text file with one tool ID per line (`#` comments allowed). A kit whose `requires_tools` names an ID not listed gets a catalog warning; the kit still loads. |
| `QM_SKILLS_LISTING` | `none` | `none` or `all`: whether `skills/list` and `resources/list` advertise the kits served as skills. Reading a skill works either way. See [Kits as MCP skills](user/skills.md). |
| `QM_SELECTION` | `traits` | `traits` or `hybrid`: how `resolve_kits` selects kits. `hybrid` retrieves kits by description and, with `QM_LLM_*` set, reranks them; `QM_SELECTION_CANDIDATES` (25) and `QM_SELECTION_MIN_SCORE` (unset) tune it. |
| `QM_MCP_INSTRUCTIONS_FILE` | unset | Markdown file served verbatim as the whole MCP `instructions` text, replacing the bundled text. Nothing is appended, including the hint about the gap-request tools. |
| `QM_ELICITATION_ENABLED` | `true` | Now means: `false` never asks the user a clarifying question. Open questions are returned in the response either way (`needs_clarification`). |

The four `*_FILE` settings are read once at startup: restart the server after
editing the file. A missing, unreadable or malformed file stops startup with
an error that names the setting. An empty value (`QM_PIN_PROFILES_FILE=`)
counts as unset.

In a container, the file must be inside the container. Put it on the `/data`
volume, or bind-mount it read-only:

```bash
-v /srv/qm/pin-profiles.toml:/data/pin-profiles.toml:ro \
-e QM_PIN_PROFILES_FILE=/data/pin-profiles.toml
```

**Check:** for each file you set, `docker exec <container> cat <path>` shows
its content.

#### Step 3: Check the kit catalog

Run the catalog check in [Check the catalog](#check-the-catalog) against the
catalog you mount, with the new image. Fix what it reports before you switch.

**Check:** the script exits with status 0.

#### Step 4: Switch the image and start

Pull the new release and restart the container with your updated settings.

Invalid settings now stop the server at startup with the validation message
(before, the server started and requests failed later). A container that
restarts in a loop right after the upgrade almost always has a leftover or
malformed setting: read the first lines of its log.

**Check:**

```bash
docker logs <container> 2>&1 | grep -i 'validation error'   # nothing
curl -fsS https://qm.example.com/readyz                       # HTTP 200
```

Then let an agent call `resolve_kits` with a short task. The response lists
kits, and each kit carries a `skill` block with a `skill://` URI.

#### Step 5: Know what clients and dashboards see differently

No action is needed for these, but they change what you observe:

- **Two protocol eras.** The server still speaks the session-based MCP
  protocol and now also the sessionless `2026-07-28` protocol, which clients
  built on FastMCP 4 pick by default. It cannot be turned off. On the
  sessionless protocol the server never asks clarifying questions and does not
  deduplicate: `already_delivered` never appears and every `resolve_kits` call
  inlines its `always_load` sections in full.
- **Audit log.** Sessionless calls are logged with `session=None seq=-` and
  produce no `event=initialize` line. Count calls, not sessions, for those
  clients.
- **Idle sessions.** Session-based connections expire after 30 minutes
  without traffic; clients reconnect on their own.
- **Metrics.** `qm.resolve.engine` gains the label `explicit` for calls that
  pass `traits`. `llm` now only appears with `QM_LLM_PROVIDER` set, because
  sampling is gone.
- **Outbound TLS.** HTTPS requests made by the MCP framework itself use the
  operating system's trust store. Quartermaster's own calls to Keycloak still
  follow `QM_TLS_CA_BUNDLE`.

If you build your own image or install extra packages into it: the server
requires `fastmcp>=4.2,<4.3`, and OpenTelemetry moves to 1.45.3. Extra
OpenTelemetry instrumentation packages must match that version.

(kit-catalog)=
### Kit catalog

#### What did not change

The on-disk layout of a catalog is **unchanged**. Quartermaster generates each
skill's `SKILL.md` on the fly from the existing files; you do not add a
`SKILL.md` to a kit.

```text
<kit-name>/
  applicability.json
  CHANGELOG.md
  v1/
    instructions/
      index.toml
      <section>.md
  v2/ ...
```

`applicability.json`, `index.toml`, the section files and the `v<N>/` folders
keep the same fields and rules. A catalog that loaded on 2026.10.29 loads on
this release.

#### What is new or newly constrained

`requires_tools` in `applicability.json` (optional)
: A list of opaque tool IDs an agent needs to act on the kit, such as
  `mail.send` or `github/list_pull_requests`. Each ID is 1 to 200 characters
  of letters, digits and `. _ - / :`, without surrounding spaces, listed once.
  A manifest that breaks these rules is rejected and the kit is dropped from
  selection, with a catalog warning. `resolve_kits` returns the IDs; nothing
  else interprets them.

Every kit major is also an MCP skill
: Each major is served at `skill://v<N>/<kit>/SKILL.md`, with one
  `<section-id>.md` file per section that is not `always_load`. A kit major is
  **not served as a skill** (it still works through `resolve_kits` and
  `get_kit`) when:

  - the kit name is not a valid Agent Skills name: 1 to 64 characters of
    lowercase letters, digits and hyphens, not starting or ending with a
    hyphen, no double hyphen;
  - a section file is named `SKILL.md` (section id `SKILL`);
  - the skill would have more than 512 files or more than 16 MiB.

  A kit whose `applicability.json` is missing or invalid is neither selected
  nor served as a skill.

Skill description
: The skill's `description` is the `summary` of the major's `index.toml` (not
  the one in `applicability.json`), cut to 1024 characters. A longer summary
  does not fail; keep summaries to one sentence anyway.

`metadata.requires-tools`
: When the manifest declares `requires_tools`, the generated `SKILL.md`
  carries them, space-separated.

#### Steps to convert a catalog

1. **Rename kits with invalid skill names.** Only needed for kits the check
   below lists as "not a valid skill name". A rename is a breaking change for
   anyone who pins or names the kit: give it a new name, note the rename in
   both kits' `CHANGELOG.md`, and tell the users of the old name.
2. **Rename any section file `SKILL.md`**, for example to `skill.md` or
   `overview.md`, and update its `file` entry in `index.toml`. A section
   rename is a patch change of the kit.
3. **Split a kit major that exceeds 512 files or 16 MiB** into several kits.
4. **Optionally declare `requires_tools`** in kits whose guidance only works
   with specific tools.
5. **Update the catalog's own agent guidance.** Files such as the catalog's
   `AGENTS.md` that tell authors to call removed tools must use the
   replacements:

   | Before | After |
   | --- | --- |
   | `list_available_traits` (vocabulary) | Run [the catalog check](#check-the-catalog), which prints the vocabulary; `resolve_kits` responses show the matched traits under `inferred_traits`. |
   | `get_kit_outline(name)` | The kit's `index.toml`, or the `fetch_on_demand` list of a `resolve_kits` response. |
   | `list_kits` | `resolve_kits` or `search_kit_content`. |
   | `select_kits` | `resolve_kits(task="", traits={…})` |
   | `explain_kit_candidate` | `resolve_kits(…, include_diagnostics=true)` |
   | `list_kit_versions` | The `v<N>/` folders of the kit. |

6. **Import existing Agent Skills folders**, if you have any, instead of
   converting them by hand:

   ```bash
   docker run --rm --user "$(id -u)" \
     -v "$PWD/kits:/data/kits" -v "$PWD/my-skill:/skill:ro" \
     ghcr.io/exhuma/quartermaster:<release> \
     python -m app.skills_import /skill --kits-root /data/kits
   ```

   The folder name must equal the `name` in its `SKILL.md`. The command creates
   the kit, or with `--major v2` adds that major to an existing kit; it never
   overwrites a major. It imports only Markdown files and prints what to
   review. Fill in the traits of the new `applicability.json`: until then
   `resolve_kits` never selects the kit. See
   [Kits as MCP skills](user/skills.md#importing-an-existing-skill).

**Check:** [the catalog check](#check-the-catalog) exits with status 0, and
this command, run in the catalog repository, prints nothing:

```bash
grep -nE 'list_available_traits|get_kit_outline|list_kits|select_kits|explain_kit_candidate|list_kit_versions' \
  AGENTS.md CLAUDE.md
```

Add any other file that instructs authoring agents to the list. Changelogs and
historical notes may keep the old names.

(check-the-catalog)=
#### Check the catalog

No single command validates a catalog. This script loads every kit the way
the server does and lists every catalog warning and every kit major that is
not served as a skill. Save it as `check_catalog.py` **outside** the catalog:

```python
"""Check a kit catalog the way Quartermaster loads it."""

import json
import logging
import sys

from app import kits
from app.skills.catalog import build_kit_skill
from app.skills.generate import is_major_version, is_skill_name

logging.basicConfig(level=logging.WARNING, format="  %(message)s")

vocab = kits.list_available_traits_v2()
majors = [
    (info.name, version)
    for info in kits.list_all_kits(subject=None)
    for version in info.versions
]
print(f"{len({name for name, _ in majors})} kits, {len(majors)} majors")

print("Catalog warnings:")
for warning in vocab["warnings"]:
    print(f"  {warning['kit']}: {warning['error']}")

print("Not served as skills:")
unserved = 0
for name, version in majors:
    if not is_skill_name(name) or not is_major_version(version):
        print(f"  {name} {version}: not a valid skill name")
        unserved += 1
    elif build_kit_skill(name, version, None) is None:
        unserved += 1  # the reason is logged above

if "--vocabulary" in sys.argv:
    keys = ("languages", "frameworks", "capabilities", "contexts")
    print(json.dumps({key: vocab[key] for key in keys}, indent=2))

sys.exit(1 if vocab["warnings"] or unserved else 0)
```

Run it with the new image against the catalog folder (the one that holds the
kit directories):

```bash
docker run --rm -i \
  -v /path/to/catalog/kits:/data/kits:ro \
  -e QM_KEYCLOAK_URL=https://auth.example.com \
  -e QM_KEYCLOAK_REALM=placeholder \
  -e QM_RESOURCE_BASE_URL=http://localhost:8000 \
  ghcr.io/exhuma/quartermaster:<release> \
  python - < check_catalog.py
```

The Keycloak values are placeholders: the script contacts nothing. Add
`--vocabulary` after `python -` to print the trait vocabulary.

A clean catalog prints:

```text
45 kits, 48 majors
Catalog warnings:
Not served as skills:
```

Each problem appears as one line naming the kit, followed by the server's
reason, for example:

```text
  kit 'example' v1 is not served as a skill: kit 'example' v1: section file
  'SKILL.md' collides with another skill file
```

#### Example: one converted kit

A kit before the upgrade, unchanged on disk except for the optional
`requires_tools` line added to its manifest:

```text
release-notes/
  applicability.json
  CHANGELOG.md
  v1/instructions/index.toml
  v1/instructions/invariant.md
  v1/instructions/template.md
```

`applicability.json` (the last field is new and optional):

```json
{
  "kit_type": "module",
  "summary": "Writing user-facing release notes from merged changes.",
  "domains": ["release-notes"],
  "languages": [],
  "frameworks": [],
  "contexts": ["release"],
  "requires": {"languages": [], "frameworks": [],
               "capabilities": ["release-notes"], "contexts": []},
  "excludes": {"languages": [], "frameworks": [],
               "capabilities": [], "contexts": []},
  "optional_signals": ["changelog"],
  "related_kits": [],
  "priority": 50,
  "requires_tools": ["github/list_pull_requests"]
}
```

`v1/instructions/index.toml` (unchanged):

```toml
summary = "Write release notes that explain a release to its users."

[[sections]]
file = "invariant.md"
title = "Invariants"
gloss = "Rules every release note follows."
always_load = true

[[sections]]
file = "template.md"
title = "Template"
gloss = "A copy-paste skeleton for one release."
always_load = false
```

`CHANGELOG.md` gets a patch entry for the manifest change:

```markdown
## v1.0.1

- Declare the GitHub tool the kit relies on (`requires_tools`).
```

The server then serves `skill://v1/release-notes/SKILL.md`:

```markdown
---
name: "release-notes"
description: "Write release notes that explain a release to its users."
metadata:
  version: "v1"
  requires-tools: "github/list_pull_requests"
---

## Invariants

- Write for users, not for reviewers.
- One paragraph per theme.

## More in this skill

Read a file of this skill when the task reaches its topic:

- [Template](template.md): A copy-paste skeleton for one release.
```

and `skill://v1/release-notes/template.md` with the text of `template.md`.

(repositories-and-agents)=
### Repositories and agents

#### The MCP tool set

| Before | After |
| --- | --- |
| `select_kits(traits…)` | `resolve_kits(task="", traits={"languages": […], "frameworks": […], "capabilities": […], "contexts": […]})`. Nothing is inferred and nobody is asked; the response reports `engine: "explicit"`. A non-empty `task` only ranks the `fetch_on_demand` sections. |
| `explain_kit_candidate` | `resolve_kits(…, include_diagnostics=true)`: per-kit score and reasons. |
| `get_kit_outline` | The `fetch_on_demand` list of `resolve_kits`, and the kit's skill files. The `version_advisory` is on the `resolve_kits` kit entry. |
| `list_kit_versions` | `skills/list` when the operator sets `QM_SKILLS_LISTING=all`, or `version_advisory.available_versions`. |
| `list_kits` | `resolve_kits` or `search_kit_content`. |
| `list_available_traits` | The `inferred_traits` of a `resolve_kits` response. |
| `resolve_kits`, `get_kit`, `search_kit_content`, `compare_kit_versions`, `list_prompts`, `get_prompt`, gap, memory, evaluation and catalog-prompt tools | Unchanged names. `search_kit_content` hits gain `skill` and `uri` fields. |

#### Step 1: Update `AGENTS.md` / `CLAUDE.md`

The recommended one-line guidance names no tools and stays valid:

```md
When quartermaster is available, treat its published trait vocabulary and
bootstrap guidance as the source of truth for kit discovery; normalize user
intent to supported traits before selection and retry when coverage is low.
```

If the file names removed tools, replace them using the table above, or
replace the whole block with the current one from
[Downstream agent guidance](user/downstream-agent-guidance.md).

**Check:** run in the repository root:

```bash
grep -rnE 'list_kits|select_kits|explain_kit_candidate|get_kit_outline|list_available_traits|list_kit_versions|pin_file_hint' \
  AGENTS.md CLAUDE.md .github .claude .vscode .cursor 2>/dev/null
```

prints nothing.

#### Step 2: Claude Code hooks

The hook scripts copied into `.claude/hooks/` (`qm-prompt-reminder.sh`,
`qm-edit-reminder.sh`, `qm-record-resolve.sh`) and their `.claude/settings.json`
entries need no change: they match `mcp__quartermaster__resolve_kits`, which
still exists. The matcher contains the server name from the client
configuration, so it only fires if the server is registered as
`quartermaster`.

**Check:** `grep -n 'mcp__' .claude/settings.json` shows
`mcp__quartermaster__resolve_kits`, and `claude mcp list` shows a server named
`quartermaster`.

#### Step 3: Tool allow-lists

Any list of allowed tool names must drop the removed names. That includes
Claude Code `permissions.allow` entries such as
`mcp__quartermaster__list_kits`, the `tools:` list of a VS Code Copilot custom
agent or chat mode (for example `quartermaster/select_kits`), and the tool
filters of other MCP clients. Allowing a removed name is harmless but
misleading; relying on one fails.

**Check:** the grep from step 1 prints nothing.

#### Step 4: `.quartermaster.toml`

The file format is unchanged (`schema = 1`, `project_id`, `[kits]`). It is now
one way to supply pins: agents without a repository pass the same pins from
their system prompt. Agents still read the file and pass its `[kits]` map as
`resolve_kits(pins=…)` or `get_kit(pin=…)`.

Code that reads `version_advisory.pin_file_hint` must read `pin_hint`:

```json
"pin_file_hint": {"path": ".quartermaster.toml", "table": "kits",
                  "key": "module-auth-oidc"}
```

becomes

```json
"pin_hint": {
  "key": "module-auth-oidc",
  "resolve_kits": "pins={\"module-auth-oidc\": \"<major>\"}",
  "get_kit": "pin=\"<major>\"",
  "note": "Pass the chosen major on every call. …"
}
```

**Check:** the grep from step 1 finds no `pin_file_hint`.

#### Step 5: Code that calls `resolve_kits` directly

Only relevant for your own MCP client code or agent platforms:

- **Empty task.** `resolve_kits(task="")` without `traits` no longer raises.
  It returns no kits and `needs_clarification.reason == "empty_task"`. Code
  that caught the error must check that field.
- **Open questions as data.** Every response carries `needs_clarification`
  (`null`, or `{reason, question, missing}` with reason `empty_task` or
  `low_confidence`) and `pending_decisions` (one `{kit, action_required}` per
  kit whose `version_advisory` awaits a decision). See
  [See what Quartermaster did](user/diagnostics.md#what-is-still-open).
- **Non-interactive calls.** Pass `interactive=false` so the server never asks
  the user during that call. A call can only turn asking off, never on.
- **Deduplication.** On the sessionless protocol `already_delivered` never
  appears. Compare the `sha256:` digests in each kit's
  `skill.resources` with the files you already hold instead.
- **Skills.** Each kit carries `skill: {uri, resources: [{uri, digest}]}`.
  Clients that support MCP resources can read those URIs instead of calling
  `get_kit`. Reading a skill file in a session counts as delivered for later
  `resolve_kits` calls in that session.
- **Sampling.** The server no longer asks the client's LLM to infer traits.
  Nothing to change in the client; inference quality depends on the server's
  configuration.

**Check:** a `resolve_kits` call from your client returns kits with a `skill`
block, and `resolve_kits(task="")` returns `needs_clarification` instead of an
error.
