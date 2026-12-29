# Quartermaster

**Quartermaster** is a self-hosted MCP server for AI instruction kits.
A kit is a set of versioned rules for one topic, for example for a
programming language, a tool or a style of text.
A coding agent describes its task, and the server returns the kits that apply.
The files of a kit never become part of your project repository.

The [Model Context Protocol][mcp] (MCP) is an open standard.
It lets an AI agent call the tools of a server.
Each agent that supports MCP can use Quartermaster, for example Claude Code,
VS Code or Cursor.

This repository contains two parts:

- **`server/`** is the backend.
  It serves the MCP endpoint and a REST API.
- **`webui/`** is the web UI.
  You share kits and prompts in spaces there, read them, connect agents and see
  how agents use the kits.

## Quick start

You need [Docker](https://docs.docker.com/get-docker/).
These steps start a server for tests on your own computer, without an identity
provider.

> **Do not use `QM_AUTH_DISABLED=true` on a network that others can reach.**
> It turns off all access control.

1. Create a folder `kits` with one kit in it.
   [Authoring kits](docs/user/authoring-kits.md#files-of-a-kit) describes the
   files.
   Then create the file `runner.toml` beside the folder.
   It lets the server read the folder:

   ```toml
   [folders.my-kits]
   path = "/srv/kits"
   spaces = ["*"]
   ```

2. Start the published image:

   ```bash
   docker run --rm --name quartermaster -p 127.0.0.1:8000:8000 \
     -e QM_AUTH_DISABLED=true \
     -e QM_ENCRYPTION_KEY="$(openssl rand -base64 32 | tr '+/' '-_')" \
     -e QM_RESOURCE_BASE_URL=http://localhost:8000 \
     -e QM_RUNNER_CONFIG=/etc/quartermaster/runner.toml \
     -v quartermaster-data:/data \
     -v "$PWD/runner.toml:/etc/quartermaster/runner.toml:ro" \
     -v "$PWD/kits:/srv/kits:ro" \
     ghcr.io/exhuma/quartermaster:beta
   ```

3. Make sure that the server is ready.
   The status in the answer must be `ok`:

   ```bash
   curl http://localhost:8000/readyz
   ```

4. Open <http://localhost:8000/spaces> and create a space.
   Select *Add a source* on its page, then the kind *Folder on a runner* and the
   folder `my-kits`.
   After a few seconds, the space shows your kit.
5. Connect an agent.
   For Claude Code:

   ```bash
   claude mcp add --transport http quartermaster http://localhost:8000/kits/mcp
   ```

6. Ask the agent to call `resolve_kits` for a task that fits your kit.

The [operations manual](docs/operator/operations.md) tells you how to run the
server in production, with an identity provider.
[Connect your agent](docs/user/connecting-an-agent.md) has the steps for other
agents.
To run the server from the source code, see
[Development](docs/developer/development.md#fast-start).

## How agents use it

Agents select kits for each task, not once for each project.
Do not write a fixed list of kits into `AGENTS.md` or `CLAUDE.md`.
What a task needs is often clear only during the work.
For example, "add a login" can become a task about OpenID Connect.

1. The agent calls `resolve_kits` with a description of the task and the
   context of the work.
2. The server returns the kits that match, with the best one first.
   This kit contains its most important sections.
   Kits that are made only for other fields are left out.
3. The agent reads more sections and other kits when the work needs them.
4. The agent calls `resolve_kits` again when the work changes.

The server sends these instructions to each MCP client that connects.
Your repositories need no setup.

Some agents get the context of a repository wrong, or do not pass on the
instructions of a server.
For these agents, add this section to `AGENTS.md` or `CLAUDE.md`:

```md
## Quartermaster

When Quartermaster is available, call its `resolve_kits` tool with a
plain-language description of each task as the source of truth for kit
discovery, and pass the context below as `context`: kits made for other
fields are left out. When it matches nothing, add detail to the
description and retry.

Context: <one to three sentences: what this project or team does, its
field, who uses it, and its main stack>
```

[How agents use Quartermaster in a repository](docs/user/downstream-agent-guidance.md)
has the details.

## MCP tools

The endpoint is `/kits/mcp`, with the streamable HTTP transport.

| Tool | Purpose |
| --- | --- |
| `resolve_kits` | Find the kits for a task. Agents start here. |
| `get_kit` | Read a kit or some of its sections. |
| `search_kit_content` | Search the kits for a literal text. |
| `compare_kit_versions` | Show the changes between two versions of a kit. |
| `evaluate_catalog` | Measure how well the server finds the kits. |
| `list_prompts`, `get_prompt` | Read the prompts that the server includes. |

- **Prompts.** Two more tools read the prompts of your spaces:
  `list_catalog_prompts` and `get_catalog_prompt`.
  See [Prompts](docs/user/prompts-catalog.md).
- **Missing kits.** `check_existing_gap_issue` and
  `request_clarification_or_addition` report a missing kit as an issue on GitHub
  or GitLab.
  They exist only if the operator configured an issue tracker.
- **Skills.** Each major version of a kit is also an MCP skill at
  `skill://v<N>/<kit>/SKILL.md`.
  See [Kits as MCP skills](docs/user/skills.md).

## Spaces and sources

This repository and the image contain no kits.
You keep them in git repositories, GitLab projects or folders.

A *space* is a group of people who share kits and prompts.
Its managers name the *sources* that these come from, and the server reads them
again every few minutes.
The agents of a person get the kits of the spaces that this person is in.
See [Spaces](docs/user/spaces.md), and
[Sources and runners](docs/operator/sources.md) for what an operator can set up.

You change kits in their source.
[Authoring kits](docs/user/authoring-kits.md) describes the files and the
versions of a kit.

## Documentation

- [For users](docs/user/index.md): connect an agent, write kits and prompts.
- [For operators](docs/operator/index.md): run the server.
  - [Configuration](docs/operator/configuration.md): all settings.
  - [Authentication](docs/operator/authentication.md): Keycloak, Microsoft Entra
    ID and other OpenID Connect providers.
  - [Operations](docs/operator/operations.md): image, volumes, backup and
    upgrades.
- [For developers](docs/developer/index.md): work on Quartermaster itself.
- [Upgrading](docs/upgrading.md) and the [changelog](CHANGELOG.md).

A running server has the documentation of its version at `/docs`.

## Contribute

[CONTRIBUTING.md](CONTRIBUTING.md) tells you how to contribute.
[SECURITY.md](SECURITY.md) tells you how to report a vulnerability.
AI agents that work on this repository follow [AGENTS.md](AGENTS.md) and
[.ai/rules.md](.ai/rules.md).

Quartermaster has the [MIT license](LICENSE).

[mcp]: https://modelcontextprotocol.io
