# Quartermaster

**Quartermaster** is a self-hosted **MCP server** that serves versioned
**AI instruction kits** to coding agents over an authenticated HTTP
endpoint — so agents load architecture preferences, tooling choices, and
hard-won experience *on demand*, per task, without the kit files ever
residing in the target project repository.

> **What is MCP?** The [Model Context Protocol][mcp] is an open standard
> that lets AI assistants discover and call tools exposed by a server.
> Quartermaster exposes its kit catalog as MCP tools, so any MCP-aware
> coding tool (Claude Code, VS Code/Copilot, Cursor, …) can query it.

Quartermaster ships as two parts:

- **`server/`** — a FastAPI + FastMCP backend exposing the MCP endpoint,
  a `/api` REST admin API, and a `/dav` WebDAV authoring endpoint.
- **`webui/`** — a Vue 3 + Vuetify single-page app to read and edit kits and
  prompts, connect agents and see how the catalog is used.

**The kit catalog is *not* part of this repository.** Kits are *data*,
supplied at runtime from a separate kit-catalog checkout (dev) or a
mounted volume (production) via the `QM_KITS_ROOT` setting. This keeps the
releasable server image independent of any (possibly private) kit content.

Running it locally? See [`DEVELOPMENT.md`](docs/developer/development.md).

---

## Quick start

**Just want to try it locally, without an identity provider?** Follow the
**[Fast start](docs/developer/development.md#fast-start-no-identity-provider)** — server +
web UI running in a few minutes using the built-in dev-auth bypass.

### Run with Docker (production-style)

This path uses real authentication, so it needs an OpenID Connect provider and a kit
catalog to mount:

```bash
# 1. Build the image (build context is the repository ROOT).
docker build -f server/Dockerfile . -t quartermaster

# 2. Run it, pointing QM_KITS_ROOT at your own kit-catalog checkout.
docker run --rm -p 8000:8000 \
  -e QM_OIDC_ISSUER=https://auth.example.com/realms/your-realm \
  -e QM_OIDC_AUDIENCE=quartermaster \
  -e QM_RESOURCE_BASE_URL=http://localhost:8000 \
  -e QM_KITS_ROOT=/data/kits \
  -v /path/to/your/kit-catalog:/data/kits \
  quartermaster

# 3. Check it is up.
curl -s http://localhost:8000/livez
```

Quartermaster exposes several health probes:

- `GET /livez` — liveness (the process is up). `GET /health` is a
  backward-compatible alias.
- `GET /readyz` — readiness (the kit catalog is present and loadable).
- `GET /healthz` — full health, including whether the identity provider is reachable.

The MCP endpoint is then served (authenticated) at
`http://localhost:8000/kits/mcp`. Prefer the prebuilt image? Pull a
**channel** (`:stable`, `:beta`, `:alpha`) or a pinned version from
`ghcr.io/exhuma/quartermaster` instead of building — see
[RELEASING.md](docs/developer/releasing.md) for the versioning and channel scheme. For a
production deployment behind Traefik, see
[Self-hosting with Docker + Traefik](#self-hosting-with-docker--traefik).

---

## MCP server

### What it does

The server speaks the [Model Context Protocol][mcp] (Streamable HTTP
transport) and exposes these kit tools:

| Tool | Description |
|---|---|
| `resolve_kits(task, context?, limit?, max_sections_per_kit?, pins?, …)` | The discovery entry point. Ranks the kits by their descriptions against the task and returns each with its description, skill URI and a `version_note` when a newer major of the kit exists. Only the first kit carries its `always_load` sections inline and its other relevant sections under `fetch_on_demand`; the agent reads the other kits' skills when the work needs them. |
| `get_kit(name, version?, sections?, pin?)` | Returns Markdown for the named kit, for clients that cannot read the skill files. Pass `sections` to load only specific sections; omit it for the full guide. Without `version` or `pin`, the served major follows the [pin rules](docs/user/version-pins.md). |
| `search_kit_content(query, limit?)` | Free-text search over kit metadata and section text, for a literal phrase such as a config key or an error message. Each hit names its skill and the skill file of every matched section. |
| `compare_kit_versions(name, from_version, to_version)` | Summarises changelog entries between two versions and warns when any change would affect end-users. |

Every kit major is also served as an MCP skill at `skill://v<N>/<kit>/` (see
[Kits as MCP skills](docs/user/skills.md)), so clients that read MCP
resources load sections without a tool call.

It also exposes prompt-catalog tools, for reusable agent instructions your
team maintains (distinct from the static `list_prompts`/`get_prompt` canned
templates):

| Tool | Description |
|---|---|
| `list_catalog_prompts()` | Lists catalog prompts visible to the caller (merged shared + private). |
| `get_catalog_prompt(name)` | Returns one prompt's rendered Markdown body. |
| `create_catalog_prompt(name, body, title="", description="")` | Creates a prompt in the caller's private overlay. |
| `update_catalog_prompt(name, body, title="", description="")` | Replaces a prompt in the caller's private overlay. |
| `delete_catalog_prompt(name)` | Deletes a prompt from the caller's private overlay. |

Writes from these five tools are always scoped to the caller's private
overlay; author shared/team prompts via `/api/prompts` or WebDAV instead —
see [The prompts catalog](docs/user/prompts-catalog.md).

Every request to the MCP endpoint must be authenticated.  By default this
means `Authorization: Bearer <token>` with a JWT from your identity provider.
Optionally, fixed headers (`X-Client-Id` + `X-Client-Secret`) can be
enabled for clients that cannot complete OAuth/JWT flows.

[mcp]: https://modelcontextprotocol.io

### How agents should use it

Kits are meant to be selected **per task**, not pinned once per project. Do
*not* hard-code a fixed kit list in `CLAUDE.md` / `AGENTS.md`: a static list
loads too much or too little, and what a task touches often only emerges
during the conversation. For example, an app with no authentication plus a
request to "add auth" may resolve to OIDC only after some discussion — bringing
OIDC kits into scope that were irrelevant when the task began.

So for each new task an agent should:

1. **Resolve** — call `resolve_kits(task="…", context="…")` with a plain
   description of the work and what it is about; the server matches the task
   against the kit descriptions and returns the matching kits, best first, with
   the first kit's core sections inlined. Kits made only for other fields than
   the context are left out.
2. **Load lean** — read another kit's skill (`SKILL.md`, or `get_kit(name)`)
   and pull the sections listed under `fetch_on_demand` only when the work
   reaches them, from the kit's skill files or with
   `get_kit(name, sections=[…])`.
3. **Re-resolve** — call `resolve_kits` again when the work changes shape
   mid-task.

The server ships this workflow as MCP-level `instructions`, so compliant
clients surface it automatically on connect. Your repositories need no setup.
Hard-coding kits is acceptable only when a project's relevant kits are
genuinely stable.

When a kit ships a **breaking change** it gains a new major (`v2`) alongside
`v1`. Agents keep following the major they chose by passing **pins** on each
call (`resolve_kits(task, pins={…})`, `get_kit(name, pin=…)`): from their
system prompt, or, for a coding agent in a repository, from a
`.quartermaster.toml` file. An operator can add server-side pin profiles
matched by a token claim. An unpinned multi-version kit is served per
`QM_UNPINNED_POLICY` (by default its newest major).
See [Kit version pins](docs/user/version-pins.md).

Agents work out the context by themselves. To fix it for a repository, or for
an agent that does not pass on server instructions, add this optional section
to `AGENTS.md` (or `CLAUDE.md`). The `integrate_project` prompt does it for an
agent:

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
says when it helps.

### Architecture

```
Coding tool (VS Code / Cursor / Claude)
      │  HTTPS POST /kits/mcp
      │  Authorization: Bearer <token>
      ▼
Traefik (TLS termination only — no auth middleware)
      │  HTTP :8000
      ▼
quartermaster (FastAPI + FastMCP)
   ├─ JWTAuthMiddleware  ← validates RS256/ES256 JWT
   └─ POST /kits/mcp      ← MCP streamable-HTTP endpoint
         │
         └─ reads kit instructions/ section files from QM_KITS_ROOT
            (an external catalog mounted at /data/kits)
```

Authentication terminates **inside the application**.  Traefik handles
TLS only and carries no auth middleware for this service.

### Identity provider

Any OpenID Connect provider works. [Authentication](docs/operator/authentication.md)
covers the settings and the setup of Keycloak and Microsoft Entra ID.

### Obtaining a token

Service accounts and other clients without a browser request an access token
with the `client_credentials` grant and export it as `QUARTERMASTER_TOKEN`; see
[Clients without a browser](docs/operator/authentication.md#clients-without-a-browser).
The token expires after the lifetime set at the provider.

### Optional: fixed-header auth for Copilot coding agent

If your Copilot coding-agent integration sends fixed headers instead of
bearer tokens, enable this mode in `server/.env`:

```bash
QM_COPILOT_AUTH_ENABLED=true
QM_COPILOT_AUTH_TIMEOUT_SECONDS=3.0
```

The server validates `X-Client-Id` and `X-Client-Secret` by requesting a token
from the identity provider with `grant_type=client_credentials`. The token must
be valid for `QM_OIDC_AUDIENCE`. Revocation and secret rotation are
therefore controlled in the IDP.

Then configure repository MCP settings in GitHub with matching headers:

```json
{
  "mcpServers": {
    "quartermaster": {
      "type": "http",
      "url": "https://quartermaster.example.com/kits/mcp",
      "tools": [
        "resolve_kits",
        "get_kit",
        "search_kit_content",
        "compare_kit_versions"
      ],
      "headers": {
        "X-Client-Id": "$COPILOT_MCP_CLIENT_ID",
        "X-Client-Secret": "$COPILOT_MCP_CLIENT_SECRET"
      }
    }
  }
}
```

Set `COPILOT_MCP_CLIENT_ID` and `COPILOT_MCP_CLIENT_SECRET` as secrets
in the repository's `copilot` environment.

### Integrating with coding tools

#### Claude Code (interactive OAuth — no Dynamic Client Registration)

Claude Code authenticates to remote MCP servers over OAuth. It normally
relies on RFC 7591 **Dynamic Client Registration** (DCR), but it does
**not** require it: Claude Code also accepts a **pre-configured public
client** and performs an Authorization Code + **PKCE** flow. Users get
browser-based SSO with automatic token refresh and no long-lived secret to
copy around.

The client is shared by all users and has no secret. Its redirect URI is
`http://localhost:8080/callback`; see
[MCP clients](docs/operator/authentication.md#mcp-clients).

**Connect Claude Code:**

```bash
claude mcp add --transport http quartermaster \
  https://quartermaster.example.com/kits/mcp \
  --client-id quartermaster-cli --callback-port 8080
```

A browser window opens for the login; Claude Code stores and
refreshes the token automatically. Verify with `/mcp` inside Claude Code,
then call `resolve_kits` with a short task description.

For **headless/CI** use where no browser is available, use the
service-account `client_credentials` flow instead and pass the token as a
header (mutually exclusive with OAuth — when an `Authorization` header is
set, Claude Code does not fall back to the OAuth flow):

```bash
claude mcp add --transport http quartermaster \
  https://quartermaster.example.com/kits/mcp \
  --header "Authorization: Bearer $QUARTERMASTER_TOKEN"
```

#### VS Code (GitHub Copilot)

Add to the **project** `.vscode/mcp.json` (safe to commit — contains
no secrets):

```json
{
  "servers": {
    "quartermaster": {
      "type": "http",
      "url": "https://quartermaster.example.com/kits/mcp",
      "headers": {
        "Authorization": "Bearer ${env:QUARTERMASTER_TOKEN}"
      }
    }
  }
}
```

`${env:QUARTERMASTER_TOKEN}` is resolved from the shell
environment at connection time.

#### Cursor

Add to `~/.cursor/mcp.json` (user-global, not per-project):

```json
{
  "mcpServers": {
    "quartermaster": {
      "url": "https://quartermaster.example.com/kits/mcp",
      "headers": {
        "Authorization": "Bearer ${env:QUARTERMASTER_TOKEN}"
      }
    }
  }
}
```

#### Claude Desktop

Add to `~/.config/claude/claude_desktop_config.json` (Linux) or
`~/Library/Application Support/Claude/claude_desktop_config.json`
(macOS):

```json
{
  "mcpServers": {
    "quartermaster": {
      "type": "streamable-http",
      "url": "https://quartermaster.example.com/kits/mcp",
      "headers": {
        "Authorization": "Bearer ${env:QUARTERMASTER_TOKEN}"
      }
    }
  }
}
```

> **Note** — HTTP MCP support in Claude Desktop is subject to the
> version you are running.  Check the Claude Desktop release notes if
> the server does not appear.

#### opencode

opencode can connect either via interactive **OAuth** (browser SSO with token
refresh) or a **static bearer token** header. OAuth is nicer day-to-day; the
header is simplest for headless/CI.

##### Option A — OAuth (browser login)

Quartermaster advertises a **public** OAuth client: `authorization_code` +
PKCE (`S256`), no client secret, no Dynamic Client Registration. The client
**must be public** — a confidential client (one with a secret) passes
the browser step but fails the token exchange with `invalid_client`.

1. Configure the client as **public** at the provider, with the authorization
   code flow and PKCE (`S256`).
2. Register opencode's OAuth callback as a redirect URI of that client. The
   default is `http://127.0.0.1:19876/mcp/oauth/callback`.
3. Add the server, answering **No** to "Do you have a client secret?", then
   authenticate:

   ```bash
   opencode mcp add      # type: remote
                         # url:  https://quartermaster.example.com/kits/mcp
                         # OAuth: yes; client id: <public-client-id>; secret: no
   opencode mcp auth quartermaster
   ```

   Open the printed URL (or let it launch a browser), approve, and opencode
   stores + refreshes the token. Verify with `opencode mcp debug quartermaster`.

**Customizing the redirect URI/port.** If `19876` is taken, or you tunnel a
specific port and want to pre-register it, set `redirectUri` under the
server's `oauth` config (recent opencode builds support this), then register
**that exact URI** at the provider:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "quartermaster": {
      "type": "remote",
      "url": "https://quartermaster.example.com/kits/mcp",
      "oauth": {
        "clientId": "<public-client-id>",
        "redirectUri": "http://127.0.0.1:3118/mcp/oauth/callback"
      }
    }
  }
}
```

opencode binds its callback listener to the host/port/path of `redirectUri`
and sends the same value as `redirect_uri`. If your opencode build predates
this option, register (or tunnel) the default `…:19876/…` URI instead.

##### Option B — static bearer token (no browser)

Disable OAuth and supply a service-account token via a header
(opencode interpolates `{env:VAR}` at startup):

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "quartermaster": {
      "type": "remote",
      "url": "https://quartermaster.example.com/kits/mcp",
      "enabled": true,
      "oauth": false,
      "headers": {
        "Authorization": "Bearer {env:QUARTERMASTER_TOKEN}"
      }
    }
  }
}
```

See [Obtaining a token](#obtaining-a-token). opencode reads the header at
startup, so the token must outlast your session: re-export it and restart
opencode when it expires.

> **Troubleshooting.** If the browser shows "Authentication Successful" but
> opencode reports "OAuth completion failed", the token exchange failed —
> almost always because the client is **confidential**; switch it to
> public (above). If the provider shows the token *was* issued and opencode still
> fails, you may have hit a known opencode bug ([#17822][oc-issue]); update
> opencode or use Option B.

[oc-issue]: https://github.com/anomalyco/opencode/issues/17822

### Self-hosting with Docker + Traefik

#### Build

Build context must be the **repository root**:

```bash
docker build -f server/Dockerfile . -t quartermaster
```

#### Configure

```bash
cd server
cp .env.example .env
# Edit .env — fill in QM_OIDC_ISSUER, QM_OIDC_AUDIENCE, QM_RESOURCE_BASE_URL.
# QM_KITS_ROOT is set to /data/kits by docker-compose (the mounted catalog).
```

> **Set `QM_RESOURCE_BASE_URL` to the origin the browser/client actually
> reaches** (your public domain, or a `host:port` if you front the server
> with a port-forward or reverse proxy) — not the in-container port. The
> server derives the web UI's OIDC redirect URI from it
> (`<QM_RESOURCE_BASE_URL>/auth/callback`) and renders it into `/config.js` at
> runtime, so a mismatch breaks the browser login. Register that exact
> redirect URI in the web UI's client at your provider.

#### Deploy

```bash
cd server
docker compose up -d
```

The `docker-compose.yml` expects:
- An external Docker network named `traefik-proxy`.
- A running Traefik v3 instance on that network with an entrypoint
  named `websecure` and a cert resolver named `letsencrypt`.
- The hostname label inside `docker-compose.yml` adapted to your
  domain (`ADAPT` comment marks the line).
- A bind-mount of your kit catalog at `/data/kits` (`ADAPT` comment
  marks the line).

For running the server **and the web UI** locally, see
[`DEVELOPMENT.md`](docs/developer/development.md). For running the container in production —
mounts, volumes, and a staged rollout of the `resolve_kits` inference (local
embeddings first, then an external LLM) — see [`OPERATIONS.md`](docs/operator/operations.md).

### Configuration reference

Every operator-settable input is an environment variable prefixed `QM_`.
`server/.env.example` is a convenient annotated starting point you can copy
to `.env`, but the table below is the authoritative reference.

| Name | Required | Purpose | Default |
|---|---|---|---|
| `QM_AUTH_DISABLED` | No | **Trusted environments only — never set in production.** Run fully auth-less: no JWT middleware, no User-Agent gate, every caller is one local user with all roles, OIDC discovery off. Makes the two required `QM_OIDC_*` vars optional. | `false` |
| `QM_OIDC_ISSUER` | Yes† | Issuer URL of the OpenID Connect provider, exactly as its discovery document states it. See [Authentication](docs/operator/authentication.md). †Optional when `QM_AUTH_DISABLED=true`. | — |
| `QM_OIDC_AUDIENCE` | Yes† | Value the `aud` claim of access tokens must contain. †Optional when `QM_AUTH_DISABLED=true`. | — |
| `QM_OIDC_USER_ID_CLAIM` | No | Claim that identifies a user for good; private kits, private prompts and app tokens belong to its value. Use `oid` for Entra. | `sub` |
| `QM_ROLE_CLAIMS` | No | Claim paths that list a user's roles, comma-separated; the roles of all paths are merged. See [Roles and teams](docs/operator/teams.md). | `realm_access.roles,resource_access.{audience}.roles,roles` |
| `QM_ADMIN_ROLE` | No | Role that may change company-wide kits and shared prompts and manage all app tokens. Without it nobody can. | `ai-skill-admin` |
| `QM_EDITOR_ROLE` | No | Role that may change the kits of the holder's own teams. | `ai-skill-editor` |
| `QM_WEBUI_OIDC_CLIENT_ID` | No | Public client id of the web UI. | `quartermaster-webui` |
| `QM_MCP_CLIENT_ID` | No | Public client id for MCP clients, shown in the snippets of the *Connect* page. | unset |
| `QM_RESOURCE_BASE_URL` | Yes | Public origin (scheme + host) as reached by the browser; drives OAuth metadata and the SPA redirect URIs. Required even in auth-less mode. | — |
| `QM_KITS_ROOT` | No* | Kit catalog directory. Required at runtime (the catalog is external). | `/data/kits` (Docker image) |
| `QM_KIT_LAYERS_FILE` | No | TOML file of ordered kit layers, which also declares the teams. Overrides `QM_KITS_ROOT`. Read at startup; an invalid file aborts startup. See [Kit layers](docs/operator/kit-layers.md). | unset |
| `QM_PRIVATE_KITS_ROOT` | No | Folder of the users' private kits. Point it at the data volume in production, outside the kit folders. | `server/var/private-kits` |
| `QM_PROMPTS_ROOT` | No | Single-root prompts catalog directory, mirrors `QM_KITS_ROOT` for the separate prompts catalog. Unlike kits, no root is required at all — omitting it (and `QM_PROMPT_LAYERS_FILE`) is valid; private-overlay prompts still work. | unset |
| `QM_PROMPT_LAYERS_FILE` | No | TOML file of ordered named prompt layers, same shape as `QM_KIT_LAYERS_FILE`. Takes precedence over `QM_PROMPTS_ROOT` when both are set. | unset |
| `QM_PRIVATE_PROMPTS_ROOT` | No | Per-owner private prompt overlay root, mirrors `QM_PRIVATE_KITS_ROOT`. Point at a writable data volume in production. | `server/var/private-prompts` |
| `QM_CLIENT_REGISTRY_PATH` | No | Registered-client state file. | `/data/client_registry.json` (Docker image) |
| `QM_APP_TOKENS_PATH` | No | Hashed WebDAV app-token store. | `/data/app_tokens.json` (Docker image) |
| `QM_APP_TOKEN_MAX_ABSENCE_DAYS` | No | Days without a login at the identity provider after which a user's app tokens stop working. See [App tokens](docs/operator/authentication.md#app-tokens). | `30` |
| `QM_DAV_REQUIRE_TLS` | No | Refuse WebDAV Basic credentials over plain HTTP. | `true` |
| `QM_WEBUI_DIST` | No | Built SPA directory; unset means the SPA is not served. | unset |
| `QM_OAUTH_SCOPES` | No | Space-separated scopes requested by the web UI and advertised to MCP clients. | `openid profile email` |
| `QM_TLS_CA_BUNDLE` | No | PEM CA bundle for TLS to the identity provider. | system trust store |
| `QM_TLS_INSECURE_SKIP_VERIFY` | No | Disable TLS verification of the identity provider (POC only — never in production). | `false` |
| `QM_COPILOT_AUTH_ENABLED` | No | Accept fixed-header (`X-Client-Id`/`X-Client-Secret`) auth for clients that cannot present a bearer token. | `false` |
| `QM_COPILOT_AUTH_TIMEOUT_SECONDS` | No | Token-endpoint timeout for fixed-header auth. | `3.0` |
| `QM_COPILOT_AUTH_SCOPE` | No | Scope requested for fixed-header clients. Entra needs `api://<api-client-id>/.default`. | unset |
| `QM_GITHUB_OWNER` | No | GitHub owner for kit-gap issue materialization (all of owner/repo/token required to activate). | unset (feature off) |
| `QM_GITHUB_REPO` | No | GitHub repository for kit-gap issue materialization. | unset (feature off) |
| `QM_GITHUB_TOKEN` | No | GitHub token permitted to create issues in the configured repo. | unset (feature off) |
| `QM_GITHUB_DEFAULT_ASSIGNEE` | No | Default assignee applied to created kit-gap issues. | unset |
| `QM_EMBEDDINGS_ENABLED` | No | Use local embeddings for `resolve_kits` selection and on-demand section ranking. When off (or the dependency is absent) selection runs on BM25 only. | `true` |
| `QM_EMBEDDINGS_MODEL` | No | Embedding model id loaded by `fastembed`. | `BAAI/bge-small-en-v1.5` |
| `QM_EMBEDDINGS_CACHE_DIR` | No | Directory for model files + cached kit-document embeddings. The Docker image bakes the model in here at build time; keep any override off the `/data` volume (a bind mount there masks the baked model). | `/app/embeddings` (Docker image) |
| `QM_EMBEDDINGS_MIN_SCORE` | No | Minimum cosine similarity for an on-demand section to be offered. | `0.30` |
| `QM_LLM_PROVIDER` | No | Optional LLM that reranks the retrieved kits in `resolve_kits`: `openai` (OpenAI-compatible endpoint) or `anthropic`. Unset disables the rerank (BM25 and embeddings still work). | unset (feature off) |
| `QM_LLM_BASE_URL` | No | Base URL for the OpenAI-compatible endpoint (Ollama/vLLM/llama.cpp/cloud). Required for `openai`. | unset |
| `QM_LLM_MODEL` | No | Model id passed to the configured LLM backend. Required when a provider is set. | unset |
| `QM_LLM_API_KEY` | No | API key/token for the LLM backend. Required for `anthropic`; optional for local `openai` servers. | unset |
| `QM_LLM_TIMEOUT_SECONDS` | No | Per-request LLM timeout; on timeout the fused order is kept. | `8.0` |
| `QM_SELECTION_CANDIDATES` | No | Number of retrieved kits passed to the LLM rerank (at least the call's `limit`). | `25` |
| `QM_SELECTION_MIN_SCORE` | No | Cosine similarity to the task that the best kit must reach. Below it, `resolve_kits` lists the kits with `confidence: "low"` and inlines none. The value belongs to the embedding model: choose a new one when you change `QM_EMBEDDINGS_MODEL`. People writing in another language than the kit descriptions are flagged more often; an LLM rerank or a multilingual model helps. `0` turns it off. | `0.55` |
| `QM_ELICITATION_ENABLED` | No | Let `resolve_kits` ask the user (MCP elicitation) to clarify an empty or vague task, when the call is interactive and the client can be asked. Set `false` for a non-interactive deployment (unattended agents): no call is asked, whatever its `interactive` argument. Open questions are always returned as `needs_clarification`. | `true` |
| `QM_DOMAIN_MIN_SCORE` | No | How much closer a caller's context must be to a catalog domain than to the closest of a fixed list of everyday fields, for the domain to fit. Kits made only for domains that do not fit are left out; a lower value leaves out less. Belongs to the embedding model. See [Operations](docs/operator/operations.md#the-context-of-a-task-and-domains). | `-0.08` |
| `QM_DOMAIN_MAX_GAP` | No | How far below the closest domain's similarity another domain may lie and still fit clearly. The kits of one further away stay for the agent to judge from `QM_DOMAIN_SURE_SCORE` on, and are left out below it. | `0.08` |
| `QM_DOMAIN_SURE_SCORE` | No | The score, on the scale of `QM_DOMAIN_MIN_SCORE`, from which a domain fits clearly. Below it the kits of the domain stay, but none is inlined and the agent is told to judge whether they apply. A value not above `QM_DOMAIN_MIN_SCORE` turns this off. | `0` |
| `QM_DEV_AUTH_ENABLED` | No | **Dev only — never set in production.** Local auth bypass / token-minting routes. | `false` |
| `QM_DEV_SHARED_SECRET` | No | **Dev only — never set in production.** HS256 signing secret for dev tokens. | unset (HS256 rejected) |
| `QM_DEV_ROLES` | No | **Dev only — never set in production.** Comma-separated roles that dev tokens carry. Empty: none. | unset (every configured role) |
| `QM_UNPINNED_POLICY` | No | How a multi-version kit is served when no pin covers it: `latest` or `earliest`. A matching pin profile can override it. | `latest` |
| `QM_PIN_PROFILES_FILE` | No | TOML file of server-side pin profiles: per-kit pins and an unpinned policy for callers whose token carries a given claim. Read at startup; a missing or malformed file aborts startup. See [Kit version pins](docs/user/version-pins.md). | unset (no profiles) |
| `QM_KNOWN_TOOLS_FILE` | No | Plain text file of tool IDs the deployment knows, one per line (`#` comments allowed). When set, a kit whose `requires_tools` names an unlisted ID gets a catalog warning; the kit stays usable. A missing or unreadable file aborts startup. | unset (no check) |
| `QM_SKILLS_LISTING` | No | What MCP `skills/list` (and `resources/list`) advertise of the kits served as skills: `none` lists no kit, `all` lists every major of every kit the caller can see. `skills/get` and reading a `skill://` URI work for every visible kit either way. See [Kits as MCP skills](docs/user/skills.md). | `none` |
| `QM_MCP_INSTRUCTIONS_FILE` | No | Path to a Markdown file served verbatim as the MCP `instructions` instead of the bundled text. Read at startup; a missing, unreadable or empty file aborts startup. The bundled hint about the gap tools is not appended. Keep it below 4,096 characters: Claude Code cuts longer ones. | unset (bundled text) |
| `QM_LOG_LEVEL` | No | Console log level when `QM_LOG_CONFIG` is unset. | `INFO` |
| `QM_LOG_CONFIG` | No | Path to a TOML `dictConfig` file for full logging control. | unset (colored console) |
| `QM_METRICS_PROMETHEUS_ENABLED` | No | Mount a Prometheus `GET /metrics` pull endpoint (needs the `telemetry` extra). OTLP push uses the standard `OTEL_*` env vars. See [OBSERVABILITY.md](docs/operator/observability.md). | `false` |
| `QM_METRICS_ALLOW_ANONYMOUS` | No | Serve `/metrics` without auth. When false it requires app-token Basic (the `/dav` token); set true only when isolated at the network layer. | `false` |
| `QM_METRICS_SECTION_LEVEL` | No | Emit per-section fetch metrics (`qm.section.fetches`); higher cardinality. | `false` |

\* `QM_KITS_ROOT` is optional only because the Docker image defaults it to
`/data/kits`; the server needs a kit catalog at that path to serve anything.

### Upgrading

Quartermaster keeps no database and runs no migrations. All persistent state
lives on the `/data` volume:

- the kit catalog, if you mount it there;
- `client_registry.json` (registered client User-Agents);
- `app_tokens.json` (hashed app tokens and the roles of their owners);
- private kits and private prompts, if you point `QM_PRIVATE_KITS_ROOT` and
  `QM_PRIVATE_PROMPTS_ROOT` there;
- `metrics.db` (figures of the *Metrics* page).

To upgrade:

1. **Back up the `/data` volume** first (a plain copy of the directory is
   sufficient — it is just files).
2. Pull the new image tag — a channel (`:stable`, `:beta`, `:alpha`) or a
   pinned version — from `ghcr.io/exhuma/quartermaster`.
3. Recreate the container against the same `/data` volume, preserving it
   across the upgrade (do **not** delete or recreate the volume).

There are no data migrations to run; the new container reads the existing
state as-is. [Upgrading](docs/upgrading.md) lists the settings and files to
change for each release.

---

## The kit catalog

Quartermaster serves a catalog of kits but does **not** contain one. The
catalog lives in its own repository and is supplied to the server via
`QM_KITS_ROOT`. You can author and edit kits in three ways:

- **Directly in the catalog repository** — kits are plain Markdown +
  `index.toml`/`applicability.json` files. Edits are visible to a running
  server immediately (kit reads are uncached).
- **Through the web UI** — kit CRUD over the `/api` admin API.
- **Over WebDAV** — mount the catalog as a network drive via the `/dav`
  endpoint and author kits with a coding agent.

Kits follow **semantic versioning**: the major version is encoded in the
directory structure (`v1/`, `v2/`, …); minor and patch changes are
recorded in each kit's `CHANGELOG.md` without creating a new folder. Use
`compare_kit_versions` via the MCP server to see what changed between two
versions and whether the change affects end-users.

For the full kit structure, metadata schema, and versioning rules, see
[`AUTHORING_KITS.md`](docs/user/authoring-kits.md).

---

## The prompts catalog

Quartermaster also serves a catalog of **reusable prompts** — single
Markdown files of agent instruction text, distinct from the server's
built-in canned prompts (`greet`,
`integrate_project`, fetched via `list_prompts`/`get_prompt`). Catalog
prompts are user/team-authored content, analogous to kits but simpler: no
versions, no sections.

Unlike the kit catalog, **no shared root is required** — every user's
private-overlay prompts (`QM_PRIVATE_PROMPTS_ROOT`) work even with nothing
configured. To add a shared/team catalog, set `QM_PROMPTS_ROOT` (single
root) or `QM_PROMPT_LAYERS_FILE` (multiple named layers, same TOML shape as
kit layers).

Author prompts three ways: directly in the catalog directory, over the
`/api/prompts` REST API (the shared catalog needs the admin role), over
WebDAV, or — for your own private prompts only — via the
`create_catalog_prompt`/`update_catalog_prompt`/`delete_catalog_prompt` MCP
tools (always scoped to your private overlay, never the shared catalog).

For the full picture — the file format, the MCP tools, and how catalog
prompts differ from canned prompts — see
[The prompts catalog](docs/user/prompts-catalog.md).

---

## AI assistant instructions

See [`.ai/rules.md`](.ai/rules.md) for rules that apply when AI coding
assistants work inside this repository.
