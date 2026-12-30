# Development

This page tells you how to run Quartermaster from the source code, how to test
it, and how to write its documentation and changelog.

## Prerequisites

- **[uv](https://docs.astral.sh/uv/)** for the backend.
- **Python 3.14.**
  `server/.python-version` selects it, and uv downloads it if it is missing.
  The image uses the same version.
  The locked dependencies do not install on Python 3.15.
- **Node 22 and npm** for the web UI.
- **[Task](https://taskfile.dev)** for the shortcuts in `Taskfile.yaml`.
  `task --list` shows them.
- **Docker**, for the local identity provider and to build the image.

You do not need your own identity provider.
[A local one with test users](#sign-in-during-development) runs in a container.

## Repository layout

| Path | Content |
| --- | --- |
| `server/` | Backend: MCP endpoint, REST API |
| `server/tests/` | Tests of the backend |
| `webui/` | Web UI: Vue 3 and Vuetify |
| `deploy/dev/` | Identity provider and settings for development |
| `docs/` | This documentation |
| `scripts/` | Script for the release channels |

This repository contains no kits.
[AGENTS.md](https://github.com/exhuma/quartermaster/blob/main/AGENTS.md)
describes the modules of the server.

## Fast start

Do these steps in the root of the repository.

1. Create a folder with one kit, `server/var/kits`:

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

   Let the server read it:

   ```bash
   cat > server/var/runner.toml <<TOML
   [folders.kits]
   path = "$PWD/server/var/kits"
   spaces = ["*"]
   TOML
   ```

2. Install the dependencies and create `server/.env`:

   ```bash
   task setup
   ```

   In `server/.env`, remove the `#` before `QM_RUNNER_CONFIG`.

3. Start the identity provider, the backend and the web UI:

   ```bash
   task run
   ```

4. Open <http://localhost:5173> and select *Sign in*.
   Use `admin@example.com` with the password `password`.
   Create a space, and add a source of the kind *Folder on a runner* with the
   folder `kits`.
   The space shows **hello-kit**.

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
   cp ../deploy/dev/server.env .env
   ```

2. Start the server.
   Keep `--env-file .env`: without it, some parts of the server do not see the
   file, and the startup fails.

   ```bash
   uv run uvicorn app.main:app --reload --env-file .env \
     --timeout-graceful-shutdown 1
   ```

The server listens on <http://localhost:8000>.
To check it:

```bash
curl http://localhost:8000/readyz            # status "ok"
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
- One test in `tests/test_kits.py` checks a real kit catalog.
  Set `QM_TEST_CATALOG` to its folder, else pytest skips this test.

### Change a table

The models of the application's own tables have the base class
`app.database.Base`.
The tables of the libraries turnstile and purveyor belong to these.

1. Change the model.
2. Run `uv run pytest tests/test_migrations.py`.
   It fails, and lists what the database does not have yet.
3. Write a new file in `app/migrations/versions` with a higher number.
   Import nothing from `app`: a migration must do the same when the code has
   changed.

**Check:** the test passes, and `uv run ruff check .` finds no error.
The server migrates its database at the next start.

## Web UI

### A. Vite dev server

Use this for work on the web UI.
The browser shows each change immediately.

1. Start the [backend](#backend).
2. Install the dependencies:

   ```bash
   git submodule update --init
   cd webui
   npm ci
   ```

3. Start the web UI on <http://localhost:5173>:

   ```bash
   npm run dev
   ```

The dev server sends `/api`, `/auth`, `/kits`, `/docs` and `/changelog.json` to `http://localhost:8000`.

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

### Checks

```bash
cd webui
npm run test                # unit tests
npm run type-check          # types only
npm run build               # types and production build
npm run format              # correct the format
```

## Sign-in during development

`task dev:idp` starts [Dex](https://dexidp.io), a small identity provider, in a
container on <http://localhost:5556>.
`task run` does it for you.
`task dev:idp:down` stops it.

:::{warning}
Never use the files in `deploy/dev` in production.
Their passwords, secrets and keys are public.
:::

`deploy/dev/identity-provider.yaml` has these users.
Everybody's password is `password`:

| User | Roles |
| --- | --- |
| `reader@example.com` | None |
| `member@example.com` | `team-design` |
| `admin@example.com` | `ai-skill-admin` |

- **Linked roles:** `team-design` has an effect when an admin links it to a space.
- **Other roles or users:** change the file, and start the provider again.
- **Call the API without the web UI:** create an app token on the *Connect* page,
  and send it as `Authorization: Bearer <app-token>`.
- **No sign-in at all:** set `QM_AUTH_DISABLED=true` in `server/.env`.
  Then you do not need the provider, and you have every role.

### Another identity provider

Put its values into `server/.env`, and start `task backend` and `task frontend`
instead of `task run`.
[Authentication](../operator/authentication.md) has the steps for Keycloak and
Microsoft Entra ID.

The client of the web UI needs these redirect addresses:

- `http://localhost:5173/auth/callback` for the Vite dev server
- `http://localhost:8000/auth/callback` for the production style

The server takes the redirect address from the address in the browser.
If you use a port forward, for example from 50007 to 8000, also add
`http://localhost:50007/auth/callback`, and set `QM_RESOURCE_BASE_URL` to
`http://localhost:50007` for the addresses on the *Connect* page.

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
