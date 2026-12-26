# Configuration

This page is the reference of all settings of the Quartermaster server.
The defaults are those of the published container image.
[Operations](operations.md) shows how to put them together.

## How to set a value

Every setting is an environment variable of the container.
Set it with `docker run -e NAME=value`, with `docker run --env-file`, or with
`environment` or `env_file` in a Compose file.
[`server/.env.example`](https://github.com/exhuma/quartermaster/blob/main/server/.env.example)
is a template for such a file.

- The server reads its settings at startup.
  After a change, create the container again: `docker restart` keeps the old
  values.
- Boolean settings are `true` or `false`.
- Leave out a setting that you do not use.
  An empty value for a number or a boolean stops the startup.
- `docker run --env-file` keeps quotes as part of the value.
  Do not put quotes in that file.
- A misspelled name has no effect, and the server does not report it.

:::{important}
Keep files with secrets out of version control.
The settings with secrets are `QM_LLM_API_KEY`, `QM_GITHUB_TOKEN`,
`QM_GITLAB_TOKEN` and `QM_DEV_SHARED_SECRET`.
:::

## Required settings

The server does not start without these settings.

`QM_RESOURCE_BASE_URL`
: Required.
  The public address of the server, as a browser reaches it: scheme, host and
  port if it is not the standard one, for example `https://qm.example.com`.
  Do not add a path.
  The sign-in addresses of the web UI and the discovery documents for MCP
  clients come from this value.

`QM_OIDC_ISSUER`
: Required, unless `QM_AUTH_DISABLED=true`.
  The issuer URL of your identity provider.
  Copy it exactly from `issuer` in the discovery document of the provider.
  See [Authentication](authentication.md).

`QM_OIDC_AUDIENCE`
: Required, unless `QM_AUTH_DISABLED=true`.
  The value that the `aud` claim of every access token must contain.
  It keeps out tokens for other applications.

## Sign-in

`QM_OIDC_USER_ID_CLAIM`
: Optional, default `sub`.
  The claim that identifies a user permanently.
  Use `oid` for Microsoft Entra ID.
  Choose it before the first users sign in.
  Private kits, private prompts and app tokens belong to its value.

`QM_WEBUI_OIDC_CLIENT_ID`
: Optional, default `quartermaster-webui`.
  The public client id of the web UI.

`QM_MCP_CLIENT_ID`
: Optional, default unset.
  The public client id for MCP clients.
  The *Connect* page of the web UI puts it into its setup snippets.

`QM_OAUTH_SCOPES`
: Optional, default `openid profile email`.
  The scopes that the web UI and MCP clients request, separated by spaces.

`QM_APP_TOKEN_MAX_ABSENCE_DAYS`
: Optional, default `30`, at least `1`.
  The number of days without a sign-in after which the
  [app tokens](authentication.md#app-tokens) of a user stop.

`QM_TLS_CA_BUNDLE`
: Optional, default unset.
  The path of a PEM file with the certificate authorities for the connection to
  the identity provider.
  Set it if the provider uses an internal certificate authority.
  Without it, the server uses the certificate authorities of the image.

`QM_TLS_INSECURE_SKIP_VERIFY`
: Optional, default `false`.
  `true` turns off all certificate checks for the identity provider, also when
  `QM_TLS_CA_BUNDLE` is set.
  Use it for a short test only.
  It lets an attacker on the network act as the identity provider.

`QM_COPILOT_AUTH_ENABLED`
: Optional, default `false`.
  `true` accepts the fixed headers `X-Client-Id` and `X-Client-Secret` from
  clients that cannot send a token.
  See
  [Clients without a browser](authentication.md#clients-without-a-browser).

`QM_COPILOT_AUTH_TIMEOUT_SECONDS`
: Optional, default `3.0`.
  The time limit for the token request that checks these headers.

`QM_COPILOT_AUTH_SCOPE`
: Optional, default unset.
  The scope of that token request.
  Microsoft Entra ID needs `api://<api-client-id>/.default`.

`QM_AUTH_DISABLED`
: Optional, default `false`.
  `true` turns off all sign-in and access control.
  See
  [Running without authentication](operations.md#running-without-authentication-trusted-environments-only).
  Use exactly the value `true`.

## Roles

[Roles and teams](teams.md) describes the roles.

`QM_ADMIN_ROLE`
: Optional, default `ai-skill-admin`.
  The role that may choose the kits that are mandatory for everybody, and that
  may revoke all app tokens.

`QM_EDITOR_ROLE`
: Optional, default `ai-skill-editor`.
  The role that may change the mandatory kits, offers and subscriptions of the
  teams of the user.

`QM_ROLE_CLAIMS`
: Optional, default
  `realm_access.roles,resource_access.{audience}.roles,roles`.
  The places in the token that list the roles.
  See [the format](teams.md#settings).

## Kit catalog

`QM_KITS_ROOT`
: Optional, default `/data/kits`.
  The folder of the kit catalog.
  The image contains no kits: mount your catalog at this path.
  If the folder does not exist, the server does not start.

`QM_KIT_LAYERS_FILE`
: Optional, default unset.
  The path of a TOML file that declares several [kit layers](kit-layers.md) and
  the [teams](teams.md#declare-a-team).
  With this setting, `QM_KITS_ROOT` has no effect.

`QM_PRIVATE_KITS_ROOT`
: Optional, default `/app/server/var/private-kits`.
  The folder of the private kits of all users.
  Set it to `/data/private-kits`.
  The default is inside the container, and its content is lost when you replace
  the container.
  The folder must not overlap a folder with other kits.

`QM_KNOWN_TOOLS_FILE`
: Optional, default unset.
  The path of a text file with the tool IDs that your agents have, one per
  line.
  Lines that start with `#` are comments.
  If a kit needs a tool that is not in the file, the catalog shows a warning.
  The kit stays usable.
  If the file is missing, the server does not start.

`QM_SKILLS_LISTING`
: Optional, default `none`.
  What the MCP methods `skills/list` and `resources/list` show.
  `none` lists no kit.
  `all` lists every major version of every kit that the user may see.
  Agents can read each [kit as a skill](../user/skills.md) with both values.

## Prompts catalog

The shared [prompts catalog](../user/prompts-catalog.md) is optional.
Private prompts work without it.

`QM_PROMPTS_ROOT`
: Optional, default unset.
  The folder of the shared prompts catalog, for example `/data/prompts`.

`QM_PROMPT_LAYERS_FILE`
: Optional, default unset.
  The path of a TOML file that declares several prompt layers.
  It has the format of the [kit layers file](kit-layers.md#the-layers-file).
  With this setting, `QM_PROMPTS_ROOT` has no effect.

`QM_PRIVATE_PROMPTS_ROOT`
: Optional, default `/app/server/var/private-prompts`.
  The folder of the private prompts of all users.
  Set it to `/data/private-prompts`.
  The default is inside the container, and its content is lost when you replace
  the container.

## Files with state

`QM_CLIENT_REGISTRY_PATH`
: Optional, default `/data/client_registry.json`.
  The file with the registered clients of the API.

`QM_APP_TOKENS_PATH`
: Optional, default `/data/app_tokens.json`.
  The file with the app tokens.
  It contains hashes, not the tokens.

The Metrics page has a [database of its own](#metrics-and-traces).

## Kit versions

[Version pins](../user/version-pins.md) describes how the server selects the
major version of a kit.

`QM_UNPINNED_POLICY`
: Optional, default `latest`.
  The major version of a kit that no pin names.
  `latest` serves the highest one, `earliest` the lowest one.

`QM_PIN_PROFILES_FILE`
: Optional, default unset.
  The path of a TOML file with pins for callers whose token has a given claim.
  If the file is missing or not valid, the server does not start.

`QM_VERSION_POLICY_FILE`
: Optional, default unset.
  The path of a TOML file with the minimum version and the deprecated versions
  of each kit.
  If the file is missing or not valid, it has no effect and the server gives no
  message.

`QM_VERSION_TELEMETRY_ENABLED`
: Optional, default `true`.
  Records which major version of a kit each user got, for the adoption chart on
  the page of the kit.
  The record contains the user id and the `project_id` of the call.
  It needs `QM_METRICS_LOCAL_ENABLED=true`.

## Kit selection

These settings control which kits `resolve_kits` returns.
The defaults fit the embedding model of the image.
[Kit selection](operations.md#kit-selection) explains when to change them.

`QM_EMBEDDINGS_ENABLED`
: Optional, default `true`.
  Compares tasks and kits by meaning, with a model that runs inside the
  container.
  `false` compares words only, and no kit is left out by its domain.

`QM_EMBEDDINGS_MODEL`
: Optional, default `BAAI/bge-small-en-v1.5`.
  The embedding model.
  The image contains the default model only.
  The server downloads another model at its first use.

`QM_EMBEDDINGS_CACHE_DIR`
: Optional, default `/app/embeddings`.
  The folder with the embedding model.
  Keep the default, because the image has its model there.
  With another folder, the server downloads the model.

`QM_EMBEDDINGS_MIN_SCORE`
: Optional, default `0.30`.
  How similar a section must be to the task before the server lists it for the
  agent.

`QM_EMBEDDINGS_THREADS`
: Optional, default `2`.
  The number of processor threads for the embedding model.

`QM_EMBEDDINGS_WARMUP_NICENESS`
: Optional, default `10`.
  The priority of the model preparation after a start, as a Linux niceness.
  A higher value leaves more processor time to other programs.
  `0` keeps the normal priority.

`QM_SELECTION_MIN_SCORE`
: Optional, default `0.55`.
  How similar the best kit must be to the task.
  Below this value, the response has `confidence` `low` and contains no kit
  text.
  `0` turns the check off.
  See [Weak matches](operations.md#weak-matches).

`QM_DOMAIN_MIN_SCORE`
: Optional, default `-0.08`.
  From which score the context of a task fits a domain.
  A lower value leaves out fewer kits.
  See
  [The context of a task and domains](operations.md#the-context-of-a-task-and-domains).

`QM_DOMAIN_MAX_GAP`
: Optional, default `0.08`, at least `0`.
  How far a domain may be behind the closest domain and still fit clearly.

`QM_DOMAIN_SURE_SCORE`
: Optional, default `0`.
  From which score a domain fits clearly.
  A value that is not above `QM_DOMAIN_MIN_SCORE` turns this check off.

`QM_ELICITATION_ENABLED`
: Optional, default `true`.
  Lets `resolve_kits` ask the user a question if the task is empty or matches no
  kit.
  Set it to `false` if your agents run without a person.
  The response names the open question in both cases.

`QM_RESOLVE_DEDUP_ENABLED`
: Optional, default `true`.
  Gives each conversation a `session_id`, and does not send the same kit text
  twice in one conversation.
  With `false`, the *Metrics* page cannot show how many suggested kits agents
  opened.

`QM_RESOLVE_DEDUP_TTL_SECONDS`
: Optional, default `28800` (8 hours).
  How long the server remembers a conversation without calls.

`QM_RESOLVE_DEDUP_MAX_SESSIONS`
: Optional, default `2048`.
  The number of conversations that the server remembers.
  Above it, the server forgets the oldest ones.

## External LLM

An external LLM is optional.
It reorders the selected kits.
See [Add an external LLM](operations.md#add-an-external-llm).

`QM_LLM_PROVIDER`
: Optional, default unset (no LLM).
  `openai` for an endpoint with the OpenAI API, or `anthropic`.
  If the value is unknown or a setting of the provider is missing, the server
  uses no LLM and gives no message.

`QM_LLM_BASE_URL`
: Required with `openai`.
  The address of the endpoint, for example `http://ollama:11434/v1`.

`QM_LLM_MODEL`
: Required with each provider.
  The name of the model.

`QM_LLM_API_KEY`
: Required with `anthropic`, optional with `openai`.
  The API key.

`QM_LLM_TIMEOUT_SECONDS`
: Optional, default `8.0`.
  The time limit for one LLM request.
  After it, the server keeps its own order.

`QM_SELECTION_CANDIDATES`
: Optional, default `25`, from `1` to `100`.
  The number of kits that the LLM receives.

## Kit requests

With these settings, agents can report a missing kit as an issue on GitHub or
GitLab.
See [Let agents request kits](operations.md#let-agents-request-kits).

`QM_ISSUE_BACKEND`
: Optional, default unset.
  `github`, `gitlab` or `none`.
  Without a value, the server uses GitHub if the three required GitHub settings
  have a value.
  An unknown value turns the function off without a message.

`QM_GITHUB_OWNER`, `QM_GITHUB_REPO`
: Required with GitHub.
  The owner and the name of the repository on `github.com` that receives the
  issues.

`QM_GITHUB_TOKEN`
: Required with GitHub.
  A token that may read and create issues in this repository.

`QM_GITHUB_DEFAULT_ASSIGNEE`
: Optional, default unset.
  The GitHub user who is assigned to each issue.

`QM_GITLAB_BASE_URL`
: Optional, default `https://gitlab.com`.
  The address of your GitLab server.

`QM_GITLAB_PROJECT_ID`
: Required with GitLab.
  The number of the project, or its path, for example `group/project`.

`QM_GITLAB_TOKEN`
: Required with GitLab.
  A token that may read and create issues in this project.

`QM_GITLAB_DEFAULT_ASSIGNEE_ID`
: Optional, default unset.
  The number of the GitLab user who is assigned to each issue.

## Text for MCP clients

`QM_MCP_INSTRUCTIONS_FILE`
: Optional, default unset (the text of the image).
  The path of a Markdown file that replaces the instructions which each MCP
  client receives.
  Keep the text below 4096 characters: Claude Code cuts a longer text.
  If agents can request kits, tell them about it in your text.
  If the file is missing or empty, the server does not start.

## WebDAV

`QM_DAV_REQUIRE_TLS`
: Optional, default `true`.
  Refuses `/dav` requests that did not arrive over HTTPS at the proxy.
  Set it to `false` for a local test only.
  WebDAV sends the app token with every request.

## Metrics and traces

See [Observability](observability.md).

`QM_METRICS_LOCAL_ENABLED`
: Optional, default `true`.
  Records the figures of the *Metrics* page of the web UI.

`QM_METRICS_LOCAL_DB_PATH`
: Optional, default `/data/metrics.db`.
  The database file with these figures.

`QM_METRICS_LOCAL_RETENTION_DAYS`
: Optional, default `30`.
  The number of days that the figures stay in the database.

`QM_METRICS_PROMETHEUS_ENABLED`
: Optional, default `false`.
  Serves the metrics for Prometheus at `/metrics`.

`QM_METRICS_ALLOW_ANONYMOUS`
: Optional, default `false`.
  Serves `/metrics` without an app token.
  Before you set it, make sure that only your monitoring can reach `/metrics`.

`QM_METRICS_SECTION_LEVEL`
: Optional, default `false`.
  Also counts the requests for each section of a kit.
  This adds many time series.

`OTEL_EXPORTER_OTLP_ENDPOINT`
: Optional, default unset.
  The base address of an OTLP collector, for example `http://collector:4318`.
  The server then sends metrics, traces and logs over HTTP.

`OTEL_EXPORTER_OTLP_METRICS_ENDPOINT`, `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT`
: Optional, default unset.
  The full address for one kind of data, for example
  `http://collector:4318/v1/traces`.
  Set only the ones that you need to send only these kinds.

`OTEL_SERVICE_NAME`
: Optional, default `quartermaster`.
  The service name in the exported data.

`OTEL_RESOURCE_ATTRIBUTES`
: Optional, default unset.
  More attributes for the exported data, for example
  `deployment.environment=prod`.

## Logging

See [Logs](operations.md#logs).

`QM_LOG_LEVEL`
: Optional, default `INFO`.
  The lowest level that the server writes: `DEBUG`, `INFO`, `WARNING`, `ERROR`
  or `CRITICAL`.
  It has no effect with `QM_LOG_CONFIG`.

`QM_LOG_CONFIG`
: Optional, default unset.
  The path of a TOML file that sets up the complete log output.
  If the file is missing or not valid, the server writes an error and uses the
  default output.

## Paths inside the image

The image sets these values.
Do not change them.

`QM_WEBUI_DIST`
: Optional, default `/app/server/webui_dist`.
  The folder with the files of the web UI.

`QM_DOCS_DIST`
: Optional, default `/app/server/docs_dist`.
  The folder with this documentation, which the server shows at `/docs/`.

`TIKTOKEN_CACHE_DIR`
: Optional, default a folder inside the image.
  The vocabulary that the server uses to count tokens without a network.

## Development only

:::{danger}
Do not set these variables on a server that other people can reach.
With them, a caller can create a valid token without the identity provider.
:::

`QM_DEV_AUTH_ENABLED`
: Optional, default `false`.
  `true` adds addresses that give a token to every caller.

`QM_DEV_SHARED_SECRET`
: Optional, default unset.
  The secret that signs these tokens.
  Without it, the server refuses them.

`QM_DEV_ROLES`
: Optional, default unset (all roles from the settings).
  The roles in these tokens, separated by commas.
  An empty value gives no role.
