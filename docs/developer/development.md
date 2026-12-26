# Development

This page tells you how to run Quartermaster from the source code, how to test
it, and how to write its documentation and changelog.

## Prerequisites

- **[uv](https://docs.astral.sh/uv/)** for the backend.
- **Python 3.12 or 3.13.**
  The image uses 3.12.
  The locked dependencies do not install on Python 3.15.
  If uv selects another version, set `UV_PYTHON=3.13`:

  ```bash
  export UV_PYTHON=3.13
  ```

- **Node 22 and npm** for the web UI.
- **[Task](https://taskfile.dev)** for the shortcuts in `Taskfile.yaml`.
  `task --list` shows them.
- **Docker**, only to build the image.

You do not need an identity provider.
[The sign-in bypass](#dev-auth-bypass-no-identity-provider) replaces it for
local work.

## Repository layout

| Path | Content |
| --- | --- |
| `server/` | Backend: MCP endpoint, REST API, WebDAV |
| `server/tests/` | Tests of the backend |
| `webui/` | Web UI: Vue 3 and Vuetify |
| `docs/` | This documentation |
| `scripts/` | Script for the release channels |

The kit catalog is not in this repository.
`QM_KITS_ROOT` names its folder.
[AGENTS.md](https://github.com/exhuma/quartermaster/blob/main/AGENTS.md)
describes the modules of the server.

## Fast start (no identity provider)

Do these steps in the root of the repository.

1. Create a catalog with one kit.
   `task run` uses the folder `server/var/kits`:

   ```bash
   KIT=server/var/kits/hello-kit
   mkdir -p "$KIT/v1/instructions"

   cat > "$KIT/CHANGELOG.md" <<'MD'
   # Changelog
   ## v1.0.0
   - Initial example kit.
   MD

   cat > "$KIT/v1/instructions/index.toml" <<'TOML'
   summary = "Rules for greetings in a program."

   [[sections]]
   file = "invariant.md"
   title = "Rules"
   gloss = "How a program greets its users."
   always_load = true
   TOML

   cat > "$KIT/v1/instructions/invariant.md" <<'MD'
   # Rules
   - Greet the user by name.
   MD
   ```

2. Install the dependencies and create `server/.env`:

   ```bash
   task setup
   ```

3. In `server/.env`, change the address of the server.
   The web UI shows it on the *Connect* page:

   ```bash
   QM_RESOURCE_BASE_URL=http://localhost:8000
   ```

4. Start the backend and the web UI:

   ```bash
   task run
   ```

5. Open <http://localhost:5173>.
   You are signed in, and the *Kits* page shows **hello-kit**.

[Authoring kits](../user/authoring-kits.md) describes the files of a kit.

`task setup` does not install the local embedding model or the telemetry
packages.
Without the model, the server selects kits only by keywords, and
`python -m app.eval` fails.
To install everything, as CI does:

```bash
cd server
uv sync --all-extras
```

## Backend

### Start without Task

1. Install the dependencies and create the settings file:

   ```bash
   cd server
   uv sync --all-extras
   cp .env.example .env
   ```

2. Set these values in `server/.env`:

   ```bash
   QM_OIDC_ISSUER=https://auth.example.com/realms/master
   QM_OIDC_AUDIENCE=quartermaster
   QM_RESOURCE_BASE_URL=http://localhost:8000
   QM_KITS_ROOT=/path/to/your/kit-catalog
   ```

   The server does not contact the provider at startup, so these example values
   are sufficient with the [sign-in
   bypass](#dev-auth-bypass-no-identity-provider).

3. Start the server.
   Keep `--env-file .env`: without it, some parts of the server do not see the
   file, and the startup fails.

   ```bash
   uv run uvicorn app.main:app --reload --env-file .env
   ```

The server listens on <http://localhost:8000>.
To check it:

```bash
curl http://localhost:8000/readyz            # status "ok": the catalog is there
curl -X POST http://localhost:8000/kits/mcp  # 401: the endpoint is protected
```

[Configuration](../operator/configuration.md) lists all settings.
The Swagger page of the REST API is at <http://localhost:8000/api/docs>.

### Tests and checks

From the root of the repository, `task check` runs the backend checks of CI:
ruff, the format check, mypy and pytest.
You can also run them alone:

```bash
cd server
uv run pytest                               # all tests
uv run pytest tests/test_kits.py            # one file
uv run pytest -k pin                        # tests with a matching name
uv run ruff format .                        # correct the format
```

- Pytest leaves out the tests with the marker `slow`.
  They load the real embedding model or call an LLM.
  To run them, use `uv run pytest -m slow`.
- Some tests in `tests/test_kits.py` need a real kit catalog.
  Set `QM_KITS_ROOT` to its folder, else pytest skips these tests.

## Web UI

### A. Vite dev server

Use this for work on the web UI.
The browser shows each change immediately.

1. Start the [backend](#backend).
2. Create the settings file:

   ```bash
   git submodule update --init
   cd webui
   npm ci
   cp .env.example .env
   ```

3. In `webui/.env`, set `VITE_OIDC_AUTHORITY` to the value of `QM_OIDC_ISSUER`.
   Set `VITE_OIDC_CLIENT_ID` to the client id of the web UI.
   Without these values, the web UI does not start.
   You do not need them with the
   [sign-in bypass](#dev-auth-bypass-no-identity-provider).
4. Start the web UI on <http://localhost:5173>:

   ```bash
   npm run dev
   ```

The dev server sends `/api`, `/kits`, `/docs`, `/changelog.json` and
`/auth/dev` to `http://localhost:8000`.
It does not send `/dav` there.

### B. Production-style (SPA served by FastAPI)

Use this to see how the web UI works in production.
The backend then serves the web UI, the API and the MCP endpoint at
<http://localhost:8000>.

1. Build the web UI:

   ```bash
   cd webui
   npm run build
   ```

2. Add this line to `server/.env`:

   ```bash
   QM_WEBUI_DIST=../webui/dist
   ```

3. Start the [backend](#start-without-task).

The web UI now gets its configuration from `/config.js`, not from the `VITE_*`
values.
The [sign-in bypass](#dev-auth-bypass-no-identity-provider) of the web UI does
not work here, so you need an [identity provider](#an-oidc-provider-for-the-web-ui).
Or set `QM_AUTH_DISABLED=true` in `server/.env` to work without sign-in.

### Checks

```bash
cd webui
npm run test                # unit tests
npm run type-check          # types only
npm run build               # types and production build
npm run check:no-dev-auth   # after a build: the sign-in bypass is not in it
npm run format              # correct the format
```

## Dev auth bypass (no identity provider)

The bypass lets you work without an identity provider.
The server creates its own tokens (HS256) and accepts them beside real ones.
`task run` turns it on.

:::{warning}
Never set these variables in production.
Everybody who can reach the server could then get every role.
:::

To turn it on without Task:

1. Add these lines to `server/.env`:

   ```bash
   QM_DEV_AUTH_ENABLED=true
   QM_DEV_SHARED_SECRET=replace-this-with-a-long-random-text
   ```

2. Add this line to `webui/.env`:

   ```bash
   VITE_DEV_AUTH=true
   ```

3. Start the backend with `--env-file .env`, and the web UI with `npm run dev`.

- **Turn it off for one run:** `VITE_DEV_AUTH=false task run`.
  The web UI then uses the identity provider in `webui/.env`.
- **Token for a script:** `GET /auth/dev/token` returns one.
  This command prints one without a running server:

  ```bash
  cd server
  uv run python -m app.dev_auth
  ```

- **Roles:** the tokens have every role that is configured.
  To test fewer rights, set `QM_DEV_ROLES` in `server/.env`, for example
  `QM_DEV_ROLES=ai-skill-editor,team-design`.
  An empty value means no roles.

These parts keep the bypass out of production:

- Without `QM_DEV_SHARED_SECRET`, the server rejects HS256 tokens.
- Without `QM_DEV_AUTH_ENABLED`, the routes `/auth/dev/*` do not exist.
- `npm run build` removes the code from the web UI.
  `npm run check:no-dev-auth` checks this, also in CI.

## An OIDC provider for the web UI

To work with real sign-in, you need a public client at your provider.
[Authentication](../operator/authentication.md) has the steps for Keycloak and
Microsoft Entra ID.
For local work, the client needs these values:

Client id
: `quartermaster-webui`.
  For another id, set `VITE_OIDC_CLIENT_ID` for the Vite dev server and
  `QM_WEBUI_OIDC_CLIENT_ID` for the backend.

Client type
: Public, without a client secret.

Flow
: Authorization code with PKCE, method `S256`.

Redirect addresses
: `http://localhost:5173/auth/callback` for the Vite dev server.
  `http://localhost:8000/auth/callback` for the production style.

Web origins
: `http://localhost:5173` and `http://localhost:8000`.

To call the API without the web UI, get a token as described in
[Clients without a browser](../operator/authentication.md#clients-without-a-browser).

### Behind a port-forward or reverse proxy

In production style, the redirect address is
`<QM_RESOURCE_BASE_URL>/auth/callback`.
If you open the server at another address, set `QM_RESOURCE_BASE_URL` to the
address in the browser.
For example, for a port forward from 50007 to 8000:

```bash
QM_RESOURCE_BASE_URL=http://localhost:50007
```

Then add the new redirect address and the new web origin to the client at the
provider.
The Vite dev server uses its own address and needs no change.

## WebDAV on your computer

`/dav` serves the kit catalog as a network drive.
It needs HTTPS unless you change this in `server/.env`:

```bash
QM_DAV_REQUIRE_TLS=false
```

1. Create an app token in the web UI: *Connect > App tokens*.
2. Mount the drive, for example with [rclone](https://rclone.org).
   Any username works, and the token is the password:

   ```bash
   rclone config create kits webdav vendor=other \
     url=http://localhost:8000/dav/ user=me pass=<app-token>
   mkdir -p ~/kits
   rclone mount kits: ~/kits --vfs-cache-mode writes
   ```

If you use a file with [kit layers](../operator/kit-layers.md), add the name of
a layer to the address: `/dav/<layer>/`.

## Documentation

The documentation is Markdown in `docs/`, and Sphinx renders it.
`contract.md` and `CHANGELOG.md` in the root are also pages.
From the root of the repository:

```bash
task docs
```

- The result is `docs/_build/html/index.html`.
- A warning is an error, for example for a link to a heading that does not
  exist.
  CI and the image build use the same command.
- The [Python API reference](api/index.md) comes from the docstrings.
- A new page needs an entry in the `toctree` of the `index.md` beside it.
- To see the pages at `/docs` of your server, set
  `QM_DOCS_DIST=../docs/_build/html` in `server/.env`.
- Write `ghcr.io/exhuma/quartermaster:alpha` in Docker examples.
  The release build replaces `alpha` with the channel of the release.

## Changelog entries

`changelog.in` is the source of the changelog.
Each line is one change that a user, an operator or an agent can see.
Do not add lines for refactoring, builds or tests.

Add your line above the newest release, below the line that names the columns.
Do not put a semicolon into the text, because it separates the columns:

```text
unreleased    ; fixed    ; [UI] The search finds kits by their summary ; ; ; ; Before, it compared names only.
```

| Column | Content |
| --- | --- |
| version | `unreleased` |
| type | `added`, `changed`, `fixed`, `removed`, `security`, `support`, `doc` |
| subject | One sentence with an audience in front |
| issues | GitHub issue numbers, or empty |
| internal | Empty |
| highlight | `x` for an important change, else empty |
| detail | One or more sentences, or empty |

The audience is one of these:

- `[MCP]`: the tools and answers that agents see
- `[UI]`: the web UI
- `[API]`: the REST API
- `[Ops]`: installation and operation

`task changelog` writes `CHANGELOG.md` and
`server/app/assets/text/changelog.json`, which the web UI shows.
Do not edit these two files.
The tool leaves out `unreleased` lines, so a normal change does not modify them.
The [release](releasing.md) gives your line its version.

If operators, catalog maintainers or agents must do something for your change,
also describe it in [Upgrading](../upgrading.md).

## Docker image

The build context is the root of the repository:

```bash
docker build -f server/Dockerfile . -t quartermaster
```

`task docker-build` does the same and also puts the version, the commit and the
build time into the image.
The image contains the server, the web UI, the documentation and the embedding
model, but no kits.
[Operations](../operator/operations.md) tells you how to run it.
[Logs](../operator/operations.md#logs) and
[issues for missing kits](../operator/operations.md#let-agents-request-kits) are
also there.
