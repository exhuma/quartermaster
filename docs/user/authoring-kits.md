# Authoring kits

A **kit** is a versioned, agent-facing guide plus the metadata Quartermaster
uses to discover, rank, and serve it. Kits live in the **catalog** an instance
serves — the directory its `QM_KITS_ROOT` points at — never inside a target
project.

You author against a running instance in one of two ways, whichever suits you:

- **Mount the catalog as a drive** over the instance's `/dav` endpoint (get a
  mount token from the web UI's **Mount** page) and edit kits with your usual
  tools or a coding agent; writes are visible to the server immediately.
- **Edit the kit-catalog repository** directly, if you have access to the
  checkout the instance serves.

Either way Quartermaster validates every kit on load and on write, so a
malformed kit is rejected rather than served (see [Validate before you
ship](#validate-before-you-ship)).

## Layout

```text
<kit-name>/
  applicability.json        # selector metadata (required)
  CHANGELOG.md              # version history (required)
  v1/                       # one folder per MAJOR version
    instructions/
      index.toml            # section manifest (required)
      invariant.md          # always-load core: invariants / prohibited patterns
      <section>.md          # one file per section
    README.md               # human doc / adopter template
    workflows/ scripts/     # optional supporting files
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
  [Binding sections](../developer/migrations/kit-layers.md#binding-sections-the-binding-flag)
  for the full semantics.

## `applicability.json` — the selector metadata

Drives trait-based ranking (`select_kits`/`explain_kit_candidate`). **All**
fields below are required, except `always_select` and `requires_tools`, which
are optional:

```json
{
  "kit_type": "module",
  "summary": "PostgreSQL + SQLAlchemy + Alembic data layer.",
  "domains": ["database"],
  "languages": ["python"],
  "frameworks": ["sqlalchemy", "alembic"],
  "contexts": ["backend"],
  "requires":  { "languages": ["python"], "frameworks": [], "capabilities": [], "contexts": [] },
  "excludes":  { "languages": [], "frameworks": [], "capabilities": [], "contexts": [] },
  "optional_signals": ["postgres", "asyncpg"],
  "related_kits": ["stack-fastapi-vuetify"],
  "priority": 50,
  "requires_tools": ["mail.send", "files-server/read_file"]
}
```

- `kit_type` — one of `module`, `stack`, `release`.
- `requires` / `excludes` — objects that **must contain all four trait keys**:
  `languages`, `frameworks`, `capabilities`, `contexts` (each a string list,
  empty is fine). Note: the trait category is `capabilities`, distinct from the
  top-level `domains` field. A satisfied `requires` boosts the kit; any matched
  `excludes` makes it ineligible.
- `priority` — integer base score (higher is preferred).
- `domains`, `languages`, `frameworks`, `contexts`, `optional_signals`,
  `related_kits` — string lists used for matching/ranking.
- `always_select` — optional boolean, defaults to `false`. When `true`, the
  kit bypasses score-based ranking and the `limit` truncation entirely: it is
  appended to every selection whose traits don't make it ineligible (an
  unmet `requires` or a matched `excludes` still drops it — this only skips
  the *score* competition, not the hard constraints).

  Use this only for kits that are genuinely tech-agnostic — no
  `languages`/`frameworks`, empty `requires` — and therefore structurally
  incapable of earning enough trait-match weight to rank alongside
  implementation-specific kits. A kit with real `requires`/`languages`/
  `frameworks` values should not need this flag; if it isn't being selected,
  the fix is a better manifest, not a bypass. Setting it on more than a
  handful of kits reintroduces the context bloat this flag exists to avoid,
  since every flagged kit's `always_load` content ships on every resolve.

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

## Evaluate your kits

Validation proves a kit *loads*; it does not prove it *resolves* — that the
right tasks reach it and it does not shadow other kits. After authoring or
changing a kit, run the resolution evaluation over your catalog folder to check
coverage, false-exclusions, and cross-kit interference. See
[Evaluating kits](evaluating-kits.md).
