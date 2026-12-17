# Upgrading

This page lists what you must change when you move to a newer Quartermaster
release. Each section stands on its own: read the one for your role.

- **[Operators](#upgrade-operators-context)** run the container.
- **[Catalog maintainers](#upgrade-catalog-context)** own a kit catalog
  repository.
- **[Downstream repositories and agents](#upgrade-agents-context)** call
  Quartermaster from an `AGENTS.md`-guided coding agent, a hook, or their own
  MCP client.

Every step ends with a **Check** that tells you whether it worked.

## Upgrading from 2026.12.10

This release lets a caller say what its project or team does, so a catalog
that serves several domains can rank the right kits first. Nothing breaks if
you do nothing: without a context, selection is unchanged. In short:

| Area | What changes |
| --- | --- |
| `resolve_kits` | Takes an optional `context`. Without one, the first call of each session also returns `needs_clarification` with reason `no_context`; the kits come back as before. |
| `AGENTS.md` | The recommended Quartermaster section gains a `Context:` line. The `integrate_project` prompt installs and upgrades it. |
| Kit catalog | Optional `domains.toml` and `domains` tags. |
| Settings | New, optional: `QM_CONTEXT_PROFILES_FILE`, `QM_DOMAIN_MIN_SCORE`, `QM_DOMAIN_MAX_GAP`, `QM_DOMAIN_BOOST_WEIGHT`. |
| Metrics | `qm.resolve.calls` gains the label `context_source`. |

(upgrade-operators-context)=
### Operators

No step is required. Optional settings:

| Setting | Default | Purpose |
| --- | --- | --- |
| `QM_CONTEXT_PROFILES_FILE` | unset | TOML file that gives callers a default context by a claim of their token, for agents without a repository. |
| `QM_DOMAIN_MIN_SCORE` | `0.58` | Cosine similarity a context must reach against a domain description. |
| `QM_DOMAIN_MAX_GAP` | `0.05` | How far below the best domain another domain may lie and still match. |
| `QM_DOMAIN_BOOST_WEIGHT` | `0.05` | Weight of the boost for the kits that fit the context. `0` turns it off. |

The settings only act when the catalog declares domains. See the operations
manual, "Caller context and domains", for a profile file example.

Dashboards: the counter `qm.resolve.calls` has a new label, `context_source`
(`none`, `agent`, `profile` or `both`). Sums over the other labels are
unchanged. The share of calls with `context_source="none"` shows how many
agents still pass no context.

**Check:** call `resolve_kits` with `include_diagnostics=true` and a
`context`. The diagnostics show `context_source: agent` and the matched
`domains` (empty when the catalog declares none).

(upgrade-catalog-context)=
### Catalog maintainers

No step is required. A catalog without `domains.toml` behaves as before.

Where one catalog serves several audiences and the same task needs different
kits:

1. Add a `domains.toml` at the root of the catalog with one `[domains.<id>]`
   and a `description` per domain.
2. Tag each kit major that is made for some domains with `domains = ["<id>"]`
   in its `instructions/index.toml`. Leave general kits untagged: an untagged
   kit fits every domain.
3. Where two kits overlap in wording, rewrite the `summary` of each to state
   who the kit is for.
4. Add the `context` an agent would pass to the cases of your
   `eval-cases.yaml`, one case per domain for the same task.

**Check:** `python -m app.catalog_check --kits-root /data/kits` reports no
`unknown-domain` error, and the evaluation (`--selection`) shows `ordered`
near 100 %. See [Authoring kits](user/authoring-kits.md) and [Evaluating
kits](user/evaluating-kits.md).

(upgrade-agents-context)=
### Repositories and agents

#### Step 1: Add the Context line to the Quartermaster section

The server now asks for a context once per session. The agent finds the
section in `AGENTS.md`, infers a context when there is none and offers to write
the upgraded section after the person agrees, using the `integrate_project`
prompt. To do it by hand, replace the old paragraph with the section below and
fill in the `Context:` line.

| Before | After |
| --- | --- |
| When Quartermaster is available, call its `resolve_kits` tool with a plain-language description of each task as the source of truth for kit discovery; when it matches nothing, add detail to the description and retry. | ## Quartermaster<br><br>When Quartermaster is available, call its `resolve_kits` tool with a plain-language description of each task as the source of truth for kit discovery, and pass the context below as `context`; when it matches nothing, add detail to the description and retry.<br><br>Context: one to three sentences on what this project or team does, its domain, who uses it, and its main stack |

The current section is on the *Connect* page and in [Downstream agent
guidance](user/downstream-agent-guidance.md). Keep any lines of your own that
sit next to the old paragraph.

**Check:** run in the repository root:

```bash
grep -n '^Context:' AGENTS.md CLAUDE.md 2>/dev/null
```

prints the line you filled in.

#### Step 2: Update the Claude Code prompt hook

If you installed the hooks from the *Connect* page, replace
`.claude/hooks/qm-prompt-reminder.sh` with the current script. It reminds the
agent to pass `context`.

**Check:** `grep -c 'context=' .claude/hooks/qm-prompt-reminder.sh` prints `1`.

#### Step 3: Agents without a repository

An agent without an `AGENTS.md` (a chat agent, a scheduled job) gets the
question on its first call of each session. Put the context into its system
prompt and have it pass `context`, or ask the operator for a context profile.

## Upgrading from 2026.10.29

This release moves the server to FastMCP 4.2 (MCP Python SDK 2), serves every
kit as an MCP skill, selects kits by their descriptions instead of the trait
vocabulary, removes the superseded kit-discovery tools, MCP sampling and
per-user memory, and replaces some settings. In short:

| Area | What breaks if you do nothing |
| --- | --- |
| Settings | `QM_SAMPLING_ENABLED`, `QM_CONSERVATIVE_DEFAULT_ENABLED`, `QM_EMBEDDINGS_TOP_K_PER_CATEGORY`, `QM_GAP_*` or `QM_USER_MEMORY_*` in a `.env` file stops startup. |
| Settings | Kits with several majors are served at their newest major instead of their earliest, unless pinned. To keep the old behaviour, set `QM_UNPINNED_POLICY=earliest`. |
| Sign-in | The `QM_KEYCLOAK_*` settings are replaced and an audience is required: without the new settings the server does not start, and tokens without the audience are rejected. |
| App tokens | Tokens stop working when their owner has not signed in for 30 days. |
| Selection | `resolve_kits` matches the task against each kit's description (the `summary` of its `index.toml` and its section titles and glosses). A kit with a vague summary is selected less often. |
| MCP tools | Calls to `list_kits`, `select_kits`, `explain_kit_candidate`, `get_kit_outline`, `list_available_traits`, `list_kit_versions`, `get_my_memory` and `reset_my_memory` fail. The gap tools reject `discovered_traits`. |
| `resolve_kits` | Only the first kit is inlined; the others are pointers (`description` replaces `summary`, `skill` is a URI string without digests), and `fetch_on_demand` and `already_delivered` hold ids and titles only. `inferred_traits` is gone; `needs_clarification` loses `missing`; `version_advisory` is replaced by a short `version_note`; an empty task no longer raises. |
| Kit catalog | The trait keys of `applicability.json` have no effect and raise a catalog warning; the file is optional. A few kits may not be served as skills (see below). |
| Metrics | The delivery and trait-era selection metrics are replaced by offer and fetch metrics; dashboards and alerts on the old names go empty. The in-app Metrics history restarts. |

(deployment)=
### Deployment

#### Step 1: Remove and rename settings

| Before | After |
| --- | --- |
| `QM_SAMPLING_ENABLED=…` | Remove it. To let an LLM rerank the selected kits, set `QM_LLM_PROVIDER` (see the operations manual, "Add an external LLM"). |
| `QM_CONSERVATIVE_DEFAULT_ENABLED=true`, or never set | `QM_UNPINNED_POLICY=earliest` to keep serving the oldest major; otherwise remove it. |
| `QM_CONSERVATIVE_DEFAULT_ENABLED=false` | Remove it: `latest` is the default. |
| `QM_EMBEDDINGS_TOP_K_PER_CATEGORY=…` | Remove it: there are no trait categories any more. |
| `QM_GAP_DETECTION_ENABLED=…`, `QM_GAP_RECALL_MIN_SCORE=…`, `QM_GAP_LEXICAL_MIN_OVERLAP=…` | Remove them. A gap is now reported when no kit matches the task: with embeddings, only when the LLM rerank rejects every kit. |
| `QM_USER_MEMORY_*` (all eight) | Remove them. Per-user memory is gone; the file `QM_USER_MEMORY_STORE_PATH` pointed to is no longer read and can be deleted. |

Look in every place settings come from: the `.env` file, the container's
`environment:` block or `-e` flags, and any orchestrator secrets.

:::{warning}
A removed key behaves differently depending on where it is set. In a `.env`
file it is an unknown key and **stops startup**. As a container environment
variable it is **silently ignored**. That matters for
`QM_CONSERVATIVE_DEFAULT_ENABLED=true`: left as a container variable, kits that
have more than one major switch to their newest major without any error.
Replace it with `QM_UNPINNED_POLICY=earliest` to prevent that.
:::

**Check:**

```bash
grep -rnE 'QM_(SAMPLING_ENABLED|CONSERVATIVE_DEFAULT_ENABLED|EMBEDDINGS_TOP_K|GAP_|USER_MEMORY_)' \
  .env docker-compose*.yml
```

prints nothing. Also search wherever else you keep the deployment's
configuration.

#### Step 1b: Connect the identity provider

| Before | After |
| --- | --- |
| `QM_KEYCLOAK_URL=https://auth.example.com` and `QM_KEYCLOAK_REALM=company` | `QM_OIDC_ISSUER=https://auth.example.com/realms/company` |
| `QM_KEYCLOAK_AUDIENCE=…` (optional) | `QM_OIDC_AUDIENCE=…` (required) |
| `QM_WEBUI_KEYCLOAK_CLIENT_ID=…` | `QM_WEBUI_OIDC_CLIENT_ID=…` |

Leave `QM_OIDC_USER_ID_CLAIM` unset: users keep their ids, roles, private kits
and app tokens.

:::{warning}
Left as a container variable, `QM_WEBUI_KEYCLOAK_CLIENT_ID` is silently ignored
and the web UI signs in as `quartermaster-webui`.
:::

If you had no audience set, add it to your Keycloak tokens **before** you
switch; the old release ignores it:

1. *Client scopes → Create client scope*: name `quartermaster`, type *Default*.
2. In the new scope, *Mappers → Configure a new mapper → Audience*: set
   *Included Custom Audience* to `quartermaster` and *Add to access token* on.
3. In every existing client that calls Quartermaster (web UI, MCP clients,
   service accounts), *Client scopes → Add client scope*: add `quartermaster`
   as *Default*. This includes clients that send `X-Client-Id` and
   `X-Client-Secret`.
4. Set `QM_OIDC_AUDIENCE=quartermaster`.

**Check:** in each of these clients, *Client scopes → Evaluate → Generated
access token* shows `quartermaster` in `aud`.

`GET /api/integration` returns `oidc_issuer` instead of `keycloak_issuer` and
`keycloak_realm`, and no longer lists the provider's endpoints.

#### Step 2: Decide on the new optional settings

All of them are optional. Leaving them unset keeps the behaviour described in
the "Default" column.

| Setting | Default | What it does |
| --- | --- | --- |
| `QM_UNPINNED_POLICY` | `latest` | `latest` or `earliest`: which major a multi-version kit is served at when no pin covers it. |
| `QM_PIN_PROFILES_FILE` | unset | TOML file of server-side pin profiles, matched by a claim of the caller's token. See [Kit version pins](user/version-pins.md#pin-profiles). |
| `QM_KNOWN_TOOLS_FILE` | unset | Text file with one tool ID per line (`#` comments allowed). A kit whose `requires_tools` names an ID not listed gets a catalog warning; the kit still loads. |
| `QM_SKILLS_LISTING` | `none` | `none` or `all`: whether `skills/list` and `resources/list` advertise the kits served as skills. Reading a skill works either way. See [Kits as MCP skills](user/skills.md). |
| `QM_SELECTION_MIN_SCORE` | `0.55` | The similarity to the task that the best kit must reach. Below it `resolve_kits` lists the kits without inlining any and reports `confidence: "low"`. The value belongs to the embedding model; `0` turns it off. See [Weak matches](#weak-matches). |
| `QM_SELECTION_CANDIDATES` | `25` | With `QM_LLM_*` set, how many of the retrieved kits the LLM reranks. |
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
kits, and each kit carries a `skill://` URI under `skill`.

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
- **Selection engine.** The `engine` label of `qm.resolve.calls` and the
  `engine` diagnostic read `hybrid` (keywords and embeddings), `bm25`
  (keywords only: no embedding model, or the startup warmup has not finished)
  or either with `+rerank` (`QM_LLM_*` set). `llm`, `embedding` and `lexical`
  no longer appear. The `resolve.infer` span is gone; `resolve.select` carries
  the engine.
- **Metrics measure offers and fetches.** The metrics now answer whether
  selection offers the kits agents go on to fetch (see
  [Observability](operator/observability.md)). Rebuild dashboards and alerts
  on the old names:

  | Removed | Use instead |
  | --- | --- |
  | `qm.resolve.engine`, `qm.resolve.confidence`, `qm.resolve.coverage`, `qm.resolve.broadening_recommended` | `qm.resolve.calls` with its `engine`, `confidence` and `needs_clarification` labels; `qm.gap.detected` for resolves that found no kit. |
  | `qm.resolve.delivered_tokens`, `qm.resolve.offered_tokens`, `qm.resolve.suppressed_tokens` | `qm.resolve.response_tokens`: the size of the whole response. |
  | `qm.kit.deliveries`, `qm.kit.delivered_tokens` | `qm.kit.offers` (by `kit`, `rank`) and `qm.kit.fetches` (by `kit`, `via`, `offered_rank`). |
  | `qm.section.deliveries` | `qm.section.fetches` (still opt-in with `QM_METRICS_SECTION_LEVEL`). |
  | `qm.trait.matched`, the `domain` attribute | Nothing: there are no traits or domains. |

  New: `qm.resolve.candidates`, `qm.resolve.kits` and `qm.rerank.duration`.
  `qm.catalog.*` gauges describe the whole catalog.
- **Service name.** `OTEL_SERVICE_NAME` and `OTEL_RESOURCE_ATTRIBUTES` now
  override `service.name`, which was always `quartermaster`. If you set another
  name, telemetry arrives under that name from now on.
- **In-app Metrics page.** The local metrics database drops its resolve and
  delivery history on the first start and records offers and fetches from
  then on; version adoption and tool latency keep theirs. The page shows
  *Selection quality* (the production recall proxy, misses and the ranks
  fetched kits were offered at), *Offered vs fetched per kit* (kits never
  offered included), *Response tokens* and a reworked *Selection health*
  instead of *Kit usage*, *Tokens sent to clients* and the confidence and
  coverage figures. `GET /api/metrics/overview` changes to match:
  `kit_usage` becomes `kit_selection`, `selection_quality` is new, and
  `tokens_timeseries` and `resolve_health` carry the new figures.
- **App tokens end with their owner.** An app token is rejected once its owner
  has not signed in through the identity provider for 30 days
  (`QM_APP_TOKEN_MAX_ABSENCE_DAYS`); signing in again reactivates it. For
  existing tokens the 30 days start with the first start of this release. Tell
  people who only use app tokens, and check who owns the token of your metrics
  scraper. An app token can no longer create app tokens (HTTP 403).
- **Warmup.** The startup warmup embeds one document per public kit major;
  `qm.embeddings.warmup_docs_*` count those documents.
- **Outbound TLS.** HTTPS requests made by the MCP framework itself use the
  operating system's trust store. Quartermaster's own calls to the identity
  provider still follow `QM_TLS_CA_BUNDLE`.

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
  applicability.json     (now optional)
  CHANGELOG.md
  v1/
    instructions/
      index.toml
      <section>.md
  v2/ ...
```

`index.toml`, the section files and the `v<N>/` folders keep the same fields
and rules. A catalog that loaded on 2026.10.29 loads on this release; its
trait keys raise a warning (see [Remove the trait
keys](#remove-the-trait-keys)).

#### What is new or newly constrained

Kits are selected by their descriptions
: `resolve_kits` no longer maps a task onto a trait vocabulary. It matches the
  task against one text per kit major: the kit name, the `summary` of the
  major's `index.toml`, and one `title: gloss` line per section, by keyword
  and by meaning, and optionally lets an LLM rerank the result. The summary is
  now the most important text of a kit. On a corpus of realistic tasks this
  found an expected kit in the top five for 71 % of tasks, against 45 % for
  the trait vocabulary.

`applicability.json` is optional
: Its only keys are `always_select` and `requires_tools`; a kit without the
  file gets `always_select: false` and no tools. Every other key is ignored
  and reported (see [Remove the trait keys](#remove-the-trait-keys)).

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

  A kit whose `applicability.json` is invalid is neither selected nor served
  as a skill.

Skill description
: The skill's `description` is the `summary` of the major's `index.toml`, cut
  to 1024 characters. It is the same text `resolve_kits` selects by and
  returns as the kit's `summary`. A longer summary does not fail; keep
  summaries to one sentence anyway.

`metadata.requires-tools`
: When the manifest declares `requires_tools`, the generated `SKILL.md`
  carries them, space-separated.

(remove-the-trait-keys)=
#### Remove the trait keys

These keys of `applicability.json` have no effect any more: `kit_type`,
`summary`, `domains`, `languages`, `frameworks`, `contexts`, `requires`,
`excludes`, `optional_signals`, `related_kits` and `priority`. A kit that
still has them loads and is selected normally, but every kit with such keys
is named in one catalog warning, which `resolve_kits` returns in `warnings`:

```text
applicability.json of 45 kit(s) (module-a, module-b, … and 40 more) has keys
with no effect: contexts, domains, …; remove them: kits are selected by their
descriptions (see 'Upgrading', kit catalog: remove the trait keys)
```

The server logs one line per kit with its own keys. Saving a kit's
applicability in the web UI, or a `PUT /api/kits/{name}/applicability`,
rejects these keys, so clean the files before you edit them that way.

Before:

```json
{
  "kit_type": "module",
  "summary": "OIDC login for Vue single-page apps.",
  "domains": ["authentication"],
  "languages": ["typescript"],
  "frameworks": ["vue"],
  "contexts": ["frontend"],
  "requires": {"languages": [], "frameworks": ["vue"],
               "capabilities": [], "contexts": []},
  "excludes": {"languages": [], "frameworks": [],
               "capabilities": [], "contexts": []},
  "optional_signals": ["pkce", "oidc-client-ts"],
  "related_kits": ["module-auth-oidc"],
  "priority": 60,
  "always_select": false,
  "requires_tools": []
}
```

After: delete the file. Keep it only for a key that is not the default:

```json
{"always_select": true}
```

1. **Delete the trait keys** from every `applicability.json`. Delete the file
   when nothing is left (`always_select` false, no `requires_tools`).
2. **Review each major's `index.toml` summary**: it is now the only
   description `resolve_kits` and skills clients see. Words that lived only in
   `domains`, `frameworks` or `optional_signals` (for example `pkce` or
   `oidc-client-ts` above) are no longer matched; move the ones a user would
   say into the summary or a section gloss. Write the summary as one sentence
   (≤ ~150 characters) that says what the kit is for, in the words of the
   tasks it should serve: "OIDC login for Vue single-page apps with
   oidc-client-ts and PKCE" rather than "Auth guidance". Name the language,
   framework or tool when the kit is specific to one; say what it does *not*
   cover when a sibling kit does.
3. **Give every section a purpose-written gloss.** Section titles and glosses
   are part of the description; a bare `Overview` adds nothing.
4. **Keep `always_select` for kits no task would describe**, such as
   catalog-wide principles. They are appended to every answer, so keep that
   list short.
5. **Bump each kit's version** as your catalog's rules require for metadata
   changes (usually a patch entry in `CHANGELOG.md`).
6. **Update an `eval-cases.yaml`**, if the catalog has one: the trait lists
   under `expect.include` and `expect.forbid` are ignored; only
   `kits_include` and `kits_forbid` are checked. The catalog evaluation now
   runs one self-probe per kit major (case ids `self-probe::<kit>@<vN>`
   instead of `catalog::<kit>`), so capture a new baseline before you diff.

**Check:** [the catalog check](#check-the-catalog) prints no warning ending in
"remove the trait keys", and the [catalog evaluation](user/evaluating-kits.md)
reports no `missing-kit` for the kits whose summaries you changed.

#### Steps to convert a catalog

1. **Rename kits with invalid skill names.** Only needed for kits the check
   below lists as "not a valid skill name". A rename is a breaking change for
   anyone who pins or names the kit: give it a new name, note the rename in
   both kits' `CHANGELOG.md`, and tell the users of the old name.
2. **Rename any section file `SKILL.md`**, for example to `skill.md` or
   `overview.md`, and update its `file` entry in `index.toml`. A section
   rename is a patch change of the kit.
3. **Split a kit major that exceeds 512 files or 16 MiB** into several kits.
4. **Remove the trait keys and review the summaries**, as described in
   [Remove the trait keys](#remove-the-trait-keys). Optionally declare
   `requires_tools` in kits whose guidance only works with specific tools.
5. **Update the catalog's own agent guidance.** Files such as the catalog's
   `AGENTS.md` that tell authors to call removed tools must use the
   replacements:

   | Before | After |
   | --- | --- |
   | `list_available_traits` (vocabulary) | Nothing: there is no vocabulary. Kits are selected by their descriptions. |
   | `get_kit_outline(name)` | The kit's `index.toml`, or the `fetch_on_demand` list of a `resolve_kits` response. |
   | `list_kits` | `resolve_kits` or `search_kit_content`. |
   | `select_kits` | `resolve_kits(task="…")` with a plain-language task. |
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
   review; the skill's `description` becomes the summary `resolve_kits`
   selects by, so check that it says what the kit is for. See
   [Kits as MCP skills](user/skills.md#importing-an-existing-skill).

**Check:** [the catalog check](#check-the-catalog) exits with status 0, and
this command, run in the catalog repository, prints nothing:

```bash
grep -nEi 'list_available_traits|get_kit_outline|list_kits|select_kits|explain_kit_candidate|list_kit_versions|trait' \
  AGENTS.md CLAUDE.md
```

Add any other file that instructs authoring agents to the list. Changelogs and
historical notes may keep the old names.

(check-the-catalog)=
#### Check the catalog

`python -m app.catalog_check` loads every kit the way the server does and
needs nothing but the catalog folder (no identity provider, no embeddings
model, no network). Run it with the new image against the folder that holds
the kit directories:

```bash
docker run --rm \
  -v /path/to/catalog/kits:/data/kits:ro \
  ghcr.io/exhuma/quartermaster:<release> \
  python -m app.catalog_check --kits-root /data/kits
```

It exits with status 1 when a kit major fails to load or is not served as a
skill (invalid name, a section named `SKILL`, more than 512 files or 16 MiB,
an invalid manifest); each error names the kit, the major and the server's
reason. It also warns about manifest keys with no effect (the trait keys),
`requires_tools` unknown to `QM_KNOWN_TOOLS_FILE` (set it to check), and
descriptions that are very short or cut at 1024 characters. Two quality
checks warn too, and fail the run with `--strict`: every kit must be found in
the top 3 by the task derived from its own description, and no two kits may
have near-duplicate descriptions. See [Authoring
kits](user/authoring-kits.md#check-the-catalog) for the details and a CI
step. A clean catalog prints:

```text
45 kits, 48 majors
Errors: 0
Warnings: 0
```

#### Example: one converted kit

A kit after the upgrade: its manifest lost the trait keys and keeps only the
new, optional `requires_tools`:

```text
release-notes/
  applicability.json
  CHANGELOG.md
  v1/instructions/index.toml
  v1/instructions/invariant.md
  v1/instructions/template.md
```

`applicability.json`:

```json
{"requires_tools": ["github/list_pull_requests"]}
```

`v1/instructions/index.toml` (unchanged: its summary already says what the
kit is for):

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

- Drop the trait keys from `applicability.json`.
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
| `select_kits(traits…)` | `resolve_kits(task="…")`: describe the task in plain words, naming the language, framework or capability you know. |
| `explain_kit_candidate` | `resolve_kits(…, include_diagnostics=true)`: per-kit score and reasons. |
| `get_kit_outline` | The kit's `SKILL.md` (it links every section with its gloss), or the `fetch_on_demand` list of the inlined `resolve_kits` kit. |
| `list_kit_versions` | `skills/list` when the operator sets `QM_SKILLS_LISTING=all`, or the kit's `version_note` in `resolve_kits`. |
| `list_kits` | `resolve_kits` or `search_kit_content`. |
| `list_available_traits` | None: there is no trait vocabulary. |
| `get_my_memory`, `reset_my_memory` (and `GET`/`DELETE /api/me/memory`) | None: per-user memory is gone. |
| `check_existing_gap_issue`, `request_clarification_or_addition` | Unchanged names; the `discovered_traits` argument is gone. Put such context into `details`. |
| `resolve_kits`, `get_kit`, `search_kit_content`, `compare_kit_versions`, `list_prompts`, `get_prompt`, evaluation and catalog-prompt tools | Unchanged names. `search_kit_content` hits gain `skill` and `uri` fields and match the kit name, summary and sections only. The canned prompt `trait_selection_bootstrap` is gone. |

#### Step 1: Update `AGENTS.md` / `CLAUDE.md`

The recommended one-line guidance used to point agents at the trait
vocabulary, which no longer exists. Replace it:

| Before | After |
| --- | --- |
| When quartermaster is available, treat its published trait vocabulary and bootstrap guidance as the source of truth for kit discovery; normalize user intent to supported traits before selection and retry when coverage is low. | When Quartermaster is available, call its `resolve_kits` tool with a plain-language description of each task as the source of truth for kit discovery; when it matches nothing, add detail to the description and retry. |

If the file names removed tools or prompts, replace them using the table
above, or replace the whole block with the current one from
[Downstream agent guidance](user/downstream-agent-guidance.md).

**Check:** run in the repository root:

```bash
grep -rnEi 'list_kits|select_kits|explain_kit_candidate|get_kit_outline|list_available_traits|list_kit_versions|pin_file_hint|my_memory|trait' \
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

The web UI used to register the server as `instructions` in its
Claude Code, VS Code and opencode snippets, so hooks copied from the same page
never fired. The snippets now use `quartermaster`. If you copied an old
snippet, rename the server entry: `claude mcp remove instructions` and
`claude mcp add --transport http quartermaster <url>`, or the key in
`.vscode/mcp.json` and the opencode configuration (opencode then needs
`opencode mcp auth quartermaster`). Rename the server in any `permissions`
entry or hook matcher that refers to `mcp__instructions__*` as well.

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

Entries are now only needed for kits you want to hold at a version: kits
without one follow the newest. Keep the entries you have.

Code that reads `version_advisory` must be changed. The response now carries a
one-sentence `version_note` on the kit and, at the top level, `version_report`:
what the agent should tell the user after its work. For the changes between two
majors, call `compare_kit_versions`.

**Check:** `grep -rn 'version_advisory'` finds nothing in your code and prompts.

#### Step 5: Code that calls `resolve_kits` directly

Only relevant for your own MCP client code or agent platforms:

- **Empty task.** `resolve_kits(task="")` no longer raises.
  It returns no kits and `needs_clarification.reason == "empty_task"`. Code
  that caught the error must check that field.
- **Selection by description.** `inferred_traits` is gone from the response,
  and with it trait `provenance` under diagnostics. `confidence` is `medium`
  when a kit matched the task and `low` when none did or when the match is
  weak: the kits are then listed but none is inlined. With
  `include_diagnostics=true`, `engine` reads `hybrid`, `bm25` or either with
  `+rerank`, and each kit's `reasons` its retrieval ranks (`bm25:#2`,
  `embedding:#1`, `rerank:#1`). A `gap` block appears when no kit matched,
  without `discovered_traits` and `recall_score`.
- **No `broaden`.** The `broaden` argument and the `broadening_recommended`
  field are gone. A call that still passes `broaden` fails: remove it.
- **A smaller response.** A default response shrinks from about 12 800 to
  about 1 700 tokens. Each kit carries `name`, `version`, `description`
  (was `summary`: the served major's `index.toml` summary) and `skill`,
  plus `always_select: true`, `requires_tools` and `version_note` when
  they apply. Only the first kit also carries `always_load_markdown` and
  `fetch_on_demand`; code that read those fields from every kit must read
  the other kits' `SKILL.md` (or call `get_kit(name)`) when it needs them.
  `fetch_on_demand` entries are `{id, title}` (no `gloss`: `SKILL.md` has
  it), and `already_delivered` is a list of section ids (no `title` or
  `note`). `always_select` kits are appended as pointers and never inlined
  unless retrieval ranks them first; read them once per conversation.
- **Open questions as data.** Every response carries `needs_clarification`
  (`null`, or `{reason, question}` with reason `empty_task` or
  `no_match`). See
  [See what Quartermaster did](user/diagnostics.md#what-is-still-open).
- **Non-interactive calls.** Pass `interactive=false` so the server never asks
  the user during that call. A call can only turn asking off, never on.
- **Deduplication.** On the sessionless protocol `already_delivered` never
  appears. Compare the `sha256:` digests `skills/get` lists for a kit's
  skill with the files you already hold instead.
- **Skills.** Each kit carries `skill`, the URI of its `SKILL.md`, as a
  string. Clients that support MCP resources can read it (and the section
  files it links) instead of calling `get_kit`; `skills/get` lists every
  file with its digest. Reading a skill file in a session counts as
  delivered for later `resolve_kits` calls in that session.
- **Sampling.** The server no longer asks the client's LLM for anything.
  Nothing to change in the client.

**Check:** a `resolve_kits` call from your client returns kits with a `skill`
URI, `always_load_markdown` on the first kit only, and no `inferred_traits`, and `resolve_kits(task="")` returns
`needs_clarification` instead of an error.
