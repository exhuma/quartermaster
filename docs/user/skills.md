# Kits as MCP skills

Quartermaster serves every kit as an **Agent Skill** over the MCP Skills
extension (`io.modelcontextprotocol/skills`, SEP-2640). An agent whose MCP
client supports skills reads kits the same way it reads any other skill: no
Quartermaster-specific tool is needed to load the content. `resolve_kits`
remains the way to *find* the kits a task needs; the extension has no search.

## One skill per kit major

Each major version of a kit is its own skill:

```text
skill://v2/module-fastapi/SKILL.md      the skill entry point
skill://v2/module-fastapi/testing.md    one section of the kit
skill://v2/design/colours/SKILL.md      a kit of the team "design"
```

The skill's `name` is the kit name and its path starts with the major, so
`skill://v1/module-fastapi/` and `skill://v2/module-fastapi/` can coexist. A
skill holds:

- **`SKILL.md`**: frontmatter with the kit name, the kit summary as
  `description` and `metadata` (`version`, plus `requires-tools` when the kit
  declares tools), then the kit's `always_load` sections, then a list of links
  to the other sections with their one-line descriptions.
- **`<section>.md`** for every other section, with exactly the text
  `get_kit(name, sections=[…])` returns.
- **`scripts/<file>` and `assets/<file>`**: the scripts and templates of the
  kit, unchanged. `SKILL.md` lists them.

`always_load` sections appear only in `SKILL.md`, never as separate files.

A skill exists only for those who may see its kit.
For anyone else, the URIs of private kits and of other teams' kits do not
exist.

## Reading skills

A skills-aware client uses the extension's methods; any MCP client can read
the files as plain resources:

| Call | Result |
| --- | --- |
| `skills/get {uri}` | The skill's frontmatter and every file with its `sha256:` digest and size. An unknown or hidden skill fails with `-32602`. |
| `resources/read {uri}` | The file itself: `text/markdown` for `SKILL.md` and sections, binary data (`application/octet-stream`) for scripts and templates. Works on both protocol eras. |
| `skills/list` | Only the [guide](#the-guide-on-using-quartermaster), unless the operator enabled listing (see below). |

`skills/get` and `skills/list` exist only on the sessionless 2026-07-28
protocol. Clients on the older, session-based protocol read the same URIs with
`resources/read`.

### Scripts and templates

A client decides what it does with binary data.
Claude Code saves it to a file and gives the agent the path, so the agent
copies the script to its place without reading it.
A client that cannot read resources gets the text with
`get_kit(name, file="scripts/check.py")`.

Quartermaster never runs these files.
Whoever can change a kit can change the scripts that agents copy from it, so
review a script like any other code before you run it.

## From `resolve_kits` to skills

Every kit `resolve_kits` returns carries `skill`, the `SKILL.md` URI of the
major it selected (pins and the server's version policy decide which):

```json
{
  "name": "module-fastapi",
  "version": "v2",
  "description": "FastAPI backend architecture and implementation rules.",
  "skill": "skill://v2/module-fastapi/SKILL.md"
}
```

Only the first kit of a response comes with its core sections inlined; for
the others, reading `SKILL.md` is how the agent loads the kit. File digests
are not part of the `resolve_kits` response, which goes into the model's
context: `skills/get` lists every file with its digest. A file's digest
changes only when its content changes, so a client that keeps files it read
earlier can compare digests and skip what it already holds.

The server does not record which skill files an agent read.
So `next_step` in a later `resolve_kits` response may name a kit the agent has
already read; it says to skip a kit whose text is in the context.
A read always returns the full file.

`search_kit_content` links its hits the same way: each kit hit carries
`skill` (the `SKILL.md` URI of the major it searched) and each matched section
a `uri` (`SKILL.md` for an `always_load` section, else the section's own file).

## Listing skills

`QM_SKILLS_LISTING` sets what `skills/list` (and `resources/list`) advertise:

- `none` (default): no kits. Agents reach them through `resolve_kits` or a
  known URI, which keeps a large catalog out of a host's skill list.
- `all`: every major of every kit the caller can see.

Reading a skill works the same with either value.

## The guide on using Quartermaster

One skill is not a kit and is always listed:
`skill://using-quartermaster/SKILL.md`.
It has the details that the server instructions leave out, such as version pins,
agents without a user and reminders for long sessions.
Clients without skills get the same text with
`get_prompt("using_quartermaster")`.

## Importing an existing skill

Authors who already have a skill folder can turn it into a kit:

```bash
cd server
uv run python -m app.skills_import ./release-notes --kits-root /path/to/kits
uv run python -m app.skills_import ./release-notes --kits-root /path/to/kits --major v2
```

The folder must be a valid Agent Skill whose `SKILL.md` `name` matches the
folder name. The import creates:

- the kit `<name>` with the given major (default `v1`), or adds that major to
  an existing kit; an existing major is never overwritten;
- one `always_load` section `skill.md` with the `SKILL.md` body;
- one section per other Markdown file, named after its path
  (`references/api.md` becomes `references-api.md`), with links to it
  rewritten;
- for a new kit, a `CHANGELOG.md`, plus an `applicability.json` only when the skill names
  tools (`requires_tools`).

Files that are not Markdown (scripts, images, data) are not imported.
Copy those the kit needs to its `scripts/` or `assets/` folder yourself (see
[Authoring kits](authoring-kits.md)). Frontmatter fields other than
`name`, `description` and `metadata.requires-tools` are not carried over.

The command prints what to review. Above all, write the kit's `summary` and a
gloss for each section in `index.toml`: `resolve_kits` selects a kit by those
descriptions (see [Authoring kits](authoring-kits.md)).
