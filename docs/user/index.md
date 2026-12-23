# Users

Guides for people who use a running Quartermaster instance — one your team
already hosts, or the published container an operator has deployed. You do not
need the source code or a local build to follow anything here.

:::{figure} /_static/img/kit-list.png
:alt: The Quartermaster web UI kit catalog — a table of instruction kits, each row showing its source layer, summary, latest version, and available versions, with a New kit button.
:width: 100%

The web UI's kit catalog: every instruction kit a running instance serves,
with its summary and versions. MCP users never need to open it — their agent
loads kits automatically.
:::

There are two kinds of user:

## MCP users

You point a coding agent at Quartermaster and let it load instruction kits for
you, per task. Most of the time this is invisible — the agent discovers and
loads the right kits on its own.

- **[Connect your agent](connecting-an-agent.md)** — point a coding agent at a
  Quartermaster instance over MCP.
- **[Downstream agent guidance](downstream-agent-guidance.md)** — the short
  `AGENTS.md` briefing to add to a Quartermaster-backed repo so agents discover
  kits reliably.
- **[Kit version pins](version-pins.md)** — keep following the kit major you
  chose: pins in a system prompt, server-side pin profiles, and which version
  is served.
- **[Pins in a repository (`.quartermaster.toml`)](quartermaster-toml.md)** —
  keep a repository's kit pins in a file next to its code.
- **[See what Quartermaster did](diagnostics.md)** — inspect which kits a
  task resolved to and what it still needs to know.
- **[The prompts catalog](prompts-catalog.md)** — invoke reusable prompts your
  team maintains, straight from your agent.
- **[Kits as MCP skills](skills.md)** — read kits as Agent Skills over the MCP
  Skills extension, and import existing skill folders as kits.
- **[Upgrading](../upgrading.md)** — what a repository, an agent or a kit
  catalog must change for a new release.

## Kit and prompt authors

You create, edit, and curate the kits and reusable prompts Quartermaster
serves.

- **[Authoring kits](authoring-kits.md)** — how a kit is structured, and how to
  write one against a running instance.
- **[Kits and teams in the web UI](teams.md)** — who sees and changes which
  kits, mandatory kits, kits from other teams, and trying what an agent gets.
- **[Evaluating kits](evaluating-kits.md)** — measure how well a catalog
  resolves: self-probes, authored cases, cross-kit interference, and the impact
  of a change.
- **[The prompts catalog](prompts-catalog.md)** — author reusable agent
  instructions Quartermaster serves, and how they differ from the server's
  built-in canned prompts.

```{toctree}
:hidden:
:maxdepth: 1

connecting-an-agent
downstream-agent-guidance
version-pins
quartermaster-toml
diagnostics
authoring-kits
teams
evaluating-kits
prompts-catalog
skills
```
