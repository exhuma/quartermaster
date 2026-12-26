# Contribute to Quartermaster

Thank you for your interest.
Quartermaster is a self-hosted MCP server that serves AI instruction kits to
coding agents.
The backend uses FastAPI and FastMCP, and the web UI uses Vue 3 and Vuetify.

## Set up

[Development](docs/developer/development.md) has the complete setup.
In short, from the root of the repository:

```bash
git submodule update --init
(cd server && uv sync --all-extras)
(cd webui && npm ci)
```

The kit catalog is not part of this repository.
Set `QM_KITS_ROOT` to the folder of a kit catalog to run the server with real
kits.

## Before you open a pull request

Run the checks that CI runs.
[Task](https://taskfile.dev) must be installed:

```bash
# Backend: ruff, mypy and pytest
task check

# Web UI
(cd webui && npm run test && npm run build && npm run check:no-dev-auth)

# Documentation
task docs
```

All checks must pass.
`check:no-dev-auth` makes sure that the sign-in bypass for development is not in
the production build.

## Rules

- Make one logical change in each pull request.
- Follow the style of the code around your change.
  Keep the three layers in `server/app/`: routers, services and storage.
- Add or update tests when the behavior changes.
- Update the documentation when a user, an operator or an agent sees a
  difference.
- Add a [changelog entry](docs/developer/development.md#changelog-entries) to
  `changelog.in` for such a change.
  Do not edit `CHANGELOG.md`: a tool generates it.
- Do not commit secrets.
  Git ignores `server/.env` and `webui/.env`.
  Commit only `.env.example`, with placeholders.
- Pin each new third-party GitHub Action to a full commit SHA.

[AGENTS.md](AGENTS.md) describes the architecture of the server in detail.
[Contract](contract.md) has the decisions that concern the server and the web
UI.

## Report a vulnerability

Do not open a public issue for a vulnerability.
See [SECURITY.md](SECURITY.md).
