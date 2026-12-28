# Operations

This page describes how to run the Quartermaster container: install, check,
upgrade and repair it.
[Configuration](configuration.md) lists all settings.

One container serves the web UI, the REST API, the MCP server and this
documentation.
It needs no database server.

## What you need

- A host with Docker and Docker Compose.
- A DNS name for the server, for example `qm.example.com`.
- A reverse proxy that serves this name over HTTPS.
  The examples use Traefik.
- An OpenID Connect provider, for example Keycloak or Microsoft Entra ID.
  Follow [Authentication](authentication.md) to register Quartermaster there.
- A kit catalog: a folder with [kits](../user/authoring-kits.md).
  The image contains no kits.
  You can start with an empty folder.

For a test without a provider and a proxy, see
[Running without authentication](#running-without-authentication-trusted-environments-only).

## Get the image

The image is `ghcr.io/exhuma/quartermaster`.
Its tags are release channels and versions:

| Tag | Content |
| --- | --- |
| `alpha` | The latest alpha, beta or stable release |
| `beta` | The latest beta or stable release |
| A version, for example `2026.12.24-beta.2` | This release only |

```bash
docker pull ghcr.io/exhuma/quartermaster:alpha
```

In production, use a version instead of a channel.
Then the server changes only when you change the tag.

## Prepare the folders

The container keeps its state in `/data`.
It reads the kit catalog from `/data/kits`.

| Path in the container | Content |
| --- | --- |
| `/data/kits` | The kit catalog |
| `/data/private-kits` | Private kits of the users |
| `/data/private-prompts` | Private prompts of the users |
| `/data/client_registry.json` | Registered API clients |
| `/data/quartermaster.db` | Users, sessions, app tokens, and spaces with the files of their sources |
| `/data/metrics.db` | Figures of the *Metrics* page |

:::{important}
Mount `/data` and `/data/kits` separately.
If you mount only `/data`, Docker puts an anonymous volume at `/data/kits`.
Kits in that volume are lost when you replace the container.
:::

The server runs as the user with the number 1001.
Give this user the catalog folder, because the server writes the lists of the
*Teams* page into it:

```bash
sudo mkdir -p /srv/kit-catalog
sudo chown -R 1001:1001 /srv/kit-catalog
```

A named Docker volume for `/data` gets the correct owner by itself.
Private kits are plain files: every person who can read the volume can read
them.

## Start the server with Compose and Traefik

This example needs a Traefik v3 proxy on the same host with:

- the external Docker network `traefik-proxy`;
- the entrypoint `websecure` for HTTPS;
- the certificate resolver `letsencrypt`.

1. Create a folder with the file `compose.yaml`:

   ```yaml
   services:
     quartermaster:
       image: ghcr.io/exhuma/quartermaster:alpha
       restart: unless-stopped
       env_file: .env
       volumes:
         - qm-data:/data
         - /srv/kit-catalog:/data/kits
       networks:
         - traefik-proxy
       labels:
         - traefik.enable=true
         - traefik.http.routers.quartermaster.rule=Host(`qm.example.com`)
         - traefik.http.routers.quartermaster.entrypoints=websecure
         - traefik.http.routers.quartermaster.tls=true
         - traefik.http.routers.quartermaster.tls.certresolver=letsencrypt
         - traefik.http.services.quartermaster.loadbalancer.server.port=8000

   volumes:
     qm-data:
       name: qm-data

   networks:
     traefik-proxy:
       external: true
   ```

2. Create the file `.env` in the same folder:

   ```bash
   QM_RESOURCE_BASE_URL=https://qm.example.com
   QM_OIDC_ISSUER=https://auth.example.com/realms/company
   QM_OIDC_AUDIENCE=quartermaster
   QM_OIDC_CLIENT_ID=quartermaster-web
   QM_OIDC_CLIENT_SECRET=<client-secret>
   QM_ENCRYPTION_KEY=<encryption-key>
   QM_MCP_CLIENT_ID=quartermaster-cli
   QM_PRIVATE_KITS_ROOT=/data/private-kits
   QM_PRIVATE_PROMPTS_ROOT=/data/private-prompts
   ```

3. Replace the names in both files with your own.
   `openssl rand -base64 32 | tr '+/' '-_'` creates the encryption key.
   [Authentication](authentication.md) has the steps for the other values.
4. Start the server:

   ```bash
   docker compose up -d
   ```

:::{important}
Do not lose the two `QM_PRIVATE_…` settings.
Without them, private kits and prompts lie inside the container.
They are lost when you replace it.
:::

### Rules for the proxy

- Do not add a sign-in at the proxy.
  Quartermaster does the sign-in itself, and agents cannot pass a second one.
- Use HTTPS.
  Browsers accept the session cookie over plain HTTP only from `localhost`.
- Pass the `Host` header on unchanged, and send `X-Forwarded-Proto: https` to
  the container.
  Traefik does both by default.
  Otherwise the provider refuses the redirect address of the sign-in, or the
  server refuses every change in the web UI.
- Allow requests of 30 seconds and bodies of 16 MB for `/api/runner/`, if you use
  [runners on other machines](sources.md#a-runner-on-another-machine).
- If the server is reachable from the internet, limit how often one address may
  call `/auth/login`.
  Each call stores a small record for ten minutes.
- Do not publish port 8000 of the container in an untrusted network.
  The container trusts the `X-Forwarded-*` headers of every sender.
- Run one container for each `/data` volume.
  The server keeps conversations in memory, and its state files are made for
  one process.

### What is public

These addresses work without a sign-in:

| Address | Content |
| --- | --- |
| `/` | Web UI, without any kits before the sign-in |
| `/docs/` | This documentation |
| `/api/docs`, `/api/openapi.json` | Description of the REST API |
| `/auth/` | Sign-in of the web UI |
| `/changelog.json` | Release notes |
| `/.well-known/oauth-*` | Discovery documents for MCP clients |
| `/livez`, `/health`, `/readyz`, `/healthz` | [Health checks](#check-the-health) |

These addresses need a sign-in:

| Address | Content | Sign-in |
| --- | --- | --- |
| `/kits/mcp` | MCP server | Access token or app token |
| `/api/` | REST API | Session of the web UI, access token or app token |
| `/api/runner/` | [Runners](sources.md) get work and deliver files | Token of the runner |
| `/metrics` | Prometheus metrics, if switched on | App token |

The page at `/api/docs` loads its scripts from `cdn.jsdelivr.net`.
If you do not want public documentation, block `/docs/`, `/api/docs` and
`/api/openapi.json` at the proxy.

REST clients other than browsers must also register their User-Agent.
This applies to `/api/` only, and not to runners.
*Connect → REST API* in the web UI has the steps.

## Check the installation

1. Check that the container is ready:

   ```bash
   curl -s https://qm.example.com/healthz
   ```

   The answer contains `"probe":"healthz","status":"ok"`.
2. Open `https://qm.example.com` in a browser and sign in.
   The *Kits* page lists your kits.
3. Open *Connect* and connect an agent.
   Ask it to call `resolve_kits` for a task from your catalog.
   The answer names your kits.
4. Create an app token under *Connect → App tokens*.
   Run `docker compose up -d --force-recreate` and reload the page.
   The token is still in the list.

Then [create the roles](teams.md).
Without the admin role, nobody can choose the kits that are mandatory for
everybody.

### Check the health

| Address | Question | Bad result |
| --- | --- | --- |
| `/livez`, `/health` | Does the process run? | No answer |
| `/readyz` | Do the kit folders exist? | 503 |
| `/healthz` | Do all parts work? | 503, or `degraded` |

- Use `/readyz` for a load balancer and `/healthz` for monitoring.
- `/healthz` answers 503 if a kit folder is missing.
- `/healthz` answers 200 with `"status":"degraded"` if the identity provider is
  not reachable or the export of metrics fails.
- An empty kit catalog is not an error.
- With `QM_AUTH_DISABLED=true`, `/healthz` is always `degraded`.

## Upgrade

The server updates its database at the start.
There is no separate migration step, but an older release may not be able to read
the updated database.

1. Read [Upgrading](../upgrading.md) for all releases between your version and
   the target version.
2. Stop the server and back up the state:

   ```bash
   docker compose stop
   docker run --rm -v qm-data:/data:ro -v "$PWD":/backup alpine \
     tar czf /backup/qm-data.tar.gz -C /data .
   ```

   Stop the server first, because a copy of a database in use can be damaged.
   Back up the kit catalog in the same way if it is not in version control.
3. Change the settings that the upgrade guide names.
4. Set the new version in `compose.yaml` and start the server:

   ```bash
   docker compose pull
   docker compose up -d
   ```

5. Do the [checks](#check-the-installation) again.

:::{danger}
Do not use `docker compose down -v` for an upgrade.
It deletes the volume with the private kits, the users and the app tokens.
:::

To go back, stop the server, set the old version, restore the backup and start
the server:

```bash
docker compose down
docker run --rm -v qm-data:/data -v "$PWD":/backup alpine \
  sh -c 'find /data -mindepth 1 -delete && tar xzf /backup/qm-data.tar.gz -C /data'
docker compose up -d
```

## Optional functions

### Several kit folders and teams

To serve kits from several folders, see [Kit layers](kit-layers.md).
To give teams their own kits, see [Roles and teams](teams.md).
Mount every folder that the layers file names.

### A shared prompts catalog

For a [prompts catalog](../user/prompts-catalog.md) that all users share:

1. Put the prompts into a folder and mount it, for example at `/data/prompts`.
2. Set `QM_PROMPTS_ROOT=/data/prompts`.
3. Create the container again.

**Check:** the *Prompts* page of the web UI lists the shared prompts.

### Let agents request kits

Agents can report a missing or incomplete kit as an issue on GitHub or GitLab.
Set the values for one of the two.

For a repository on `github.com`:

```bash
QM_ISSUE_BACKEND=github
QM_GITHUB_OWNER=example
QM_GITHUB_REPO=kit-catalog
QM_GITHUB_TOKEN=<token>
```

For GitLab, also on your own server:

```bash
QM_ISSUE_BACKEND=gitlab
QM_GITLAB_BASE_URL=https://gitlab.example.com
QM_GITLAB_PROJECT_ID=example/kit-catalog
QM_GITLAB_TOKEN=<token>
```

- The token needs the right to read and create issues in this project.
- Agents get two more tools: `check_existing_gap_issue` and
  `request_clarification_or_addition`.
- Agents write the title and the text of the issue.
  Do not use a public repository if your tasks are confidential.
- Without these settings, agents do not see the tools.

**Check:** connect an agent again.
Its list of tools contains the two names.

### Add an external LLM

An LLM can sort the kits that the server finds, and remove those that do not
fit.
Each `resolve_kits` call then sends one request to the LLM.
If the request fails, the server uses its own order.

:::{important}
The LLM receives the task, the context and the names and descriptions of the
kits.
Use a provider that may see this data.
:::

For an endpoint with the OpenAI API, such as Ollama or vLLM:

```bash
QM_LLM_PROVIDER=openai
QM_LLM_BASE_URL=http://ollama:11434/v1
QM_LLM_MODEL=llama3.1
```

Set `QM_LLM_API_KEY` too if the endpoint needs a key.
If the LLM runs in another container, put both containers into the same Docker
network.

For Anthropic:

```bash
QM_LLM_PROVIDER=anthropic
QM_LLM_MODEL=claude-haiku-4-5-20251001
QM_LLM_API_KEY=<key>
```

Choose a small and fast model.
The time limit is `QM_LLM_TIMEOUT_SECONDS`.

**Check:** call `resolve_kits` with `include_diagnostics=true`.
The field `engine` ends with `+rerank`.

## Kit selection

`resolve_kits` compares a task with the descriptions of the kits.
It compares words, and it compares the meaning with an embedding model.
The model is part of the image and needs no network.
You need no setting for it.

After a start, the server prepares the model in the background.
Until the log contains `embedding model warmed at startup`, it compares words
only.

An agent sees with `include_diagnostics=true` how the server selected the kits:

| `engine` | Meaning |
| --- | --- |
| `hybrid` | Words and meaning |
| `bm25` | Words only |
| `hybrid+rerank` | Words and meaning, then the LLM |
| `bm25+rerank` | Words only, then the LLM |

(weak-matches)=
### Weak matches

If the best kit is less similar to the task than `QM_SELECTION_MIN_SCORE`,
probably no kit applies.
The answer then has `confidence` `low`.
It names the kits, but contains no kit text, and the agent decides.

- The value belongs to the embedding model.
  If you change the model, choose another value.
- Tasks in another language than the kit descriptions often count as weak.
  An external LLM or a multilingual embedding model helps.
- If an external LLM answers, its decision replaces this check.

### The context of a task and domains

Agents can tell `resolve_kits` what the work is about.
This text is the `context`.
Kits can belong to
[domains](../user/authoring-kits.md#domains-kits-for-different-fields), the
fields that they are made for.
The server leaves out kits whose domains do not fit the context.

- Kits without a domain always stay.
- Without a context, all kits stay.
- If the embedding model is not ready or is off, all kits stay.

The server gives each domain a score.
For this, it also compares the context with a fixed list of everyday fields,
such as cooking, travel or law.
The score is the similarity to the domain, minus the similarity to the closest
everyday field.
A score can be negative.

Fits clearly
: The score is at least `QM_DOMAIN_SURE_SCORE`, and the domain is close to the
  best domain.
  The kits stay.

Unclear
: The score is lower, but at least `QM_DOMAIN_MIN_SCORE`.
  Or the score is high enough, but the domain is far behind the best domain.
  The kits stay, but come without their text.
  The agent decides if they apply.

Does not fit
: All other cases.
  The kits are left out, mandatory kits too.

A domain is far behind if its similarity is more than `QM_DOMAIN_MAX_GAP` below
that of the best domain.

- If agents miss kits that they need, lower `QM_DOMAIN_MIN_SCORE`.
- If agents get kit text for the wrong field, raise `QM_DOMAIN_SURE_SCORE`.
- If agents must open kits that clearly belong to the work, lower
  `QM_DOMAIN_SURE_SCORE`.
- If you change the embedding model, choose all three values again.
  [Evaluating kits](../user/evaluating-kits.md#cases-with-a-context) shows how
  to measure them.

The server does not log or store the context.
If you use an external LLM, the server sends the context to it.

**Check:** call `resolve_kits` with a `context` and
`include_diagnostics=true`.
`context_filter` is `applied`, and `domains` lists the domains that fit.
`skipped` means that the embedding model was not ready.

### Use another embedding model

1. Mount a writable folder outside `/data/kits`, for example at
   `/data/embeddings`.
2. Set `QM_EMBEDDINGS_CACHE_DIR` to this folder.
3. Set `QM_EMBEDDINGS_MODEL` to a model that
   [FastEmbed supports](https://qdrant.github.io/fastembed/examples/Supported_Models/).
4. Create the container again.
   The server downloads the model, so it needs access to the internet.
5. Choose new values for `QM_SELECTION_MIN_SCORE` and the three
   `QM_DOMAIN_…` settings.

### Run without internet access

The server makes no connections to the internet with the default settings.
It connects only to your identity provider.
The external LLM, the issue backend, the export of metrics and another
embedding model add connections.

## Logs

The server writes its logs to the output of the container:

```bash
docker compose logs -f quartermaster
```

Set `QM_LOG_LEVEL=DEBUG` for more detail.
The logs contain user ids and client addresses, but no task texts.

For another format or destination, use a file for `QM_LOG_CONFIG`.
The file has the
[`dictConfig` schema](https://docs.python.org/3/library/logging.config.html#logging-config-dictschema)
of Python, in TOML.
This example writes one JSON object per line:

```toml
# /data/logging.toml
version = 1
disable_existing_loggers = false

[formatters.jsonlines]
"()" = "app.logging_config.JsonLinesFormatter"

[filters.correlation]
"()" = "app.logging_config.CorrelationIdFilter"

[handlers.console]
class = "logging.StreamHandler"
formatter = "jsonlines"
filters = ["correlation"]
stream = "ext://sys.stdout"

[root]
level = "INFO"
handlers = ["console"]
```

1. Save the file outside the container, for example as `logging.toml` next to
   `compose.yaml`.
2. Add `./logging.toml:/data/logging.toml:ro` to `volumes`.
3. Set `QM_LOG_CONFIG=/data/logging.toml`.
4. Create the container again.

Each line has the keys `ts`, `level`, `logger`, `cid` and `message`.
Errors also have `exc`, and messages about the sign-in have `attributes`, for
example `turnstile.reason`.
`cid` identifies the request.
The server returns the same value in the header `X-Correlation-ID`.
The access log lines of the web server stay plain text.

To write to a file instead, replace the handler:

```toml
[handlers.console]
class = "logging.handlers.RotatingFileHandler"
formatter = "jsonlines"
filters = ["correlation"]
filename = "/var/log/quartermaster/app.log"
maxBytes = 10485760
backupCount = 5
```

Mount a folder at `/var/log/quartermaster` that the user 1001 can write.
Other handlers of Python work too, for example `SysLogHandler` for syslog.
To send the logs to an OpenTelemetry collector, see
[Observability](observability.md).

## Running without authentication (trusted environments only)

:::{danger}
Do not set `QM_AUTH_DISABLED=true` on a server that other people can reach.
Every person who reaches the port can read, change and delete all kits.
:::

For a test on your own computer, you can run the server without an identity
provider:

```bash
docker run -d --name quartermaster -p 127.0.0.1:8000:8000 \
  -e QM_AUTH_DISABLED=true \
  -e QM_ENCRYPTION_KEY="$(openssl rand -base64 32 | tr '+/' '-_')" \
  -e QM_RESOURCE_BASE_URL=http://localhost:8000 \
  -e QM_PRIVATE_KITS_ROOT=/data/private-kits \
  -e QM_PRIVATE_PROMPTS_ROOT=/data/private-prompts \
  -v qm-data:/data \
  -v /srv/kit-catalog:/data/kits \
  ghcr.io/exhuma/quartermaster:alpha
```

- Every request comes from one local user with all roles and all teams.
- The web UI opens without a sign-in.
- Agents cannot change anything, as on a server with sign-in.
- The server answers only under `localhost`, `127.0.0.1` and the host name in
  `QM_RESOURCE_BASE_URL`.
  Under any other name it answers 403.
- `QM_ENCRYPTION_KEY` is required here, too.
- The log shows the warning `AUTH DISABLED` at startup.

**Check:** open `http://localhost:8000`.
The *Kits* page opens at once.

## Troubleshooting

Look at the logs first: `docker compose logs quartermaster`.

### The container stops at startup

The last lines of the log name the setting or the file.

`resource_base_url`, `QM_OIDC_…` or `QM_ENCRYPTION_KEY` in the message
: Cause: a [required setting](configuration.md#required-settings) is missing.
  Check: `docker compose config` shows the values that the container gets.

The message names `QM_KIT_LAYERS_FILE`, or a layer
: Cause: the layers file has an error.
  Check: compare the file with [Kit layers](kit-layers.md).

The message says that the folder of a layer does not exist
: Cause: the catalog is not mounted, or its path is wrong.
  Check: the volumes in `docker-compose.yml` contain the folder.

A number setting in the message
: Cause: the value is empty or is not a number.
  Check: remove the line from `.env` to get the default.

### Users cannot sign in, or get status 401 or 503

The provider shows an error for the redirect URI
: Cause: the provider does not know the redirect URI, or the proxy changes the
  `Host` header or does not send `X-Forwarded-Proto`.
  Check: the provider allows `https://qm.example.com/auth/callback`, and the
  address in its error message is the same.

`Sign-in failed`
: Cause: the provider or the server refused the sign-in.
  Check: the log has the message `Sign-in failed` with the reason.

The web UI asks for a sign-in again and again
: Cause: the browser does not keep the session cookie, because the server is not
  reached over HTTPS.
  Check: the address in the browser starts with `https://`, or is `localhost`.

`the request must come from this website`
: Cause: the proxy changes the `Host` header or does not send
  `X-Forwarded-Proto`, so the server does not recognise its own web UI.
  Check: [the rules for the proxy](#rules-for-the-proxy).

`the token is not valid`
: Cause: the token is not for Quartermaster, or is from another provider.
  Check: the claim `aud` of the token contains the value of `QM_OIDC_AUDIENCE`,
  and `iss` is the value of `QM_OIDC_ISSUER`.

Status 503
: Cause: the server does not reach the provider, does not trust its
  certificate, or `QM_OIDC_ISSUER` differs from the issuer in the discovery
  document.
  Check: `/healthz` shows `degraded`, and the log of the server has the reason.
  If your provider has an internal certificate, set `QM_EXTRA_CA_CERTS`.

An app token does not work
: Cause: the token was revoked, or its owner did not sign in for a long time.
  Check: the owner signs in to the web UI, then try again.
  See [App tokens](authentication.md#app-tokens).

### Status 403 or 406

`403 Unrecognised client`
: Cause: nobody registered the User-Agent of a REST client.
  Check: the web UI describes the registration under *Connect → REST API*.

`406` from an `/api/` address
: Cause: the request has no `Accept: application/vnd.instructions+json` header.
  Check: add the header to the request.

A user cannot change the lists on the *Teams* page
: Cause: the user does not have the necessary role, or the layer is read-only.
  Check: see [Check what a user has](teams.md#check-what-a-user-has).

### Kits are missing or wrong

The *Kits* page is empty
: Cause: the catalog folder is not mounted, or the kits lie one level too deep.
  A folder that is missing at the start stops the server.
  `/readyz` answers 503 if it disappears later.
  Check: `docker compose exec quartermaster ls /data/kits` lists the kit names.

One kit is missing or shows an error
: Cause: a file of the kit is not valid.
  Check: run the [catalog check](../user/authoring-kits.md#check-the-catalog).

A user with the correct role gets an error on the *Teams* page
: Cause: the user 1001 cannot write to the folder.
  Check: `docker compose exec quartermaster touch /data/kits/test` must work.
  Remove the file `test` after the check.

Private kits or app tokens are gone after an upgrade
: Cause: their files were inside the container.
  Check: `docker compose config` shows the volume at `/data` and the two
  `QM_PRIVATE_…` settings.

### Agents get the wrong kits

`engine` is `bm25`
: Cause: the embedding model is off, not ready or not found.
  Check: search the log for `embeddings unavailable` and
  `embedding warmup skipped`.

`engine` has no `+rerank`, although you set an LLM
: Cause: a setting of the LLM is missing, or the request failed.
  Check: search the log for `LLM rerank`.

Kits of a field are missing
: Cause: the context does not fit the domain.
  Check: `left_out_by_context` in the answer names the domains.
  See [The context of a task and domains](#the-context-of-a-task-and-domains).

[Diagnostics](../user/diagnostics.md) describes more checks for agents.
