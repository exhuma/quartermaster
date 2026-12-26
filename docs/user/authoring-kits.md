# Authoring kits

A **kit** is a versioned, agent-facing guide plus the metadata Quartermaster
uses to discover, rank, and serve it. Kits live in the **catalog** an instance
serves — the directory its `QM_KITS_ROOT` points at — never inside a target
project.

You author against a running instance in one of these ways:

- **Mount the catalog as a drive** over the instance's `/dav` endpoint (create
  an app token under *App tokens* on the web UI's *Connect* page) and edit kits with your usual
  tools or a coding agent; writes are visible to the server immediately.
- **Use the web UI**: see [Kits and teams in the web UI](teams.md).
- **Edit the kit-catalog repository** directly, if you have access to the
  checkout the instance serves.

Either way Quartermaster validates every kit on load and on write, so a
malformed kit is rejected rather than served (see [Validate before you
ship](#validate-before-you-ship)).

## Layout

```text
catalog.toml                # optional: mandatory kits, offers, domains
<kit-name>/
  applicability.json        # optional: requires_tools
  CHANGELOG.md              # version history (required)
  v1/                       # one folder per MAJOR version
    instructions/
      index.toml            # section manifest (required)
      invariant.md          # always-load core: invariants / prohibited patterns
      <section>.md          # one file per section
    README.md               # human doc / adopter template
    scripts/ assets/        # optional scripts and templates, served as files
  v2/ ...                   # added only on a breaking change
```

A kit is discovered only when `<kit-name>/v<N>/instructions/index.toml`
exists (`N` a positive integer). The kit name is the top-level folder.

## `instructions/index.toml` — the sections

Guides are **fragmented into sections** so an agent can load only what a task
needs. Declare a one-sentence `summary` and an ordered `[[sections]]` array:

```toml
summary = "Adds PostgreSQL + SQLAlchemy + Alembic with one session per request."

[[sections]]
file = "invariant.md"        # basename in this dir; must exist
title = "Invariants"         # non-empty
gloss = "Non-negotiables: Alembic owns schema, one session per request."
always_load = true           # boolean (default false)

[[sections]]
file = "setup.md"
title = "Setup"
gloss = "Step-by-step: install deps, init Alembic, wire the session factory."
always_load = false
```

Rules:
- The **section id** an agent passes to `get_kit(sections=[…])` is the file
  **stem** (`invariant.md` → `invariant`). Ids must be unique.
- `gloss` (≤ ~100 chars, one line) and `summary` (≤ ~150 chars, one sentence)
  are **purpose-written descriptions, not a hard cut of the body** — no
  trailing `…`, no mid-sentence fragments, no bare `Overview` placeholders.
- Front-load invariants and prohibited patterns into `always_load = true`
  sections; isolate heavy code templates into their own (skippable) sections.

Optional per-section field:
- `binding` (boolean, default `false`) — only meaningful when this catalog is
  used as a **base layer** under overlays. A `binding = true` section carries
  down the layer stack: an overlay that shadows the kit still inherits it and
  cannot drop or replace it. Inert in single-root deployments. Reserve it for
  genuinely non-negotiable sections (security policy, compliance rules). See
  [Binding sections](../operator/kit-layers.md#binding-sections)
  for the full semantics.

`index.toml` and `applicability.json` may have at most 256 KB each, and the
section files must be UTF-8 text.
A kit that cannot be loaded is not given to agents.
The web UI lists it as broken, with the reason, to those who may see its
catalog.
Other teams that subscribe to the kit do not see it until it is repaired.

## `scripts/` and `assets/`: files an agent copies

Put a script or a template that projects copy into a file, not into a section.
A script in a section fills the agent's context each time it loads the kit,
and the agent has to type it out again.
A file is served as binary data: a client such as Claude Code saves it to disk
and gives the agent only its path.

- `scripts/` holds programs, `assets/` everything else, such as
  configuration templates.
  Other folders next to `instructions/` are not served.
- Only files directly in the folder are served, with names of letters, digits,
  `.`, `_` and `-`. Links, hidden files and Markdown are left out;
  Markdown belongs in a section.
- **Name the file in a section**, by its path (`scripts/check.py`), and say
  where a project puts it and how to run it. Keep the commands that agents
  need for daily work in an `always_load` section.
- A kit in a later layer brings its own files. Those of an earlier layer are
  served too, and win, when that layer has a `binding` section in the kit.

The web UI and the REST API do not show these files.
Change them in the git repository of the catalog or over WebDAV.

## Descriptions are how a kit gets selected

`resolve_kits` selects kits by their descriptions only. Each kit major is
indexed as one document: the kit name, the `summary` from its `index.toml`,
and one `title: gloss` line per section. Nothing else steers selection, so:

- Write the `summary` to say what the kit is for, in the words of the tasks it
  should serve ("add login with OIDC to a FastAPI backend", not "auth module").
- Make each section `title` and `gloss` specific; they are searched too.
- Check the result with the self-probes of [Evaluating kits](evaluating-kits.md),
  which write a task from each summary and expect that kit back.

## Domains: kits for different fields

One server may hold kits for several fields: writing software, planning events,
running a network.
An agent says what its work is about, the
[context](downstream-agent-guidance.md#the-context).
Kits that are made only for other fields are then left out.
A catalog for a single audience can skip this section.

**Declare the fields** as domains in the file `catalog.toml`, next to the kit
folders:

```toml
[domains.software-development]
description = "Building and running application software: web APIs and backend services, libraries, front ends, application databases, CI pipelines and releases."

[domains.event-planning]
description = "Planning events: venues and catering, guest lists and invitations, schedules, speakers and stage equipment."
```

The name of a domain has lowercase letters, digits and single hyphens.

**Tag a kit** with `domains`, next to the `summary` in the `index.toml` of a
major version:

```toml
summary = "Plan the catering of an event: guest numbers, diets and offers."
domains = ["event-planning"]
```

- **A kit without tags fits every context.**
  Leave general kits untagged, for example a kit for writing style.
- **A kit with several tags** stays if the context fits one of them.
- **Tags belong to a major version.**
  An agent that is pinned to `v1` is matched with the tags of `v1`.
- **Mandatory kits follow the same rule.**
  A mandatory kit for software development does not reach an agent that plans a
  holiday.
- **Without a context, nothing is left out.**

The answer to the agent says how many kits of which domain were left out.
The agent can call again if the task does belong to that field.

### Describe a domain

The server compares the context with the description, one phrase at a time.
Commas, colons and full stops separate the phrases.

- Name the things people work with in this field, in their words: "venues and
  catering", not "event excellence".
- Give each activity its own phrase.
  A context is short, and one close phrase is enough.
- Leave out words that fit every field, such as "planning", "team" or
  "projects" alone.

Several catalogs may declare the same domain.
The description in the later layer counts, and a team's description counts only
for people who see kits of that team.

**Check:** try contexts with the kit finder in the web UI, or
[measure them](evaluating-kits.md#cases-with-a-context).
The catalog check (below) reports a tag that no `catalog.toml` declares.
The server ignores such a tag.

## Mandatory kits and offers

Three more parts of `catalog.toml` say who gets a kit:

```toml
# Kits that every agent is told about, whatever the task.
mandatory = ["tone-of-voice", "brand-colours"]

# Kits that other teams may subscribe to: kit = the day it was offered.
[offer]
ux-principles = 2026-12-01

# Kits of other teams that this team uses: "team/kit" = major version.
[subscribe]
"programming/accessibility" = "v1"
```

- A mandatory kit is listed at the end of every answer, with its description.
  In the catalog of a team it is mandatory for the team, in a company-wide
  catalog for everybody.
  Keep the list short: every entry takes space in every answer.
- `[offer]` and `[subscribe]` work only in the catalog of a team.
  An offer changes nothing for other teams until they subscribe.
- A subscriber gets every change you make within a major version.
  Add a new major version for a change they have to agree to.

You can edit all three on the [Teams page](teams.md#the-teams-page).
The web UI keeps your comments in the file.
[Roles and teams](../operator/teams.md#mandatory-kits-offers-and-domains) has the full rules.

## `applicability.json` — optional

The file is optional; a kit without it gets the defaults. It has one key:

```json
{
  "requires_tools": ["mail.send", "files-server/read_file"]
}
```

- `requires_tools` — optional list of opaque **tool IDs** the agent needs to
  act on this kit, such as a capability tag (`mail.send`) or
  `<mcp-server-label>/<tool-name>`. Quartermaster does not know where tools
  live and never interprets the IDs: `resolve_kits` returns them (the sorted
  union for all selected kits at the top level, and per kit when non-empty) and
  the platform maps them onto its own tool registry. Absent means no tools.

  Each ID is case-sensitive, 1 to 200 characters, made of letters, digits and
  `.` `_` `-` `/` `:` only (no spaces), without surrounding whitespace, and
  listed once. A manifest that breaks these rules is rejected with an error
  naming the kit and the field. If the operator sets `QM_KNOWN_TOOLS_FILE`,
  an ID missing from that list does not fail the kit; it adds an entry to the
  catalog `warnings`, so a typo shows up without hiding the kit.

Any other key has no effect. The kit still loads, and the catalog `warnings`
name the keys to remove. Writing such a key over the REST API is rejected
with a 422, and an empty `{}` manifest removes the file.

## Versioning

Semantic, encoded in the folder structure:

| Change | Action |
|---|---|
| Breaking (large code-churn for adopters) | new `v<N>/` folder + `## v<N>.0.0` changelog entry |
| New feature / clarification | changelog entry only (minor) |
| Fix / typo / section reshuffle | changelog entry only (patch) |

Always add a `CHANGELOG.md` entry. Headings **must** match `## v<version>`
(e.g. `## v1.2.0`) so `compare_kit_versions` can parse them.

## Validate before you ship

Quartermaster enforces all of the above when it loads or writes a kit:
- Editing files directly or over WebDAV (`/dav`): a bad kit simply fails to
  load — watch the server logs.
- Via the REST API (`PUT /api/kits/...`): writes are validated **before**
  commit and rejected with `422` if invalid, so the catalog can't be left
  unloadable.

## Check the catalog

Before you push, run the catalog check. It needs only the folder that holds
the kit directories:

```console
$ docker run --rm -v "$PWD/kits:/data/kits:ro" \
    ghcr.io/exhuma/quartermaster:<release> \
    python -m app.catalog_check --kits-root /data/kits
```

For the catalog of a team, add `--team <id>` with the name of the team's layer.
Without it, the check reports `[offer]` and `[subscribe]` as having no effect.

(From a checkout of the server: `uv run python -m app.catalog_check
--kits-root ../kits`.) `--json` prints the report as data, and `--strict`
makes the quality findings fail the run.

- **Errors** (exit status 1): a major whose `index.toml`, section files or
  `applicability.json` do not load, and a major that is not served as a
  skill (invalid kit name, a section named `SKILL`, over 512 files or 16 MiB),
  a `domains` tag that no `catalog.toml` declares (`unknown-domain`), a part
  of `catalog.toml` that is not valid (`catalog`), and an offered kit that the
  folder does not hold (`offer-unknown-kit`).
- **Warnings**: a file in `scripts/` or `assets/` that is not served
  (`file-ignored`), manifest keys with no effect, a `mandatory` kit that the
  folder does not hold (another catalog may hold it), `requires_tools` missing from
  the file named by `QM_KNOWN_TOOLS_FILE` (only checked when set), a
  description under 20 characters or over 1024.
- **Quality** (warnings, errors with `--strict`): the task derived from each
  major's description must retrieve its kit in the top 3, and descriptions
  of two kits must not overlap by 60 % or more of their keywords. The check
  retrieves by keywords alone; the server also uses embeddings, so a pass
  here is the stricter bar. A kit that fails reads too much like its
  neighbours or says too little: rewrite its description.

To check every push of the catalog repository, add a step to its GitHub
Actions workflow. The image is public, so no secret is needed:

```yaml
- uses: actions/checkout@v4
- name: Check the catalog
  run: >
    docker run --rm -v "$PWD/kits:/data/kits:ro"
    ghcr.io/exhuma/quartermaster:<release>
    python -m app.catalog_check --kits-root /data/kits --strict
```

## Evaluate your kits

Validation proves a kit *loads*; it does not prove it *resolves* — that the
right tasks reach it and it does not shadow other kits. After authoring or
changing a kit, run the resolution evaluation over your catalog folder to check
coverage, false-exclusions, and cross-kit interference. See
[Evaluating kits](evaluating-kits.md).
