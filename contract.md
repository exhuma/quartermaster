# Quartermaster contract

This page has the decisions that concern the server and the web UI together.
Read it before you change the API, the authentication or the shared data types.
If a change breaks a decision, update this page in the same pull request.

The code follows these instruction kits: `stack-fastapi-vuetify`,
`module-fastapi`, `module-api-design`, `module-auth-oidc`,
`module-auth-oidc-python`, `module-auth-oidc-vue` and `module-vue-vuetify`.
The sign-in comes from the library
[turnstile](https://github.com/exhuma/turnstile), and spaces from the library
[purveyor](https://github.com/exhuma/purveyor).

## Configuration

[Configuration](docs/operator/configuration.md)
is the reference of all server settings.
This section has only the rules that the code must follow.

- Every setting of the server is an environment variable with the prefix `QM_`.
  `app.config.Settings` loads and checks them.
  Invalid settings stop the startup.
- OpenTelemetry reads its standard `OTEL_*` variables itself.
- Some code runs before `Settings` exists, or without it.
  It reads the environment directly: `QM_WEBUI_DIST`, `QM_DOCS_DIST`,
  `QM_LOG_LEVEL`, `QM_LOG_CONFIG`, `QM_APP_VERSION` and `QM_APP_CHANNEL`.
  `Settings` also reads `server/.env`, but this code does not.
  Start the server with `--env-file .env`, as in
  [Development](docs/developer/development.md#backend).
- The build of the web UI reads variables with the prefix `VITE_`, only for its
  version and the link to the source code.
  One build runs with any configuration of the server.

The web UI learns two things about the configuration at runtime:

- `GET /auth/session` says whether somebody is signed in, and whether the server
  runs without a sign-in (`fixed_user`).
- `GET /api/integration` has the values for the setup of agents:
  `QM_RESOURCE_BASE_URL`, `QM_OIDC_ISSUER`, `QM_MCP_CLIENT_ID` and
  `QM_OAUTH_SCOPES`.

## Database

One SQLite file has the state of the sign-in, the spaces, their subscriptions
and the files of all kits (`QM_DATABASE_PATH`).
The libraries turnstile and purveyor own their tables, which start with
`turnstile_` and `purveyor_`, and bring their migrations.
All other tables belong to this application.
Their migrations are in `app/migrations`, run after those of the libraries and
can refer to their tables.
A migration never imports from the application: it must do the same when the
code has changed.
The server runs all migrations at startup, before it answers the first request
(`app.database`).
A failed migration stops the startup.

`QM_ENCRYPTION_KEY` protects the secrets in the database, such as sessions and
the access tokens of sources.
Each library gets its own key, derived from it (`app.keys`).

## Kit version resolution

`resolve_kits` and `get_kit` serve one major version of each kit.
If the space of the caller holds a kit of another space at a major version
([Offers and subscriptions](#offers-and-subscriptions)), the kit consists of
this version only, for everything in this section.
So the hold has priority over every pin, `version` and policy: the managers of
the space decide what reaches its people.

The first rule that applies selects the version
(`app.kits.resolve_effective_version`):

1. The `version` argument of `get_kit`.
2. The pin of the caller: an entry in `pins` (`resolve_kits`), or `pin`
   (`get_kit`).
3. The pin of the first pin profile that matches a claim of the caller's token
   (`QM_PIN_PROFILES_FILE`).
4. The policy for kits without a pin: `unpinned` of the matching profile, else
   `QM_UNPINNED_POLICY` (`latest` or `earliest`).

- A pin of the caller has priority over the pin of a profile, also if its major
  version does not exist.
- A pin to a major version that the caller does not have has no effect: rule 4
  applies.
  The `version_note` of the kit names the pin.
- A pin names a kit as `space/name` or by its bare name.
  If both fit, `space/name` has priority.
  A bare name that several visible kits have pins none of them, and `warnings`
  names the candidates.
- The files of the operator (`QM_VERSION_POLICY_FILE`, `QM_PIN_PROFILES_FILE`)
  accept both forms too.
  There, a bare name means every kit of this name.
- `min_version` in `QM_VERSION_POLICY_FILE` raises a selection of rule 4 only.
- In `resolve_kits`, a kit that is not served at its latest major version has a
  `version_note`, with or without a pin.
  A held kit has none for newer versions: the agent cannot get them.
- The server does not store the pins of callers.
  Callers send them with each call, from their prompt or from
  `.quartermaster.toml`.

Pin profiles match the claims that `app.identity.current_claims()` returns:

- for an access token of the identity provider: all claims
- for an app token, for the web UI and without a sign-in: none

## Roles

Roles come from the claims of the identity provider.
`QM_ROLE_CLAIMS` lists the claim paths.
The database keeps the roles of the latest sign-in, for app tokens: these have
the roles that their owner had then.

- `QM_ADMIN_ROLE`: list and revoke all app tokens, manage the shared runners,
  and appoint a manager for a space without one.
  It shows no kits (`app.authz`).
- `QM_SIGN_IN_ROLES`: get in at all, in person or as an agent.
  Everybody else gets 403.
  Admins always get in.
  Without the setting, every valid token is enough.
- `QM_SPACE_CREATOR_ROLES`: create spaces.
- A role that is linked to a space has the permissions of the link.
- With `QM_AUTH_DISABLED=true`, the local user is an admin.

**Agents manage nothing.**
Whoever sends a bearer token is an agent, whatever roles its user has.
What changes something needs a person who is signed in to the web UI.
What a kit or a prompt shows depends on the user and not on this difference.

## Kits and prompts of a caller

A caller gets the kits and prompts of the spaces in which they have the
permission `read` ([Spaces](#spaces)), and the kits that these spaces
[subscribe to](#offers-and-subscriptions).
There are no others.
`app.visibility` is the only place that decides this.
MCP tools, skills, the REST API, the search, the metrics and the evaluation all
use it.
The server answers for a hidden kit exactly as for a kit that does not exist.
Who has no kits at all gets `no_kits` from `resolve_kits`: a text for the user
that says why, and what to do.

**Names.**
`space/name` always means the kit of that space.
The bare name works while exactly one visible kit has it.
If several have it, the answer is an error that names the candidates as
`space/name`: 409 in the REST API, an error in MCP.
It names only what the caller sees.
Lists contain the shortest name that works for the caller.
Tools, pins and skill URIs accept both forms, and prompts have the same rules.
In the REST API, `/api/kits/{name}?space={space}` is the full name.

**One space, several sources.**
Two sources of a space can have a kit of the same name.
Then the first source in the order of the space counts, and the other kit is a
problem of its source.

**`catalog.toml`** has the rules for the kits of a space (`app.catalog_rules`).
A repository can have it in any folder.
All of these files in a space count together.

- `mandatory`: names of kits of this space.
  They are mandatory for everybody who has `read`.
- `[offer]`: a kit of this space, with the day of the offer.
  `offer = "all"` offers every kit of the space, now and later.
  An offer alone gives nobody the kit
  ([Offers and subscriptions](#offers-and-subscriptions)).
- `[domains.<id>]`: a domain with a `description`.
  It belongs to this space: only the kits of this space can use it.
  Lists contain the bare id, or `space/id` if several visible spaces have it.

A malformed part counts as empty.
The server ignores a file of more than 256 KB.

**Kits of other spaces.**
A kit that comes through a subscription keeps the name `space/name` of its own
space, and the rules for names apply to it.
It is mandatory if its own space says so.
Only the domains of its own space count for it.
The subscriber gets nothing else of that space: no other kits, prompts, domains,
members, problems or sources.

**Broken kits.**
The server never selects a kit that it cannot load.
Examples are a malformed `index.toml` or `applicability.json`, one of more than
256 KB, a missing section file, and a section file that is not UTF-8.
A source can have 2 MB of `catalog.toml`, `index.toml`, `applicability.json` and
`eval-cases.yaml` files, in the order of their paths.
A kit with a file beyond them is broken too, because it would lose its rules.
Lists contain the kit with the reason in `error`, and its content answers 409.

**Problems for authors** are shown at the source, to the managers of the space:
broken kits and prompts, malformed parts of `catalog.toml`, unreadable
`eval-cases.yaml` files, names that a space has twice, and names of kits and domains that it does not have.
A kit at the top of a repository has no name, so it is a problem and no kit.
Agents get warnings only about what changes their answer.

**From a sync to the agents.**
A sync takes effect as a whole, for every worker process in the same moment, or
not at all (`app.spaces.content`).
A request uses one state of all spaces for its whole answer.
The files of a source are in the database and nowhere else.
Each worker process keeps the text of the kits in memory.
A script or another file of a kit is read when an agent asks for it.
If a sync has changed or removed it since the agent loaded the kit, the answer
is an error that says to load the kit again, never the file of another version.

## Spaces

A space is a group of people and what they share.
The library purveyor has the rules (`app.spaces`).
Its kits and prompts come from its sources.
[Kits and prompts of a caller](#kits-and-prompts-of-a-caller) has what an agent
gets of them.

**Permissions.**
A person has them as a member, through a linked role of the identity provider,
or both.

- `read`: the kits and prompts of the space reach the agents of this person.
- `manage`: change the space and its people.
  It does not include `read`.

An admin has no permission in a space because of being an admin.
A space that the caller has no permission in answers exactly like one that does
not exist.

**Who may do what.**

- Everybody who is signed in creates spaces, unless `QM_SPACE_CREATOR_ROLES`
  limits it to some roles.
  The creator gets both permissions.
  Somebody who is no admin creates at most `QM_SPACES_PER_PERSON` of them.
  They cannot use the short name `default`, nor one that is in the configuration
  of a shared runner.
- Managers invite people.
  An invitation works once, for seven days, and gives its permissions only when
  the person accepts it.
- **Nobody gets `read` without agreeing.**
  A manager can change what members may do, but only an invitation gives `read`
  to somebody else.
- **Only an admin who also manages the space links a role**, or changes or
  removes a link.
  A linked role puts the kits of the space into the agents of people who never
  agreed to that.
  Everybody who manages the space sees the links.
- The role `*` in a link stands for everybody who is signed in.
  The server links it itself in the space `default`, which it creates for
  `QM_KITS_ROOT`, and links `manage` to the admin role there.
- Managers add sources, and runners for the space.
  Admins manage the shared runners, which work for every space that accepts
  them.
- A space always keeps a manager.
  If none of them signed in for `QM_APP_TOKEN_MAX_ABSENCE_DAYS`, an admin can
  appoint another user, who gets `manage` only.
- Agents see the spaces of their user and the members.
  They change nothing.

The token of an invitation is a secret.
It is in the body of requests, and in the part of the link after `#`, which
browsers do not send.
So it is never in an address that a server logs.

**Sources and runners.**
A source is a git repository, a GitLab server or a folder.
Runners are programs that read sources and deliver their files, which the
database keeps.
They ask the server for work below `/api/runner`; the server never connects to
them.
[Sources and runners](docs/operator/sources.md) has the configuration.

- Only the files that kits and prompts consist of arrive
  (`app.spaces.runners.KIT_FILES`).
- The API never returns the access token of a source.
  It returns the token of a runner once, when a person creates it.
- A space sees of a shared runner only what the space may use.
- The server starts a runner of its own as a separate process, unless
  `QM_BUILT_IN_RUNNER=false`.
  With several worker processes, each starts one.
  They are the same runner and share the work.

## Offers and subscriptions

A space offers kits to all others with `offer` in its `catalog.toml`.
A manager of another space subscribes this space to them, and then its readers
get these kits.
The server stores subscriptions (`app.spaces.subscriptions`), but offers only
in the files.

- **What a space takes.**
  Everything that the other space offers, now and later, or single kits.
  Each kit can be held at a major version.
  Without a hold, it follows new major versions.
- **Several ways.**
  A caller in several subscribing spaces has the major versions of all of them.
  Whoever has `read` in the offering space has all of that space, whatever a
  subscription holds.
- **No chains.**
  A space can offer only its own kits, and its `mandatory` can name only these.
  Prompts cannot be offered.
- **Who sees offers.**
  Everybody who is signed in to the web UI sees which spaces offer kits, and
  can read these kits before subscribing.
  For agents, an offer that none of the caller's spaces took does not exist: it
  is in no answer, error, warning or number.
- **Who sees subscriptions.**
  Everybody in the subscribing space sees them, and its managers change them.
  The managers of the offering space see the names of the subscribing spaces,
  and nothing else of them.
- **When a kit is no longer there.**
  The space ends the offer, loses the kit or the held major version, or is
  deleted: from the next request on, agents do not get the kit.
  The server never replaces a held version by another one.
  The subscription stays and says what is missing, until a manager changes it.
  It works again when the kit is back.
  The server does not say if the other space was deleted or only offers nothing.
- **Deleting a space** ends its own subscriptions.

## Caller context

`resolve_kits` takes an optional `context`: one or two sentences on what the
work is about, who it is for and its field.
A major version of a kit can name domains with `domains = [...]` in
`instructions/index.toml`.
The `catalog.toml` files of the kit's space declare these domains.
Another space can have a domain of the same id: this is a different domain.

With a context, the server leaves out the kits that are made only for other
domains, also mandatory kits.
Kits without a declared domain always stay.
These rules decide if a context fits a domain (`app.domain_matching`):

1. The context fits a domain if it is about as close to the best phrase of the
   domain's description as to the closest everyday field.
   The list of everyday fields is fixed.
   `QM_DOMAIN_MIN_SCORE` is the limit.
2. The fit is clear only from `QM_DOMAIN_SURE_SCORE` on.
3. The fit is also not clear if another domain of the space is closer by more than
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
  `skill://v<N>/<kit>/<file>`, or `skill://v<N>/<space>/<kit>/<file>` with
  the full name.
  `resolve_kits` and the lists contain the shortest one that works.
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
  The server generates it from the kit, as for `get_kit`.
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
  The server keeps generated skills in memory.
  After a sync, the next request gets the changed kit.
- **Visibility.**
  A URI of a hidden kit does not exist for the caller: `skills/get` fails with
  `-32602`, and `resources/read` with "Resource not found".
  A URI with an ambiguous bare name fails with `-32602`, and the message names
  the candidates.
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

- **Runners.**
  `/api/runner` is the interface of purveyor for runners, with its own media
  type, errors and version.
  Nothing else in this section applies to it.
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
- **Kits and prompts** have only `GET` routes.
  They are maintained at their source.
- **URLs** are nouns.
  Collections and resources alternate, without verbs and file extensions.
- **`POST`** that creates a resource answers 201, with its address in
  `Location`.
  `POST /api/kit-suggestions` and `POST /api/invitation-previews` create nothing
  and answer 200.
  They take the context and the token of the invitation in the body, because
  these must not get into addresses and logs.
- **`DELETE`** answers 204 without a body, also if the resource does not exist.
- **Linked roles** of a space have the address
  `/api/spaces/{space}/roles?role=<name>`, because the name of a role can contain
  slashes.
- **Subscriptions** have the address
  `/api/spaces/{space}/subscriptions/{provider}`, with the short name of the
  other space.
  `PUT` creates one (201) or replaces it as a whole (200).
  `GET /api/spaces/{space}/subscribers` has the names of the spaces that
  subscribe to `{space}`.
- **Offered kits.**
  `GET /api/offers` lists them by space.
  `offered=true` makes the routes below `/api/kits/{name}` read a kit as its
  space offers it.
  Both answer 403 to agents.
- **Order of sources.**
  `PUT /api/spaces/{space}/source-order` replaces it as a whole.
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
  `POST /api/spaces/{space}/sources/{id}/syncs` answers 202 with the source.
  Its `activity` and `last_status` show the progress.
- **Rights.**
  403 means that the caller sees the resource but may not change it.
  404 means that the resource does not exist or that the caller may not see it,
  also for a write.
  `DELETE` in a space answers 204 in this case.
- **Client identification.**
  The `User-Agent` of a client that is not a browser must be registered.
  A person does that on the *Connect* page.
  Without it, `/api` answers 403 and names this page.
  This identifies clients.
  It is not access control.
- **Limits.**
  An address can register 20 clients in one minute.
  More requests get 429 with `Retry-After`.
- **Errors** are `{"detail": "..."}`, and `{"code": "...", "message": "..."}`
  below `/auth`.
  If the request does not match the schema, the server answers 422 and `detail`
  is a list.

| Status | Meaning |
| --- | --- |
| 400 | An invalid name in the address |
| 401 | No valid credential |
| 403 | No right, an agent, a request of another website or an unknown client |
| 404 | Does not exist, or is hidden from the caller |
| 406 | The media type is missing |
| 409 | Conflict, a name that several kits have, or a broken kit |
| 422 | Invalid content |
| 429 | Too many requests |
| 503 | The identity provider does not answer |

## Authentication

- **Provider.**
  The server accepts any OpenID Connect provider with a discovery document and
  JWT access tokens.
  There is no code for one provider only.
- **Protected paths.**
  `/api` and `/kits` need a credential.
  Below `/api/runner`, this is the token of a runner, which purveyor checks.
  This token opens nothing else, and no other credential opens `/api/runner`.
  `/metrics` needs an app token, unless `QM_METRICS_ALLOW_ANONYMOUS=true`.
  These paths are public: the web UI, `/auth`, `/changelog.json`, `/docs`,
  `/api/docs`, `/api/openapi.json`, the health probes and `/.well-known/`.
- **One place for all callers.**
  `CallerMiddleware` asks the library who sends a request, and puts the answer
  into the context (`app.identity`).
  REST routes and MCP tools read it from there.
  The MCP endpoint is a mounted ASGI application, so a dependency of a FastAPI
  route cannot protect it.
- **Web UI.**
  The server signs the user in with the authorization code flow and PKCE, as a
  confidential client.
  The browser gets the cookie of a session and never sees a token.
  The routes are below `/auth`.
- **Requests that change something** need the header `X-CSRF-Protection: 1` and
  must come from the server's own web UI.
  Otherwise the server answers 403.
- **End of a session.**
  A 401 means that the session is over: the web UI asks the user to sign in
  again.
  A 503 means that the provider does not answer: the web UI offers to try again
  and signs nobody out.
- **Agents** send `Authorization: Bearer` with an access token of the provider or
  with an app token.
  An access token must have the correct `iss` and `aud`, a valid `exp` and the
  user id claim.
  The 401 of `/kits` and `/api` names the discovery document for MCP clients
  (`resource_metadata`).
- **Provider outage.**
  If the server cannot check an access token because the provider does not
  answer, it answers 503.
  A 401 would tell the client to sign in again, which does not help.
- **App tokens.**
  A person creates them in the web UI.
  The server stores only their hash.
  They are also the password for HTTP Basic on `/metrics`, with any username.
  The server rejects an app token when its owner did not sign in for
  `QM_APP_TOKEN_MAX_ABSENCE_DAYS`.
  Admins list and revoke all app tokens.
- **Users** have an id of the server.
  It belongs to the pair of `QM_OIDC_ISSUER` and the user id claim.
  Memberships in spaces belong to this id.
- **No sign-in.**
  With `QM_AUTH_DISABLED=true`, everybody is the user `turnstile:fixed-user`,
  an admin, and clients need no registration.
  Agents still manage nothing.
  The server answers only under `localhost` and the host name in
  `QM_RESOURCE_BASE_URL`, so that another website cannot reach it through the
  browser of a user.

## Shared data types

The TypeScript interfaces in `webui/src/types/` describe the answers of the API.
People write and review them by hand.
The OpenAPI document describes the requests in full, but most answers only as an
object.
Therefore, change the interface and the server in the same pull request.
Do not generate types from the OpenAPI document before the server declares its
response models.
