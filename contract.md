# Quartermaster contract

This document is the cross-cutting contract for the Quartermaster server and
its web UI. The instruction kits this project follows (`stack-fastapi-vuetify`,
`module-api-design`, `module-auth-oidc`, `module-auth-oidc-vue`,
`module-vue-vuetify`, `module-fastapi`) treat this file as the single anchor
for decisions that span the front and back ends. Read it before changing the
API surface, the authentication flow, the runtime configuration, or the shared
data types.

## Configuration

All server configuration is read from environment variables, namespaced with
the **`QM_` prefix** (per `module-fastapi`). The canonical loader is
`app.config.Settings` (pydantic-settings, `env_prefix="QM_"`). A handful of
values are read at import/bootstrap time outside `Settings`
(`QM_KITS_ROOT` for the `/dav` mount, `QM_WEBUI_DIST`, `QM_LOG_LEVEL`,
`QM_LOG_CONFIG`, `QM_DEV_AUTH_ENABLED`); these use the same prefix explicitly
so the namespace is consistent everywhere.

Browser/SPA build-time variables follow the Vite convention and are **not**
prefixed with `QM_` (`VITE_*`); they are baked into, or injected at runtime
into, the front-end bundle and never read by the server's `Settings`.

| Variable | Required | Purpose |
| --- | --- | --- |
| `QM_OIDC_ISSUER` | yes | Issuer URL of the OpenID Connect provider; endpoints and keys are discovered from it. |
| `QM_OIDC_AUDIENCE` | yes | Value the `aud` claim of access tokens must contain. |
| `QM_OIDC_USER_ID_CLAIM` | no | Claim holding the stable user id (default `sub`). |
| `QM_RESOURCE_BASE_URL` | yes | Public origin (scheme+host) as reached by the browser; drives OAuth metadata + SPA redirect URIs. |
| `QM_WEBUI_OIDC_CLIENT_ID` / `QM_MCP_CLIENT_ID` | no | Public client ids of the web UI and of MCP clients. |
| `QM_KITS_ROOT` | no* | Kit catalog directory. Required at runtime (the catalog is external); the Docker image defaults it to `/data/kits`. |
| `QM_CLIENT_REGISTRY_PATH` / `QM_APP_TOKENS_PATH` | no | JSON state files; persist on the data volume in production. |
| `QM_APP_TOKEN_MAX_ABSENCE_DAYS` | no | Days without a login of the owner after which app tokens are rejected (default 30). |
| `QM_DAV_REQUIRE_TLS` | no | Refuse WebDAV Basic over plain HTTP (default true). |
| `QM_KIT_LAYERS_FILE` | no | TOML file of kit layers and teams (see [Roles, teams and visibility](#roles-teams-and-visibility)); overrides `QM_KITS_ROOT`. Read at startup; invalid file fails startup. |
| `QM_ROLE_CLAIMS` | no | Claim paths that list the caller's roles, merged (default `realm_access.roles,resource_access.{audience}.roles,roles`). |
| `QM_ADMIN_ROLE` / `QM_EDITOR_ROLE` | no | Names of the two rights roles (default `ai-skill-admin`, `ai-skill-editor`). |
| `QM_PRIVATE_KITS_ROOT` | no | Folder of the users' private kits; one subfolder per owner. |
| `QM_WEBUI_DIST` | no | Built SPA directory; unset → SPA not served. |
| `QM_OAUTH_SCOPES` | no | Scopes the web UI requests and MCP clients are told to request. |
| `QM_COPILOT_AUTH_ENABLED` / `QM_COPILOT_AUTH_TIMEOUT_SECONDS` / `QM_COPILOT_AUTH_SCOPE` | no | Fixed-header auth for clients that cannot present a bearer token. |
| `QM_TLS_CA_BUNDLE` / `QM_TLS_INSECURE_SKIP_VERIFY` | no | TLS verification for calls to the identity provider. |
| `QM_GITHUB_OWNER` / `QM_GITHUB_REPO` / `QM_GITHUB_TOKEN` / `QM_GITHUB_DEFAULT_ASSIGNEE` | no | Enable GitHub issue materialization for gap requests. |
| `QM_DEV_AUTH_ENABLED` / `QM_DEV_SHARED_SECRET` / `QM_DEV_ROLES` | no | **Dev only** — local auth bypass and the roles of its tokens (unset: every configured role). Never set in production. |
| `QM_SELECTION_CANDIDATES` / `QM_SELECTION_MIN_SCORE` | no | `resolve_kits` selects kits by their descriptions (BM25 + embeddings, reciprocal rank fusion), only over kits the caller may see; with `QM_LLM_*` set, the LLM reranks the top `QM_SELECTION_CANDIDATES` (default 25). `QM_SELECTION_MIN_SCORE` (default 0.55, for the default embedding model; 0 turns it off) is the cosine similarity the best kit must reach: below it the kits are listed with `confidence` `low` and none is inlined, unless the LLM rerank succeeded. The `engine` diagnostic is `hybrid`, `bm25` (no embeddings) or either with `+rerank`. Read per request. |
| `QM_ELICITATION_ENABLED` | no | `true` (default) lets `resolve_kits` ask the user to clarify when the call is interactive and the client can be asked; `false` never asks. Open questions are returned as `needs_clarification` either way. |
| `QM_DOMAIN_MIN_SCORE` / `QM_DOMAIN_MAX_GAP` / `QM_DOMAIN_SURE_SCORE` | no | When a caller's `context` fits a domain (see [Caller context](#caller-context)): how much closer it must be to the domain than to the closest everyday field (default -0.08), how far below the closest domain another may lie to fit clearly (0.08, at least 0), and the score from which it fits clearly (0). They belong to the embedding model. Read per request. |
| `QM_UNPINNED_POLICY` | no | `latest` (default) or `earliest`: how a multi-version kit no pin covers is served. |
| `QM_PIN_PROFILES_FILE` | no | TOML file of server-side pin profiles matched by a token claim; invalid file fails startup. |
| `QM_VERSION_POLICY_FILE` | no | Per-kit `min_version` / `deprecated` majors; `min_version` lifts unpinned picks. |
| `QM_KNOWN_TOOLS_FILE` | no | Plain text list of known tool IDs; kits whose `requires_tools` name others get a catalog warning. Unset = no check; unreadable file fails startup. |
| `QM_SKILLS_LISTING` | no | `none` (default) or `all`: what `skills/list` and `resources/list` advertise of the kits served as skills (see [Kits as MCP skills](#kits-as-mcp-skills)). |
| `QM_MCP_INSTRUCTIONS_FILE` | no | Markdown file served verbatim as the MCP `instructions`, replacing the bundled text; invalid file fails startup. |
| `QM_LOG_LEVEL` / `QM_LOG_CONFIG` | no | Runtime-configurable logging. |

`server/.env.example` enumerates every variable with inline guidance.

## Kit version resolution

The MCP kit tools (`resolve_kits`, `get_kit`) serve one
major version per kit, chosen by the first rule that applies
(`app.kits.resolve_effective_version`):

1. An explicit `version` argument.
2. The caller's pin: the `pins` entry (`resolve_kits`) or `pin` argument.
3. The pin of the first server-side pin profile whose `match` claim the
   caller's validated token carries (`QM_PIN_PROFILES_FILE`).
4. The unpinned policy: the matching profile's `unpinned`, else
   `QM_UNPINNED_POLICY` (`earliest` or `latest`).

A pin (rule 2 or 3) to a major that does not exist falls through to rule 4
with a `pin-invalid` advisory; a caller pin, valid or not, shadows the profile
pin. The `min_version` floor of `QM_VERSION_POLICY_FILE` lifts a rule-4 pick
only. A multi-version kit served below its latest major without a valid pin
carries a `version_advisory`. The server stores no per-caller pins: callers
pass them on every call, from their prompt or a repo's `.quartermaster.toml`.

Claims reach the MCP tools through `app.identity.current_claims()`: the full
claim set of a validated JWT, the user id claim and `azp` set to the client id
for fixed-header clients, the user id claim alone for app tokens, and `sub` in
auth-less mode.

## Roles, teams and visibility

**Roles** come from the caller's access token (`app.roles`, claim paths in
`QM_ROLE_CLAIMS`) and are never stored except with app tokens. `app.authz`
decides:

- `QM_ADMIN_ROLE`: change company-wide kit layers and shared prompts, list and
  revoke all app tokens. It gives no view of teams.
- `QM_EDITOR_ROLE`: change the layers of the teams the caller is in. Alone it
  allows nothing.
- A layer's `role`: membership of that team, which makes its kits visible.
- Missing or malformed roles count as none: company-wide kits, read-only.
  With `QM_AUTH_DISABLED=true` the local user holds every role.

App tokens carry the roles their owner had at the latest login (by the login
token's `iat`); a record without roles grants none.

**Teams.** A kit layer with a `role` is a team's; its name is the team id
(lowercase kebab-case). Company-wide layers shadow each other, last one wins,
with binding sections merged in. A team's layer is never merged with another.

**Visibility.** `app.visibility` decides what a caller sees, and every surface
asks it: MCP tools, skills, REST, WebDAV and metrics. Visible are the
company-wide layers, the caller's teams' layers, single kits one of
those teams subscribes to, and the caller's private kits. A hidden kit gives
exactly the answer of a kit that does not exist.

**Kit addresses.** `team/name` always addresses a team's kit. The bare `name`
belongs to the first of: the caller's private kit, the company-wide kit, the
caller's teams in config order, kits they subscribe to in config order. A kit is
listed once, under its bare name if it holds it. Tools, pins, skill URIs and
REST accept both forms.

**Offers and subscriptions.** A team offers a kit; that alone changes nothing
for anybody's agent. An editor of another team subscribes that team to one major
of it, and the members of that team get the kit in that major until it
unsubscribes or the offer is withdrawn. A subscription to a kit that is not
offered has no effect. Offers show only over REST, for people: `GET /api/offers`,
reads of a kit and its content under `/api/kits/layers/{team}/{name}`, and
`offers` in `/api/kit-suggestions`. MCP tools, skills, prompts and WebDAV never
mention one.

**`catalog.toml`** at the root of a kit layer (`app.catalog_rules`) holds
`mandatory` (kit addresses as the layer's audience sees them), `[offer]` (own
kit to the day it was offered), `[subscribe]` (`team/name` to the major
followed) and `[domains.<id>]` with a `description`. The two tables in the middle
have no effect in a company-wide layer. The file is read on every request. A malformed part counts as empty
and adds a catalog warning, so a broken file offers nothing. A file over 256 KB
is ignored as a whole. API edits keep comments and formatting.

**Kits that cannot be loaded** (`index.toml` or `applicability.json` malformed or
over 256 KB, a section file missing or no UTF-8) are never selected. Those who
see the layer get them listed as `broken` with the reason, and 409 for their
content. For other teams they do not exist.

## Caller context

`resolve_kits` takes an optional `context` (string): one or two sentences on
what the work is about, who it is for and its field. A kit major may tag itself
with `domains = [...]` in `instructions/index.toml`; the `catalog.toml` files
declare the domains. Layers merge in order, so a later one can redefine an id.
A kit a team subscribes to brings the ids it is tagged with, and never redefines
one the team's own layers declare.

With a context, a kit whose served major is tagged only with declared domains
that the context does not fit is left out, mandatory kits included. Untagged
kits always stay, and undeclared tags do not count. A context fits a domain when
it is about as close to the domain's closest description phrase as to the
closest of a fixed list of everyday fields (`QM_DOMAIN_MIN_SCORE`), and lies
close enough to the closest domain (`QM_DOMAIN_MAX_GAP`). One further away fits
unclearly from `QM_DOMAIN_SURE_SCORE` on, and not at all below it. Its kits rank
behind the others, unless an LLM reranked them. Without a ready embedding model
nothing is left out.

`left_out_by_context` in the response has, per domain, the number of kits left
out and of mandatory ones among them, plus a hint for the agent. It is absent
when nothing was left out.

A domain that fits with a score below `QM_DOMAIN_SURE_SCORE`, or that lies beyond
`QM_DOMAIN_MAX_GAP`, is unclear. A kit
that stays only because of unclear domains lists them under `only_for` and is
never inlined, whatever its rank. `unsure_by_context` then has these `domains`
and a hint: the agent judges, and skips these kits, mandatory ones included,
when its work is in none of the fields. Both are absent when every fit is clear.

Mandatory kits that remain carry `mandatory: true`
and are appended as pointers after the `limit` cut.

When a call carries no context, the response still carries the kits and, once
per conversation, `needs_clarification` with
`reason` `no_context`: an instruction for the agent, never asked of the user
through MCP elicitation. `include_diagnostics=true` reports `context_source`
(`none`, `agent`), `context_filter` (`none`, `applied`, `skipped`) and the
fitting `domains`. The context is never logged or stored; with an LLM
configured, the rerank prompt contains it.

## Conversations

`resolve_kits` returns a `session_id`, and `resolve_kits` and `get_kit` take one
(`app.conversation`). It stands for one agent's context window. An MCP session
does not: the sessionless protocol has none, and subagents share the session of
the agent that started them. The server continues an id only if this process
gave it to the same subject and it was used within `QM_RESOLVE_DEDUP_TTL_SECONDS`.
Any other id is no error: `resolve_kits` starts a new conversation and returns
its id, `get_kit` answers as if none was passed.

- **Dedup.** `always_load` sections the conversation got from `resolve_kits` or
  `get_kit` are left out of `always_load_markdown`, and their ids listed under
  `already_delivered`.
- **`next_step`** (string or `null`) names the returned kits of which the
  conversation got no text: mandatory ones, those to load if the description
  fits, and those to judge by `only_for`. It asks the agent to pass the
  `session_id` on. It never claims that an agent has a kit.
- Skill files are read without an id. They count neither for the dedup nor for
  `next_step`.

With `QM_RESOLVE_DEDUP_ENABLED=false` there is no `session_id`, and every
response is complete. Ids live in memory only and are never logged, exported or
stored with the metrics.

## Kits as MCP skills

Every kit major a caller can see is served as an Agent Skill over the MCP
Skills extension (`io.modelcontextprotocol/skills`, SEP-2640, beta), by
`app.skills.provider.KitSkillProvider`. The server advertises the extension
and the `resources` capability; `skills/list` and `skills/get` are bound on
the sessionless `2026-07-28` protocol only, `resources/read` on both eras.

- **URI scheme.** `skill://v<N>/<kit>/<file>`, or
  `skill://v<N>/<team>/<kit>/<file>` for a kit addressed as `team/name`: the
  skill path is everything before the file, its last segment (the skill
  `name`) is the kit name, and
  `<file>` is `SKILL.md` or `<section-id>.md`. A kit whose name is not a valid
  Agent Skills name (lowercase letters, digits, single hyphens, at most 64
  characters), or whose optional `applicability.json` is invalid, is not
  served as a skill. `skill://v<N>/<kit>/_manifest` is
  FastMCP's JSON file listing for clients without the extension.
- **`SKILL.md` generation.** Generated per kit major from the merged kit
  (binding sections and layer shadowing as for `get_kit`). Frontmatter, in this
  order: `name` (kit name), `description` (the major's `index.toml` summary,
  cut to 1024 characters), `metadata.version` (`v<N>`) and, when the manifest
  declares any, `metadata.requires-tools` (the `requires_tools` IDs joined by
  spaces). Values are JSON string literals, which YAML reads as double-quoted
  scalars. The body is the `always_load` sections exactly as `resolve_kits`
  inlines them, then a `## More in this skill` list linking each other
  section as `[<title>](<id>.md): <gloss>`.
- **Files.** `SKILL.md` plus one `<id>.md` per section that is not
  `always_load`, with the text `get_kit(name, sections=[id])` returns.
  `always_load` sections are not served as separate files. A section with id
  `SKILL`, or a skill over 512 files or 16 MiB, makes the kit major
  unservable as a skill.
- **Digests.** Each file's digest is `sha256:<hex>` of the served bytes and
  its size is their length. Generation is deterministic, so a digest changes
  only when the content does. Generated skills are cached per kit major and
  caller layer set, keyed by a stat signature (majors per layer,
  `applicability.json` stat, and name, size, mtime and inode of every file in
  the major's `instructions/` in each layer); a catalog write is served on the
  next request.
- **Visibility.** As everywhere
  ([Roles, teams and visibility](#roles-teams-and-visibility)). For a caller who
  may not see a kit its URIs do not
  exist: `skills/get` fails with `-32602`, `resources/read` with "resource
  not found".
- **Listing.** `QM_SKILLS_LISTING` (read per request): `none` (default) makes
  `skills/list` and `resources/list` advertise no kit; `all` advertises
  every visible kit major. `skills/get` and `resources/read` serve every
  visible kit major regardless. Results carry `ttlMs: 0` and
  `cacheScope: "private"`.
- **The guide.** `skill://using-quartermaster/SKILL.md` is no kit: it is the
  canned prompt `using_quartermaster`, the same for every caller and always
  listed. The server instructions name both.
- **`resolve_kits`.** Each returned kit carries `skill`, the `SKILL.md` URI
  of the major it selected
  ([Kit version resolution](#kit-version-resolution)); omitted when that
  major is not servable as a skill. Digests stay out of the response (it is
  model context); `skills/get` lists them.
- **Dedup.** A read is always served in full and does not count as delivered
  ([Conversations](#conversations)). Clients compare the digests `skills/get`
  lists instead.

## REST API (`/api`)

Design follows `module-api-design`.

- **Media type.** All `/api` requests must send `Accept:
  application/vnd.instructions+json; v=1` (strict negotiation — bare
  `application/json`/`*/*` → **406**). Every `/api` response carries the same
  vendor `Content-Type`. **API versioning is by media type (`v=`), never by
  URL path segment.** The `{version}` path segments under `/api/kits` are
  kit-catalog *major versions* (domain data), not API versions.
- **URLs are nouns**, alternating collection/resource nodes, no verbs, no file
  extensions.
- **Status codes.**
  - `POST` that creates a resource → **201 Created** with a `Location` header
    pointing at the new resource URL.
  - `PUT` is idempotent replacement → **200**; the resources here
    (`applicability`, sections) are addressed by a known key, so a created-vs-
    replaced distinction is not surfaced. The mandatory list, offers and subscriptions of
    `/api/teams/{id}` and `/api/company-catalog` are the exception: `PUT`
    answers **201** when it changed the list and **200** when not.
  - `DELETE` is idempotent → **204 No Content**, no body, and a no-op (still
    204) when the target is already absent. On these lists it answers
    **200** with the refreshed page.
- **PATCH strategy.** Not currently offered. If partial updates are added, use
  JSON Merge Patch (RFC 7386) with the vendor media type; record the decision
  here first.
- **Long-running jobs.** None today. If added, return `202 Accepted` with a
  `Location` pointing at a status resource under `/api`.
- **Rights.** A caller without the right to change a visible resource gets
  **403**; a resource the caller may not see gives **404**, also on writes.
  `editable` on a kit says whether this caller may change it.
- **Client identification.** Non-browser clients must register their
  `User-Agent` (`POST /api/clients`, idempotent) before calling `/api`;
  unregistered non-browser UAs get **403** pointing at the registration route.
  This is an identification aid, not an auth gate.
- **Errors** are `{"detail": "..."}` with the mapped status (404/409/422/400).

## Authentication

Architecture follows `module-auth-oidc`; the Python resource server follows
`module-auth-oidc-python`; the SPA follows `module-auth-oidc-vue`.

- **Provider strategy: Option A — true OIDC.** Any provider with a discovery
  document and JWT access tokens works. There is no `/auth/exchange` endpoint
  and no provider-adapter layer.
- **Resource server.** `JWTAuthMiddleware` validates RS256/ES256 bearer JWTs
  against the provider's signing keys (discovered, cached, auto-rotating).
  `iss`, `aud`, `exp` and the user id claim are required; a token that cannot
  be checked because the provider is unreachable is rejected. Only `/api` and `/kits`
  require auth; the SPA shell, `/config.js`, health probes, and the well-known
  documents are public. Validation is enforced in middleware (not a per-route
  `Depends`) because the protected surface is the mounted FastMCP ASGI app, not
  individual route handlers.
- **Public client + PKCE.** The browser runs the authorization-code + PKCE
  (S256) flow; the public client uses `token_endpoint_auth_method=none` and
  never holds a client secret.
- **Token storage (SPA).** Tokens are held by `oidc-client-ts` in
  `sessionStorage` (cleared when the tab closes; not shared across tabs) — a
  deliberate trade-off favouring reduced persistence over cross-tab silent SSO.
  Silent renew is enabled; a re-auth loop breaker trips after repeated 401s to
  avoid redirect storms.
- **Dev bypass.** `module-dev-auth-bypass` — two independent gates
  (`QM_DEV_AUTH_ENABLED`, `QM_DEV_SHARED_SECRET`), both off by default, inert in
  production, and the `/auth/dev/*` router is a plain 404 unless explicitly
  enabled.
- **WebDAV (`/dav`).** HTTP Basic `username:app-token`; app tokens are
  server-issued opaque secrets stored hashed and bound to the minting
  user id. They also work as bearer tokens on `/api` and `/kits`, and as Basic
  password on `/metrics`. A token is rejected once its owner has not signed in
  at the identity provider for `QM_APP_TOKEN_MAX_ABSENCE_DAYS` (default 30), and
  an app token cannot mint another. Admins list and revoke all tokens through
  `GET /api/admin/app-tokens` and `DELETE /api/admin/app-tokens/{id}`. Basic over non-TLS is refused unless `QM_DAV_REQUIRE_TLS=false`.

## Shared data types

The SPA's business-object interfaces (`webui/src/types/`) are the agreed shape
of the API payloads. They are currently hand-maintained and kept in sync with
the FastAPI/Pydantic response models by review; the OpenAPI document
(`/openapi.json`, served behind auth) is the reference. If drift becomes a
problem, generate the TS types from the OpenAPI schema rather than editing them
by hand.

## Runtime config (SPA)

Per `module-runtime-config-spa`, the SPA is built once and configured at
runtime: the server renders `/config.js` (`window.__APP_CONFIG__`) from
`Settings`, with `VITE_*` build-time values as a dev fallback. Only public,
non-secret values are exposed (OIDC authority, public client id, redirect
URIs, same-origin API base). Security toggles (e.g. the dev-auth flag) are
never placed in the runtime global.
