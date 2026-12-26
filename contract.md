# Quartermaster contract

This page has the decisions that concern the server and the web UI together.
Read it before you change the API, the authentication, the runtime
configuration or the shared data types.
If a change breaks a decision, update this page in the same pull request.

The code follows these instruction kits: `stack-fastapi-vuetify`,
`module-fastapi`, `module-api-design`, `module-auth-oidc`,
`module-auth-oidc-python`, `module-auth-oidc-vue`, `module-vue-vuetify`,
`module-runtime-config-spa` and `module-dev-auth-bypass`.

## Configuration

[Configuration](docs/operator/configuration.md)
is the reference of all server settings.
This section has only the rules that the code must follow.

- Every setting of the server is an environment variable with the prefix `QM_`.
  `app.config.Settings` loads and checks them.
  Invalid settings stop the startup.
- OpenTelemetry reads its standard `OTEL_*` variables itself.
- Some code runs before `Settings` exists, or without it.
  It reads the environment directly: `QM_KIT_LAYERS_FILE` and `QM_KITS_ROOT`
  (WebDAV), `QM_AUTH_DISABLED`, `QM_DEV_AUTH_ENABLED`, `QM_WEBUI_DIST`,
  `QM_DOCS_DIST`, `QM_LOG_LEVEL`, `QM_LOG_CONFIG`, `QM_APP_VERSION` and
  `QM_APP_CHANNEL`.
  `Settings` also reads `server/.env`, but this code does not.
  Start the server with `--env-file .env`, as in
  [Development](docs/developer/development.md#backend).
- The build of the web UI reads variables with the prefix `VITE_`.
  The server never reads them.

These settings concern the server and the web UI.
The server puts them into `/config.js` ([Runtime config](#runtime-config-spa))
or returns them from `GET /api/integration`:

- `QM_RESOURCE_BASE_URL`: the public origin of the server.
  The redirect addresses of the web UI, the OAuth metadata and the MCP address
  come from it.
- `QM_OIDC_ISSUER`: the identity provider that the web UI signs in at.
  The server accepts only the tokens of this provider.
- `QM_WEBUI_OIDC_CLIENT_ID` and `QM_MCP_CLIENT_ID`: the public client ids of the
  web UI and of MCP clients.
- `QM_OAUTH_SCOPES`: the scopes that the web UI requests, and that the server
  tells MCP clients to request.
- `QM_AUTH_DISABLED`: the web UI does not sign in, and the server accepts every
  request.
- `QM_COPILOT_AUTH_ENABLED`: the *Connect* page shows a guide for clients with
  fixed headers.

## Kit version resolution

`resolve_kits` and `get_kit` serve one major version of each kit.
The first rule that applies selects it (`app.kits.resolve_effective_version`):

1. The `version` argument of `get_kit`.
2. The pin of the caller: an entry in `pins` (`resolve_kits`), or `pin`
   (`get_kit`).
3. The pin of the first pin profile that matches a claim of the caller's token
   (`QM_PIN_PROFILES_FILE`).
4. The policy for kits without a pin: `unpinned` of the matching profile, else
   `QM_UNPINNED_POLICY` (`latest` or `earliest`).

- A pin of the caller has priority over the pin of a profile, also if its major
  version does not exist.
- A pin to a major version that does not exist has no effect: rule 4 applies.
  The `version_note` of the kit names the pin.
- `min_version` in `QM_VERSION_POLICY_FILE` raises a selection of rule 4 only.
- In `resolve_kits`, a kit that is not served at its latest major version has a
  `version_note`, with or without a pin.
- The server does not store the pins of callers.
  Callers send them with each call, from their prompt or from
  `.quartermaster.toml`.

Pin profiles match the claims that `app.identity.current_claims()` returns:

- for an access token: all claims
- for a client with fixed headers: the user id claim and `azp`, both with the
  client id
- for an app token: the user id claim only
- without authentication: `sub`

## Roles, teams and visibility

**Roles** come from the caller's access token (`app.roles`).
`QM_ROLE_CLAIMS` lists the claim paths.
The server stores roles only with app tokens.
`app.authz` decides what a role allows:

- `QM_ADMIN_ROLE`: change company-wide kit layers and shared prompts, and list
  and revoke all app tokens.
  This role does not show the kits of teams.
- `QM_EDITOR_ROLE`: change the layers of the caller's own teams.
  Without a team, this role allows nothing.
- The `role` of a layer: membership of that team.
  It makes the kits of the team visible.
- No roles, or malformed roles: read company-wide kits only.
- With `QM_AUTH_DISABLED=true`, the local user has every role.

App tokens have the roles that their owner had at the latest sign-in, by the
`iat` claim.
A record without roles gives no rights.

**Teams.**
A kit layer with a `role` belongs to a team.
The name of the layer is the team id, in lowercase kebab-case.
If two company-wide layers have a kit of the same name, the last layer wins.
The binding sections of the lower layers stay in the kit.
The server never merges the layer of a team with another layer.

**Visibility.**
`app.visibility` decides what a caller sees.
MCP tools, skills, the REST API, WebDAV and the metrics all use it.
A caller sees these kits:

- the kits of the company-wide layers
- the kits of their teams
- the kits that one of their teams subscribes to
- their own private kits

The server answers for a hidden kit exactly as for a kit that does not exist.

**Kit addresses.**
`team/name` always means the kit of that team.
The name without a team belongs to the first of these kits:

1. the caller's private kit
2. the company-wide kit
3. the kit of one of the caller's teams, in the order of the layers file
4. a kit that these teams subscribe to, in the order of the layers file

A list contains each kit once.
Tools, pins, skill URIs and the REST API accept both forms.
The REST routes for shared kits (`/api/kits`) do not include private kits.
These have their own routes under `/api/private-kits`.

**Offers and subscriptions.**
When a team offers a kit, nothing changes for the agents of other teams.
An editor of another team subscribes that team to one major version.
The members of that team then get this major version.
This stops when the team unsubscribes or the owner withdraws the offer.
A subscription to a kit that is not offered has no effect.

Offers are for people, so only the REST API shows them:

- `GET /api/offers`
- the read routes of one kit under `/api/kits/layers/{team}/{name}`
- `offers` in the answer of `/api/kit-suggestions`
- the pages of a team under `/api/teams`

MCP tools, skills, prompts and WebDAV never name an offer.

**`catalog.toml`** at the root of a kit layer (`app.catalog_rules`) has these
parts:

- `mandatory`: kit addresses, as the audience of the layer sees them.
- `[offer]`: a kit of the layer, with the day of the offer.
- `[subscribe]`: `team/name`, with the major version.
- `[domains.<id>]`: a domain with a `description`.

`[offer]` and `[subscribe]` have no effect in a company-wide layer.
The server reads the file for each request.
A malformed part counts as empty and adds a catalog warning, so a broken file
offers nothing.
The server ignores a file of more than 256 KB.
Changes through the API keep the comments and the format of the file.

**Broken kits.**
The server never selects a kit that it cannot load.
Examples are a malformed `index.toml` or `applicability.json`, one of more than
256 KB, a missing section file, and a section file that is not UTF-8.
Callers who see the layer get the kit in lists, with `broken` and the reason,
and 409 for its content.
For other teams, the kit does not exist.

## Caller context

`resolve_kits` takes an optional `context`: one or two sentences on what the
work is about, who it is for and its field.
A major version of a kit can name domains with `domains = [...]` in
`instructions/index.toml`.
The `catalog.toml` files declare these domains.
The layers merge in order, so a later layer can define a domain again.
A kit that a team subscribes to brings its own domains.
It never changes a domain that the caller's own layers declare.

With a context, the server leaves out the kits that are made only for other
domains, also mandatory kits.
Kits without a declared domain always stay.
These rules decide if a context fits a domain (`app.domain_matching`):

1. The context fits a domain if it is about as close to the best phrase of the
   domain's description as to the closest everyday field.
   The list of everyday fields is fixed.
   `QM_DOMAIN_MIN_SCORE` is the limit.
2. The fit is clear only from `QM_DOMAIN_SURE_SCORE` on.
3. The fit is also not clear if another domain is closer by more than
   `QM_DOMAIN_MAX_GAP`.
   Such a distant domain fits only from `QM_DOMAIN_SURE_SCORE` on.
   Its kits come after the other kits, unless an LLM changed the order.

If `QM_DOMAIN_SURE_SCORE` is not above `QM_DOMAIN_MIN_SCORE`, every fit is clear
and distant domains do not fit.
Without a ready embedding model, the server leaves out nothing.

These fields of the response exist only when they apply:

- `left_out_by_context`: for each domain, the number of kits that the server
  left out and how many of them are mandatory, with a hint for the agent.
- `only_for` on a kit: the kit stays only because of domains without a clear
  fit, and the field names them.
  The server never includes the sections of such a kit.
- `unsure_by_context`: these domains, with a hint.
  The agent decides, and skips the kits if its work is in none of the domains.
  This is also true for mandatory kits.

Mandatory kits that stay have `mandatory: true`.
If the task does not match such a kit, the server adds it after the `limit`,
without its sections.

If a call has no context, the response still has the kits.
Once in each conversation it also has `needs_clarification` with the reason
`no_context`.
This is an instruction for the agent.
The server never asks the user for the context.

`include_diagnostics=true` adds `context_source` (`none` or `agent`),
`context_filter` (`none`, `applied` or `skipped`) and the `domains` that fit.
The server never logs or stores the context.
If an LLM is configured, the prompt for the order of the kits contains the
context.

## Conversations

`resolve_kits` returns a `session_id`.
Agents send it with later calls of `resolve_kits` and `get_kit`
(`app.conversation`).
It stands for the context window of one agent.
An MCP session is not the same: the sessionless protocol has none, and subagents
share the session of the agent that started them.

The server continues a conversation if these conditions are true:

- The same process gave the id to the same user.
- The last use was less than `QM_RESOLVE_DEDUP_TTL_SECONDS` ago.
- The server still has the conversation.
  It keeps the latest `QM_RESOLVE_DEDUP_MAX_SESSIONS`.

Another id is not an error.
`resolve_kits` starts a new conversation and returns its id.
`get_kit` answers as without an id.

- **No repeated text.**
  `always_load_markdown` leaves out the sections that the conversation already
  got from `resolve_kits` or `get_kit`.
  `already_delivered` lists their ids.
- **`next_step`** is a string or `null`.
  It names the returned kits of which the conversation has no text: the
  mandatory kits, the kits to load if the description fits, and the kits to
  judge by `only_for`.
  It also asks the agent to send the `session_id`.
- **Skill files** have no id.
  They change neither of these two.

With `QM_RESOLVE_DEDUP_ENABLED=false` there is no `session_id`, and each
response is complete.
Ids are in memory only.
The server never logs or exports them, and never stores them with the metrics.

## Kits as MCP skills

`app.skills.provider.KitSkillProvider` serves each visible major version of a
kit as an Agent Skill.
It uses the MCP Skills extension (`io.modelcontextprotocol/skills`, SEP-2640,
beta).
The server announces the extension and the `resources` capability.
`skills/list` and `skills/get` exist only on the sessionless protocol
`2026-07-28`.
`resources/read` exists on all protocol versions.

- **URI.**
  `skill://v<N>/<kit>/<file>`, or `skill://v<N>/<team>/<kit>/<file>` for a kit
  with the address `team/name`.
  `<file>` is `SKILL.md` or `<section-id>.md`.
  The name of the skill is the name of the kit.
  `skill://v<N>/<kit>/_manifest` is a JSON list of the files, for clients
  without the extension.
- **Not served.**
  A kit is not a skill if its name is not a valid Agent Skills name.
  Valid names have at most 64 characters: lowercase letters, digits and single
  hyphens.
  Other causes are an invalid `applicability.json`, a section with the id
  `SKILL` that is not `always_load`, more than 512 files, and more than 16 MiB.
- **`SKILL.md`.**
  The server generates it from the merged kit, as for `get_kit`.
  - The frontmatter has this order: `name`, `description`, `metadata.version`
    (`v<N>`) and `metadata.requires-tools`.
    `description` is the summary from `index.toml`, with at most 1024
    characters.
    `requires-tools` exists only if the kit names tools, separated by spaces.
    The values are JSON strings, which are also valid YAML.
  - The body has the `always_load` sections, exactly as `resolve_kits` returns
    them.
    After them, the list `## More in this skill` links each other section as
    `[<title>](<id>.md): <gloss>`.
- **Section files.**
  Each section that is not `always_load` is a file `<id>.md`.
  Its text is the text of `get_kit(name, sections=[id])`.
  An `always_load` section has no file.
- **Digests.**
  The digest of a file is `sha256:<hex>` of its bytes, and the size is their
  number.
  The same content always gives the same digest.
  The server keeps generated skills in memory until a source file changes, so
  the next request gets a changed kit.
- **Visibility.**
  A URI of a hidden kit does not exist for the caller: `skills/get` fails with
  `-32602`, and `resources/read` with "Resource not found".
- **Lists.**
  With `QM_SKILLS_LISTING=none`, `skills/list` and `resources/list` contain no
  kit.
  With `all`, they contain each visible major version.
  `skills/get` and `resources/read` work for each visible kit with both values.
  The results have `ttlMs: 0` and `cacheScope: "private"`.
- **The guide.**
  `skill://using-quartermaster/SKILL.md` is not a kit.
  It has the text of the canned prompt `using_quartermaster`, for every caller,
  and is always in the lists.
  The server instructions name both.
- **`resolve_kits`.**
  `skill` of a kit is the URI of the `SKILL.md` of the major version that the
  server selected ([Kit version resolution](#kit-version-resolution)).
  It is absent if this major version is not a skill.
- **Repeated reads.**
  The server always sends a skill file in full, and a read does not count as
  delivered ([Conversations](#conversations)).
  Clients can compare the digests of `skills/get`.

## REST API (`/api`)

`GET /api/openapi.json` is the OpenAPI document, and `/api/docs` shows it.
Both are public.

- **Media type.**
  Each request must send `Accept: application/vnd.instructions+json; v=1`.
  The server answers 406 to a request without it, also for `application/json`
  and `*/*`.
  Successful answers have this `Content-Type`.
  Errors have `application/json`.
- **Versions.**
  The media type contains the version of the API (`v=`).
  URLs never contain it.
  `{version}` in a URL below `/api/kits` is a major version of a kit.
- **URLs** are nouns.
  Collections and resources alternate, without verbs and file extensions.
- **`POST`** that creates a resource answers 201, with its address in
  `Location`.
  `POST /api/kit-suggestions` creates nothing and answers 200.
  It takes the context in the body, because the context must not get into
  addresses and logs.
- **`PUT`** replaces a resource and answers 200.
  The answer does not say if the resource is new.
- **`DELETE`** answers 204 without a body, also if the resource does not exist.
- **Lists of a team.**
  The mandatory kits, offers and subscriptions of `/api/teams/{id}`, and the
  mandatory kits of `/api/company-catalog`, are different.
  `PUT` answers 201 if it changed the list, else 200.
  `DELETE` answers 200.
  Both return the new state of the page.
- **`PATCH`** does not exist.
  If you add it, use JSON Merge Patch (RFC 7386) with the vendor media type, and
  write the decision here first.
- **Long jobs.**
  `POST /api/eval/resolution` answers 202 with a `job_id` in the body, without a
  `Location`.
  `GET /api/eval/resolution/{job_id}` returns the state, and the report when the
  job is complete.
  Jobs are in the memory of one process.
  They do not survive a restart.
- **Rights.**
  403 means that the caller sees the resource but may not change it.
  404 means that the resource does not exist or that the caller may not see it,
  also for a write.
  `editable` on a kit says if this caller may change it.
- **Client identification.**
  A client that is not a browser must register its `User-Agent` with
  `POST /api/clients`.
  Without it, `/api` answers 403 and names this route.
  This identifies clients.
  It is not access control.
- **Limits.**
  A caller can create 10 app tokens in one minute, and an address can register
  20 clients in one minute.
  More requests get 429 with `Retry-After`.
- **Errors** are `{"detail": "..."}`.
  If the request does not match the schema, the server answers 422 and `detail`
  is a list.

| Status | Meaning |
| --- | --- |
| 400 | An invalid name in the address |
| 401 | No valid credential |
| 403 | No right, a read-only layer or an unknown client |
| 404 | Does not exist, or is hidden from the caller |
| 406 | The media type is missing |
| 409 | Conflict, a broken kit or a malformed `catalog.toml` |
| 422 | Invalid content |
| 429 | Too many requests |

## Authentication

- **Provider.**
  The server accepts any OpenID Connect provider with a discovery document and
  JWT access tokens.
  There is no `/auth/exchange` endpoint and no code for one provider only.
- **Protected paths.**
  `/api`, `/kits` and `/dav` need a credential.
  `/metrics` needs an app token, unless `QM_METRICS_ALLOW_ANONYMOUS=true`.
  These paths are public: the web UI, `/config.js`, `/changelog.json`, `/docs`,
  `/api/docs`, `/api/openapi.json`, the health probes and `/.well-known/`.
- **Access tokens.**
  `JWTAuthMiddleware` checks RS256 and ES256 tokens with the signing keys of the
  provider.
  It finds the keys through the discovery document and loads new keys when the
  provider changes them.
  A token must have the correct `iss` and `aud`, a valid `exp` and the user id
  claim.
  If the provider does not answer and the server cannot check a token, it
  rejects the token.
- **Why middleware.**
  The MCP endpoint is a mounted ASGI application, not a FastAPI route.
  Therefore a route dependency cannot protect it.
- **Fixed headers.**
  With `QM_COPILOT_AUTH_ENABLED=true`, the server also accepts `X-Client-Id` and
  `X-Client-Secret`.
  It checks them at the provider with the `client_credentials` grant.
  If the provider does not answer, the server answers 503.
- **Sign-in in the web UI.**
  The browser uses the authorization code flow with PKCE (S256).
  The client is public and never has a client secret.
- **Tokens in the web UI.**
  `oidc-client-ts` keeps the tokens in `sessionStorage`.
  They end with the browser tab, and tabs do not share them.
  This is a decision: a short life of the tokens is more important than one
  sign-in for all tabs.
  The web UI renews its token without a new sign-in.
  After a 401, it sends the user to the provider once.
  If the next answer is also 401, it shows an error, so that it cannot redirect
  forever.
- **App tokens.**
  The server creates them, stores only their hash and binds them to the user.
  They are the password for HTTP Basic on `/dav` and `/metrics`, with any
  username.
  They are also bearer tokens for `/api` and `/kits`.
  The server rejects an app token when its owner did not sign in for
  `QM_APP_TOKEN_MAX_ABSENCE_DAYS`.
  An app token cannot create another app token.
  Admins list and revoke all app tokens with `GET /api/admin/app-tokens` and
  `DELETE /api/admin/app-tokens/{id}`.
- **WebDAV.**
  `/dav` refuses plain HTTP unless `QM_DAV_REQUIRE_TLS=false`.
- **Bypass for development.**
  Two settings control it, and both are off by default.
  `QM_DEV_SHARED_SECRET` makes the server accept HS256 tokens.
  `QM_DEV_AUTH_ENABLED` adds the routes `/auth/dev/*` that create them.
  Never set them in production.
- **No authentication.**
  `QM_AUTH_DISABLED=true` removes all checks, also for `/dav` and the client
  identification.
  Every caller is the user `local` with every role.

## Shared data types

The TypeScript interfaces in `webui/src/types/` describe the answers of the API.
People write and review them by hand.
The OpenAPI document describes the requests in full, but most answers only as an
object.
Therefore, change the interface and the server in the same pull request.
Do not generate types from the OpenAPI document before the server declares its
response models.

(runtime-config-spa)=
## Runtime config (SPA)

One build of the web UI runs with any configuration.
The server creates `/config.js` from `Settings`, and this file sets
`window.__APP_CONFIG__`.
In development the file is empty, and the web UI uses the `VITE_*` values of the
build.

`/config.js` contains only public values: the address of the provider, the
client id, the redirect addresses, the scopes, the base address of the API, and
`authDisabled`.
The bypass for development is not in it.
Only a build with the Vite development server can use this bypass, so the
runtime configuration cannot turn it on.
