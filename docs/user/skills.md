# Kits as MCP skills

The server also gives every kit as an **Agent Skill**, through the MCP Skills
extension (`io.modelcontextprotocol/skills`, SEP-2640).
An agent whose MCP client knows this extension reads a kit like any other skill.
`resolve_kits` stays the way to *find* the kits for a task, because the
extension has no search.

You need this page if you build an agent or an MCP client, or if you want to
[import a skill](#importing-an-existing-skill).

## One skill for each major version

Each major version of a kit is a skill:

```text
skill://v2/module-fastapi/SKILL.md      the start of the skill
skill://v2/module-fastapi/testing.md    one section of the kit
skill://v2/design/colours/SKILL.md      a kit of the team "design"
```

The path starts with the major, so `v1` and `v2` of a kit can exist together.
A skill has these files:

`SKILL.md`
: Starts with the name of the kit, its summary as `description`, and `metadata`.
  `metadata` has the `version`, and `requires-tools` if the kit needs tools.
  Then come the sections with `always_load`.
  A list of links to the other sections is at the end.

`<section>.md`
: The text of one other section.
  It is the same text that `get_kit(name, sections=[…])` returns.

`scripts/<file>` and `assets/<file>`
: The scripts and templates of the kit, without changes.
  `SKILL.md` has a list of them.

A section with `always_load` has no file of its own.

You can read a skill only if you can see its kit.
For all other users, the address does not exist.

## Read a skill

| Call | Result |
| --- | --- |
| `skills/get {uri}` | The metadata and the list of files |
| `resources/read {uri}` | One file: text for Markdown, binary data for scripts and templates |
| `skills/list` | The skills that the server advertises |

- `skills/get` gives the size and the `sha256:` digest of each file.
  For an unknown skill, the error is `-32602`.
- `skills/get` and `skills/list` exist only in the MCP protocol without sessions
  (2026-07-28).
  `resources/read` also works in the older protocol with sessions.

### Scripts and templates

The client decides what it does with binary data.
Claude Code saves it to a file and tells the agent the path.
The agent can then copy the script, and does not have to read it or write it
again.

A client that cannot read resources gets the text with
`get_kit(name, file="scripts/check.py")`.

:::{warning}
Everybody who can change a kit can change its scripts.
Quartermaster does not run them and does not check them.
Review a script before you run it, as you do with other code.
:::

## From `resolve_kits` to a skill

Each kit in the response of `resolve_kits` has the address of its skill:

```json
{
  "name": "module-fastapi",
  "version": "v2",
  "description": "FastAPI backend architecture and implementation rules.",
  "skill": "skill://v2/module-fastapi/SKILL.md"
}
```

The address contains the major that the [pins](version-pins.md) and the settings
of the server select.
Only the first kit comes with its main text.
For the other kits, the agent reads `SKILL.md`.

In the results of `search_kit_content`, each kit has its `skill` too, and each
section has a `uri`.

The digest of a file changes only if its text changes.
A client that keeps files can compare the digests and read only changed files.

The server does not know which skill files an agent read.
`next_step` in a later response can thus name a kit that the agent already has.
It tells the agent to ignore such a kit.

## Which skills the server lists

The operator sets with `QM_SKILLS_LISTING` what `skills/list` and
`resources/list` show:

`none`
: The default.
  The list has no kits.
  Agents find them with `resolve_kits`, and a large catalog does not fill the
  skill list of the agent.

`all`
: The list has every major of every kit that the caller can see.

An agent can read a skill with both values.

### The guide on using Quartermaster

One skill is not a kit, and it is always in the list:
`skill://using-quartermaster/SKILL.md`.
It has more detail than the server instructions, for example on version pins and
on agents without a user.
Clients without skills get the same text with
`get_prompt("using_quartermaster")`.

## Importing an existing skill

If you already have a skill folder, you can make a kit from it.
You need a source checkout of the server and the folder of your kit catalog.

1. Make sure that the name of the folder is the `name` in its `SKILL.md`.
2. In the folder `server` of the checkout, start the import:

   ```bash
   export QM_KITS_ROOT=/path/to/kits
   export QM_RESOURCE_BASE_URL=http://localhost QM_AUTH_DISABLED=true
   uv run python -m app.skills_import /path/to/release-notes \
     --kits-root "$QM_KITS_ROOT"
   ```

   The command loads the settings of the server, so it needs these variables.
   It starts no server.

   The kit gets the major `v1`.
   To add a major to an existing kit, add `--major v2`.
   The import never replaces a major that exists.
3. Read the list of things to check that the command prints.
4. Write the `summary` and a `gloss` for each section in `index.toml`.
   `resolve_kits` [selects a kit by these texts](authoring-kits.md#how-descriptions-select-a-kit).
5. If the kit existed before, add an entry to its `CHANGELOG.md`.
6. Do the [catalog check](authoring-kits.md#check-the-catalog).

The import makes these files:

- a section `skill.md` with the text of `SKILL.md`, with `always_load`;
- a section for each other Markdown file, named after its path:
  `references/api.md` becomes `references-api.md`;
- a `CHANGELOG.md` for a new kit;
- an `applicability.json`, if the skill names tools in
  `metadata.requires-tools`.

The import changes links to these files, so they work in the kit.
It does not copy other files, such as scripts and images, but lists them.
Copy the files that the kit needs to its
[`scripts/` or `assets/` folder](authoring-kits.md#scripts-and-assets-optional).
It also ignores all other metadata of the skill.
