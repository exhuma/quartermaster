# Users

These pages are for people who use a Quartermaster server that somebody already
operates.
You do not need the source code.

:::{figure} /_static/img/kits-page.png
:alt: The Kits page of the web UI. The list on the left has the groups Design, From other teams and Company-wide. The kit ux-principles is open on the right, with its description, its source, its sections and the text of the first section.
:width: 100%

A kit in the web UI.
Your agents load kits without this page.
:::

## Use kits with an agent

After you connect an agent, it finds and loads the kits for each task by itself.

- **[Connect your agent](connecting-an-agent.md)**: the steps for each agent,
  and the ways to sign in.
- **[How agents use Quartermaster in a repository](downstream-agent-guidance.md)**:
  what the server tells agents, what the context is, and when a section in
  `AGENTS.md` helps.
- **[See what Quartermaster did](diagnostics.md)**: which kits a task got, and
  why.
- **[Kit version pins](version-pins.md)**: keep an agent on one major version of
  a kit.
- **[Pins in a repository](quartermaster-toml.md)**: keep the pins in the file
  `.quartermaster.toml`, beside the code.
- **[Kits as MCP skills](skills.md)**: read kits as Agent Skills, and import a
  skill as a kit.

## Write and manage kits and prompts

- **[Spaces](spaces.md)**: share kits and prompts with a group of people, and
  what accepting an invitation means.
- **[Kits and teams in the web UI](teams.md)**: who sees which kits, what a
  team uses, and what an agent gets for a task.
- **[Authoring kits](authoring-kits.md)**: the parts of a kit, and how to write,
  check and change one.
- **[Evaluating kits](evaluating-kits.md)**: measure whether tasks find the
  right kits.
- **[The prompts catalog](prompts-catalog.md)**: keep texts that you give to
  agents again and again.

If your server gets a newer release, [Upgrading](../upgrading.md) tells you what
to change in repositories, agents and kit catalogs.

```{toctree}
:hidden:
:maxdepth: 1

connecting-an-agent
downstream-agent-guidance
diagnostics
version-pins
quartermaster-toml
skills
spaces
teams
authoring-kits
evaluating-kits
prompts-catalog
```
