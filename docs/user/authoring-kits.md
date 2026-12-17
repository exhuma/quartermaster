# Authoring kits

A **kit** is a versioned, agent-facing guide plus the metadata Quartermaster
uses to discover, rank, and serve it. Kits live in the **catalog** an instance
serves — the directory its `QM_KITS_ROOT` points at — never inside a target
project.

You author against a running instance in one of two ways, whichever suits you:

- **Mount the catalog as a drive** over the instance's `/dav` endpoint (get a
  app token from the web UI's **Connect** page) and edit kits with your usual
  tools or a coding agent; writes are visible to the server immediately.
- **Edit the kit-catalog repository** directly, if you have access to the
  checkout the instance serves.

Either way Quartermaster validates every kit on load and on write, so a
malformed kit is rejected rather than served (see [Validate before you
ship](#validate-before-you-ship)).

## Layout

```text
<kit-name>/
  applicability.json        # optional: always_select, requires_tools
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

## Descriptions are how a kit gets selected

`resolve_kits` selects kits by their descriptions only. Each kit major is
indexed as one document: the kit name, the `summary` from its `index.toml`,
and one `title: gloss` line per section. Nothing else steers selection, so:

- Write the `summary` to say what the kit is for, in the words of the tasks it
  should serve ("add login with OIDC to a FastAPI backend", not "auth module").
- Make each section `title` and `gloss` specific; they are searched too.
- Check the result with the self-probes of [Evaluating kits](evaluating-kits.md),
  which write a task from each summary and expect that kit back.

## Domains: kits for different audiences

One catalog may serve kits for several domains where the same task needs
different guidance: "deploy a new service" means a web API for an application
team and a provisioning order for a network team. A caller passes a `context`
(what its project or team does, see [Downstream agent
guidance](downstream-agent-guidance.md#the-context)) and the catalog says
which kits are made for which domain. A catalog with a single audience needs
none of this.

Declare the domains in a `domains.toml` at the root of a kit layer, next to
the kit directories. The description says what the domain covers, in the
words people in that domain use; contexts are matched against it:

```toml
[domains.software-development]
description = "Building and running application software: web APIs and backend services, libraries, front ends, application databases, CI pipelines and releases."

[domains.network-operations]
description = "Operating a service provider's network: routers and switches, provisioning network services such as internet access and VPNs for customers, maintenance windows and NOC monitoring."
```

Domain ids are lowercase kebab-case. Layers merge in order: a later layer, and
a user's private overlay last, replaces the description of an id an earlier
layer declared.

Tag a kit major with `domains` next to its `summary` in
`instructions/index.toml`:

```toml
summary = "Provision a customer's internet access or VPN on the provider network."
domains = ["network-operations"]
```

How the tags work:

- **A kit without tags fits every domain.** Leave general kits (version
  control, documentation) untagged.
- **A matching context moves kits up.** When the context fits a domain, the
  kits tagged with it and the untagged kits rank ahead of kits tagged only
  with other domains. A context that fits no domain, or no context at all,
  changes nothing.
- **The served major's tags count.** Tags belong to a major. A caller is
  matched with the tags of the major it gets (its pin, else the deployment's
  policy, by default the newest), so a v2 made for another domain moves the
  kit only for callers served v2.
- **Nothing is removed.** A kit of another domain is still delivered when the
  task names it clearly. The boost reorders; it does not filter.
- **A task decides first.** The context never selects a kit by itself.

Where the wording of two kits overlaps across domains, write each `summary`
so it says who the kit is for ("for a service provider's network team
provisioning a customer service"). The same words in both summaries leave
nothing for the context to tell apart.

The catalog check (below) reports a tag no `domains.toml` declares as an
error, and the server ignores such a tag. A malformed `domains.toml` is
reported too.

## `applicability.json` — optional

The file is optional; a kit without it gets the defaults. It has two keys,
both optional:

```json
{
  "always_select": false,
  "requires_tools": ["mail.send", "files-server/read_file"]
}
```

- `always_select` — boolean, defaults to `false`. When `true`, the kit is
  appended to every selection, after the `limit` cut, whatever the task says.
  Use this only for kits that are genuinely tech-agnostic. Setting it on more
  than a handful of kits reintroduces the context bloat this flag exists to
  avoid, since every flagged kit's `always_load` content ships on every
  resolve.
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

(From a checkout of the server: `uv run python -m app.catalog_check
--kits-root ../kits`.) `--json` prints the report as data, and `--strict`
makes the quality findings fail the run.

- **Errors** (exit status 1): a major whose `index.toml` or
  `applicability.json` does not load, and a major that is not served as a
  skill (invalid kit name, a section named `SKILL`, over 512 files or 16 MiB),
  a `domains` tag that no `domains.toml` declares (`unknown-domain`), and a
  `domains.toml` that does not parse.
- **Warnings**: manifest keys with no effect, `requires_tools` missing from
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
