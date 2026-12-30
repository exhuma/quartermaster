# Changelog


## Release 2026.12.30 (2026-12-30)

Kits and prompts now come from *spaces*. A space is a group of people 
who share kits, and it reads them from git repositories, GitLab 
projects or folders. Everybody can create one and invite others, so a 
team no longer needs an administrator to get kits of its own. Spaces 
can offer their kits, and other spaces subscribe to them. This 
replaces the mounted catalog, layers, teams and private kits.


Operators must act before the upgrade: the server needs a new client 
at the identity provider and an encryption key, and it does not start 
while a removed setting is set. If all kits are in one folder and for 
everybody, `QM_KITS_ROOT` still works and creates a space for it. 
Otherwise nobody gets a kit until the first space exists.

Private 
kits, subscriptions of teams and app tokens are not taken over. WebDAV
 and the editors in the web UI are gone: kits are changed where they 
are kept. The *Upgrading* page ("Upgrading from 2026.12.26-beta.1") 
lists every step with a check, and how to go back.



### Added
- ☆ **[Ops] A runner reads git repositories, GitLab projects and
  folders for spaces** *@ 2026.12.30b1*

  The server starts it by itself. `QM_RUNNER_CONFIG` offers folders and access tokens and limits the servers, and `QM_BUILT_IN_RUNNER=false` turns it off. Runners on other machines work too. The database holds the files, so it grows with the sources. One source can have 50 MB. *Sources and runners* in the documentation has the details.

- ☆ **[UI] The page *Offers* lists the kits that spaces offer** *@
  2026.12.30b1*

  Everybody can read an offered kit before a space subscribes to it, and sees which ones are mandatory. The page of a space shows its subscriptions, what it offers and who subscribes. The page of a kit says which space gets it from where.

- ☆ **[MCP] A space can hold a kit at a major version** *@
  2026.12.30b1*

  Everybody in the space then gets this version only, whatever they pin. If the version disappears, agents do not get another one instead, and the page of the space says so.

- ☆ **[MCP] A space gets kits of other spaces by subscribing** *@
  2026.12.30b1*

  A manager subscribes the space to everything that another space offers, or to single kits. The agents of everybody who gets the kits of the space then get these kits too, under their full name `space/kit`. Agents never hear of an offer that none of their spaces took.

- ☆ **[UI] A source shows the problems of its kits and prompts** *@
  2026.12.30b1*

  It names files that cannot be loaded, invalid parts of `catalog.toml`, and kits with a name that another source of the space already uses. The rest of the source works.

- ☆ **[MCP] `resolve_kits` says why a user has no kits** *@
  2026.12.30b1*

  The new field `no_kits` tells the agent whether the user is in no space or their spaces are empty, and what they can do about it.

- ☆ **[UI] Spaces: groups of people who share kits and prompts** *@
  2026.12.30b1*

  People get in by an invitation, which says before they accept that the kits of the space reach their agents, or by a role that an admin links to the space. A space is visible only to the people in it. `QM_SPACE_CREATOR_ROLES` limits who can create one.

- [API] Routes for offers and subscriptions *@ 2026.12.30b1*

  `GET /api/offers`, `/api/spaces/{space}/subscriptions/{provider}` and `GET /api/spaces/{space}/subscribers`. `offered=true` reads a kit as its space offers it, and `subscriptions` of a kit names the spaces that subscribe to it. Agents get 403 for all offers and subscriptions.

- [Ops] `offer = "all"` in `catalog.toml` offers every kit of a space
  *@ 2026.12.30b1*

  It includes the kits that the space gets later. The catalog check lists the offered kits.


### Changed
- ☆ **[Ops] The server signs users in itself and has a database** *@
  2026.12.30b1*

  The web UI needs a client with a secret at the identity provider. `QM_OIDC_CLIENT_ID`, `QM_OIDC_CLIENT_SECRET` and `QM_ENCRYPTION_KEY` are required, and the server names every one that is missing. Users, sessions and app tokens are in one SQLite file (`QM_DATABASE_PATH`). Everybody is a new user, and app tokens have to be created anew. The *Upgrading* page of the documentation lists the steps.

- ☆ **[Ops] Exported metrics name no kits and no domains** *@
  2026.12.30b1*

  The labels `kit` and `domain`, the metric `qm.section.fetches` and `QM_METRICS_SECTION_LEVEL` are gone, because whoever reads the metrics may not be in the space. The *Metrics* page still shows the figures for each kit to the people who get it.

- ☆ **[UI] The Kits and Prompts pages list one group for each space**
  *@ 2026.12.30b1*

  The page of a space shows its kits and prompts, and marks the mandatory ones. Who has no kits yet is told what to do. The addresses of kits and prompts contain the space, so old links to them do not work.

- ☆ **[MCP] `space/kit` is the full name of a kit** *@ 2026.12.30b1*

  The short name works as long as only one space of the user has a kit with this name. Otherwise the answer lists the full names to choose from. This is the same for prompts, version pins, skills and the REST API, where `?space=` selects one.

- ☆ **[Ops] `QM_KITS_ROOT` creates a space for everybody who can sign
  in** *@ 2026.12.30b1*

  It is for small installations with one folder of kits. The space has the short name `default`, and admins manage it. If different people need different kits, remove the setting and create spaces instead. It needs the built-in runner.

- ☆ **[Ops] Kits and prompts come from spaces, not from mounted
  folders** *@ 2026.12.30b1*

  Without a space, an agent gets no kit. People create one in the web UI and add its sources: git repositories, GitLab projects or folders. The *Upgrading* page of the documentation has the steps from a mounted catalog to spaces.

- [Ops] The container stops within a few seconds *@ 2026.12.30b1*

  Open requests get 5 seconds to finish before the server stops.

- [UI] The Connect page shows `.mcp.json` for VS Code *@ 2026.12.30b1*

  This file in the root of a project replaces `.vscode/mcp.json`, which VS Code stops reading in February 2027.

- [Ops] A setting that no longer exists stops the startup *@
  2026.12.30b1*

  The message lists all of them at once, with what to use instead. Before, the server ignored most of them.

- [UI] App tokens need a name *@ 2026.12.30b1*

  The name is unique for each user. Admins no longer see when the owner of a token last signed in.

- [UI] The web UI shows why nobody is signed in *@ 2026.12.30b1*

  A signed-out visitor gets a page with a *Sign in* button instead of being sent away at once. When the identity provider does not answer or access is refused, the page says so and offers to check again.

- [Ops] The catalog check reports what a source of a space would show
  *@ 2026.12.30b1*

  `python -m app.catalog_check` accepts kits in any folder, checks the prompts too, ignores links like a runner does, and has new codes, such as `broken-kit` instead of `load`. `--team` is gone. `python -m app.eval` needs `--kits-root`.

- [Ops] `/readyz` and `/healthz` check the database instead of the kit
  folder *@ 2026.12.30b1*

  A server without kits is ready.

- [MCP] A new version of a source replaces the old one all at once *@
  2026.12.30b1*

  Agents get either the old or the new files, never a mixture. If the source cannot be read, the old version stays. A script or template of a kit that changed after an agent loaded the kit is refused with the advice to load it again.


### Security
- ☆ **[API] Agents cannot change anything** *@ 2026.12.30b1*

  Access tokens and app tokens read only, whatever roles their user has. Spaces, app tokens and the registration of REST clients are managed by a person in the web UI.

- ☆ **[UI] The browser no longer holds tokens of the identity
  provider** *@ 2026.12.30b1*

  A session cookie that scripts cannot read replaces them. All tabs share one sign-in, which survives closing the tab. It ends after 8 hours without use or 24 hours after the sign-in, and `QM_SESSION_IDLE_MINUTES` and `QM_SESSION_MAX_HOURS` change that.

- [Ops] A server without sign-in answers only under its own names *@
  2026.12.30b1*

  With `QM_AUTH_DISABLED=true`, these are `localhost`, `127.0.0.1` and the host name in `QM_RESOURCE_BASE_URL`. Other websites can no longer reach it through the browser of a user.


### Removed
- ☆ **[MCP] The tools that change prompts** *@ 2026.12.30b1*

  `create_catalog_prompt`, `update_catalog_prompt` and `delete_catalog_prompt` are gone. `list_catalog_prompts` and `get_catalog_prompt` still read prompts.

- ☆ **[UI] Kits and prompts are no longer edited in the web UI** *@
  2026.12.30b1*

  The web UI shows them, and they are changed where they are kept: in a git repository or a folder. `catalog.toml` lists the mandatory kits.

- ☆ **[Ops] WebDAV is gone** *@ 2026.12.30b1*

  Kits can no longer be opened as a network drive. Edit them in the git repository or the folder that they come from. The *Upgrading* page of the documentation lists the steps.

- ☆ **[API] The routes for layers, teams and private entries, and all
  that change kits** *@ 2026.12.30b1*

  `/api/kits` and `/api/prompts` have only `GET` routes. `/api/kits/layers`, `/api/prompts/layers`, `/api/teams`, `/api/company-catalog`, `/api/private-kits`, `/api/private-prompts` and `/api/kits/{name}/applicability` are gone. Kits and prompts have the fields `space` and `address`, and `error` says why one cannot be loaded. `applicability` is part of `/api/kits/{name}`. `/api/me` has no `editor`.

- ☆ **[Ops] Kit layers, teams, private kits and the editor role** *@
  2026.12.30b1*

  With them go private prompts, `binding` sections and the settings `QM_PRIVATE_KITS_ROOT`, `QM_PRIVATE_PROMPTS_ROOT` and `QM_EDITOR_ROLE`. The people who manage a space decide who gets its kits, and a role of the identity provider can be linked to a space. Admins see no kits by being admin. The subscriptions of teams are not taken over: managers subscribe their spaces again.

- [Ops] The certificate checks can no longer be turned off *@
  2026.12.30b1*

  `QM_EXTRA_CA_CERTS` adds the certificate authorities of your organization. It replaces `QM_TLS_CA_BUNDLE` and `QM_TLS_INSECURE_SKIP_VERIFY`.

- [Ops] The headers `X-Client-Id` and `X-Client-Secret` *@
  2026.12.30b1*

  The `QM_COPILOT_AUTH_*` settings are gone. Agents that cannot open a browser use an app token. The *Connect* page has a guide for Copilot on GitHub.


### Fixed
- [MCP] `resolve_kits` answers when no kit has a longer word *@
  2026.12.30b1*

  If the names and descriptions of all kits had words of one letter only, every call failed.

- [API] Comparing versions of a kit without `CHANGELOG.md` answers 404
  *@ 2026.12.30b1*

  It answered 500 before. The message says what is missing.

- [MCP] An outage of the identity provider answers 503, not 401 *@
  2026.12.30b1*

  When the server cannot check an access token because the identity provider does not answer, clients no longer get told that their sign-in is invalid. They can try again later instead of asking the user to sign in. App tokens work during an outage.

- [MCP] Prompts no longer offer an argument that does not exist *@
  2026.12.30b1*

  MCP clients showed the argument `_body` for every prompt of the catalog.


## Release 2026.12.26 (2026-12-26)

No upgrade steps. Kits can now hold scripts and templates, which 
agents save as files instead of reading them. Merge kits that use this
 only after the new server runs, because older servers do not serve 
the files.

The web UI works in narrow windows, its menus are 
readable, and the changelog is sorted by type. The documentation is 
rewritten in short and simple sentences.



### Added
- ☆ **[MCP] Kits can hold scripts and templates that agents save as
  files** *@ 2026.12.26b1*

  Files in the `scripts/` and `assets/` folders of a kit major are part of its skill and served as binary data. Claude Code saves them to disk, so a script no longer fills the agent's context. Clients that cannot read resources use `get_kit(name, file=…)`.

- [Ops] The catalog check reports files of a kit that are not served
  *@ 2026.12.26b1*

  The warning `file-ignored` names Markdown, links and folders in `scripts/` and `assets/`.


### Changed
- [UI] The changelog groups the changes of a release by type *@
  2026.12.26b1*

  New features come first, then changes, removals and fixes. Within a type, the most important changes come first.


### Fixed
- [UI] The account menu shows the version of the release *@
  2026.12.26b1*

  Before, it showed only the commit. The response header `X-Quartermaster-Version` and the metrics now have the right version too, not 0.1.0.

- [UI] Menus hide the page behind them *@ 2026.12.26b1*

  Their background was transparent, so text of the page showed through.

- [UI] The main menu fits every window width *@ 2026.12.26b1*

  Pages that do not fit move into a *More* menu. The open page always stays in the bar. Before, the menu wrapped or was cut off at some widths.


### Doc
- [Ops] The documentation is up to date and easier to read *@
  2026.12.26b1*

  The pages describe the current server and web UI, in short and simple sentences and with new screenshots. The new page *Configuration* lists all settings. *Connect your agent* has steps for more agents and for app tokens.


## Release 2026.12.24 (2026-12-24)

Teams can have kits of their own, choose which ones are mandatory, and
 offer them to other teams, which subscribe to what they want. Agents 
say what their work is about, and kits made only for other fields are 
left out. The answer names the kits an agent has not loaded yet, and 
the *Metrics* page shows whether agents open them.

Operators must act
 before the upgrade: roles now come from the identity provider, so 
whoever edits company-wide kits needs the new role `ai-skill-admin`, 
and the server does not start while `QM_INITIAL_EDITORS` or 
`QM_ROLE_STORE_PATH` is set. Catalogs must list their mandatory kits 
in a `catalog.toml`, because `always_select` has no effect any more. 
The *Upgrading* page ("Upgrading from 2026.12.10") lists every step 
for operators, catalog maintainers and downstream agents, each with a 
check.

The second beta needs no further steps. Quartermaster now 
works after only connecting to it, without a section in `AGENTS.md`, 
and work that belongs to two fields keeps the kits of both.



### Added
- ☆ **[UI] Metrics show whether agents open the kits they are pointed
  at** *@ 2026.12.24b1*

  The *Metrics* page counts each suggested kit once per conversation, apart for mandatory and matching kits, and gives a range where calls did not say which conversation they belong to. It also shows how often agents give a context and what that leaves out. `qm.kit.followups` and `qm.context.domains` carry the same figures to a monitoring system. The *Observability* page says how to read them.

- ☆ **[UI] A Teams page shows and changes what a team's agents get**
  *@ 2026.12.24b1*

  Editors choose the mandatory kits of their team, subscribe to kits of other teams and offer their own. Admins choose the kits that are mandatory for the whole company. A team can also keep its catalog in git: the page then links to the repository.

- ☆ **[Ops] Teams can offer kits to each other** *@ 2026.12.24b1*

  A team offers a kit in the `[offer]` table of its `catalog.toml`. Another team gets it only when one of its editors subscribes, to one major version of it (`[subscribe]`). Until then only people see the offer, in the web UI: agents do not hear of it.

- ☆ **[Ops] Teams have kits of their own** *@ 2026.12.24b1*

  A layer in the layers file with a `role` belongs to a team. Only members see its kits, in agents, the web UI, the API and WebDAV, and only editors in the team (`QM_EDITOR_ROLE`) change them. Two teams may have a kit of the same name: `team/name` tells them apart.

- [MCP] A guide on using Quartermaster, as a skill and as a prompt *@
  2026.12.24b2*

  `skill://using-quartermaster/SKILL.md` and `get_prompt("using_quartermaster")` have the details, such as version pins, unattended agents and reminders for long sessions. The skill is always listed. `QM_SKILLS_LISTING` decides about kits only.

- [Ops] Evaluations can check contexts and domains *@ 2026.12.24b1*

  Cases in `eval-cases.yaml` accept a `context`, the selection comparison reports `forbid@1` and `ordered`, and `python -m app.eval --contexts` measures which domains a list of contexts fits.

- [API] Routes for teams, mandatory kits, offers and subscriptions *@
  2026.12.24b1*

  `/api/teams`, `/api/company-catalog` and `/api/offers`. `POST /api/kit-suggestions` takes a task and a context.

- [UI] The Connect page explains how to connect Claude chat *@
  2026.12.24b1*

  With a text for Claude's instructions, so that a chat about dinner plans does not get kits for coding.

- [UI] A page lists the kits that teams offer *@ 2026.12.24b1*

  With a search, and the number of teams that subscribe to each. The *Kits* page shows the newest offers.

- [Ops] Catalogs can declare domains and tag kits with them *@
  2026.12.24b1*

  `catalog.toml` describes the fields a catalog covers, and a kit major lists its fields as `domains` in `instructions/index.toml`. The catalog check reports tags that are not declared. `QM_DOMAIN_MIN_SCORE` and `QM_DOMAIN_MAX_GAP` tune the comparison with the context, which needs the embedding model.

- [MCP] `resolve_kits` asks the agent once per conversation for a
  missing context *@ 2026.12.24b1*

  The kits still come back, with `needs_clarification` and the reason `no_context`. It tells the agent to take the context from the `Context:` line of `AGENTS.md`, its system prompt, the conversation or the project, and to change no file when nobody can answer.


### Changed
- ☆ **[MCP] Quartermaster works without a section in `AGENTS.md`** *@
  2026.12.24b2*

  The server instructions now hold the whole routine and fit into the 4,096 characters that Claude Code passes on, which cut off half of them before. The description of `resolve_kits` says when to call it, for clients that show an agent only the tools. Sections you already have keep working. They are useful to fix the context of a repository.

- ☆ **[Ops] `mandatory` in `catalog.toml` replaces `always_select`**
  *@ 2026.12.24b1*

  `always_select` in `applicability.json` has no effect. A catalog lists the kits that agents are always told about in a `catalog.toml` next to the kit folders: a company-wide one for everybody, one of a team for that team. In `resolve_kits`, such kits carry `mandatory` instead of `always_select`.

- ☆ **[MCP] `resolve_kits` says which kits the agent has not loaded
  yet** *@ 2026.12.24b1*

  `next_step` in the response names them, mandatory ones first. The new `session_id` tells the server which conversation a call belongs to: agents pass it to later `resolve_kits` and `get_kit` calls. So sections are no longer sent twice with clients that have no MCP session, and subagents no longer miss sections that only the agent that started them got. `QM_RESOLVE_DEDUP_TTL_SECONDS` is now 8 hours by default.

- ☆ **[MCP] Kits for other fields than the work at hand are left out**
  *@ 2026.12.24b1*

  `resolve_kits` takes a `context`: what the work is about, who it is for and its field. Kits made only for other fields are left out, and `left_out_by_context` says how many. When the context fits a field only just, its kits are listed without content and the agent is told to judge (`unsure_by_context`). Kits without a domain always stay, and without a context nothing is left out. The context is never logged or stored.

- ☆ **[Ops] Roles come from the identity provider** *@ 2026.12.24b1*

  Who may change kits is decided by roles in the access token, not by a list in Quartermaster. Editors of 2026.12.10 need the new role `ai-skill-admin` (`QM_ADMIN_ROLE`): without it nobody can change company-wide kits and shared prompts. `QM_INITIAL_EDITORS` and `QM_ROLE_STORE_PATH` stop the startup, and the *Users* page is gone. `QM_ROLE_CLAIMS` says where the token lists roles. The *Upgrading* page has the steps.

- [MCP] Work that belongs to two fields keeps the kits of both *@
  2026.12.24b2*

  When a context is much closer to one field than to another it also fits, such as a program that makes models for 3D printers, the kits of the other field are listed last for the agent to judge. Before, they were left out.

- [MCP] Agents mention kit versions only when a newer one exists *@
  2026.12.24b2*

  A kit used at its newest version is no longer reported because older ones exist. A kit held at an older version now is, also when it is pinned. Before, a pin silenced the note.

- [UI] The Connect page describes the `AGENTS.md` section as optional
  *@ 2026.12.24b2*

  The reminder hook for Claude Code asks for what the work is about, not for a line in `AGENTS.md`.

- [MCP] A missing context no longer leads to a question about
  `AGENTS.md` *@ 2026.12.24b2*

  `needs_clarification` with the reason `no_context` tells the agent to work out the context by itself. Before, it also told the agent to offer a change to the project's instruction files.

- [Ops] Metrics name only company-wide kits *@ 2026.12.24b1*

  Kits of teams count as `(team)` and private kits as `(private)`. The *Metrics* page names a kit only to those who may see it. `qm.resolve.calls` has the new labels `context_source`, `context_filter` and `asked_again`.

- [API] Answers depend on the caller's roles and teams *@
  2026.12.24b1*

  `GET /api/me` returns `admin` and `editor` instead of `role`. `editable` on a kit says whether the caller may change it, `editable_here` whether its layer accepts changes. Layer lists have no `path`.

- [Ops] WebDAV follows the roles and teams *@ 2026.12.24b1*

  Changing files needs the admin role for company-wide layers, and the editor and team role for a team's layer. Layers of other teams answer 404. App tokens carry the roles their owner had at the latest sign-in, so tokens from before the upgrade can change nothing until the owner signs in.

- [MCP] `integrate_project` installs and upgrades the Quartermaster
  section *@ 2026.12.24b1*

  The prompt finds an existing Quartermaster section in the agent-instruction files, replaces the old paragraph with the current one and fills in its `Context:` line. It writes only after the person agrees. The section is also on the *Connect* page.

- [UI] The kit finder takes the context and explains its result *@
  2026.12.24b1*

  It shows which kit an agent gets at once, which ones it can open, which are mandatory, and what the context left out. Below, it lists kits other teams offer that fit the task and that your agents do not get yet.

- [UI] The Kits page groups kits by where they come from *@
  2026.12.24b1*

  Private kits, those of your teams, those from other teams and company-wide kits have a group each. A kit's page says which work the kit is for, where it comes from, which of your teams subscribe to it and for whom it is mandatory. *New kit* asks where the kit goes.


### Security
- [Ops] Kit folders may not overlap the folder of private kits *@
  2026.12.24b1*

  With `QM_PRIVATE_KITS_ROOT` inside a kit folder, everybody with an app token could read the private kits of all users over WebDAV. The server no longer starts with such settings. The *Upgrading* page has the step.


### Removed
- [API] The role management routes `/api/roles` *@ 2026.12.24b1*

  Assign roles at the identity provider instead.


## Release 2026.12.10 (2026-12-10)

No upgrade steps: the only change since 2026.12.4 is that the tools 
which change nothing say so, so clients may run them without asking.



### Added
- [MCP] Tools that change nothing are marked read-only *@
  2026.12.10b1*

  `resolve_kits`, `get_kit`, `search_kit_content`, `compare_kit_versions`, `evaluate_catalog`, `list_prompts`, `get_prompt`, `list_catalog_prompts`, `get_catalog_prompt` and `check_existing_gap_issue` carry the MCP `readOnlyHint` annotation, so clients may run them without asking first. Claude Code's plan mode, for example, asked before every Quartermaster call. The tools that create, change or delete something (`create_catalog_prompt`, `update_catalog_prompt`, `delete_catalog_prompt`, `request_clarification_or_addition`) are not marked.


## Release 2026.12.4 (2026-12-04)

Kits are now selected by their descriptions instead of the trait 
vocabulary and served as MCP skills, and `resolve_kits` inlines only 
the best kit, so a typical response is about seven times smaller. The 
server runs on FastMCP 4.2 and also speaks the sessionless 2026-07-28 
MCP protocol. Sign-in works with any OpenID Connect provider, and the 
web UI is rebuilt around kits and prompts.

Deployments, catalogs and 
clients that change nothing break: the `QM_KEYCLOAK_*` settings are 
replaced and an audience is required, removed settings left in a 
`.env` file stop startup, the trait keys of `applicability.json` have 
no effect, and the superseded kit-discovery tools are gone. The 
*Upgrading* page ("Upgrading from 2026.10.29") lists every step for 
operators, catalog maintainers and downstream agents, each with a 
check.



### Added
- ☆ **[UI] See which kits an agent would get for a task** *@
  2026.12.4b1*

  The *Kits* page starts with a task field, and shows which kits were opened most and which need a look. Trying a task does not count as usage. Also as `GET /api/kit-suggestions?task=`.

- ☆ **[MCP] Kit pins work without a repository, and operators can set
  pin profiles** *@ 2026.12.4b1*

  Pins are the `pins`/`pin` tool arguments, whatever they come from: an agent without a workspace passes the pins its author wrote into its system prompt, a coding agent may keep them in `.quartermaster.toml`. Operators can also pin kits on the server with `QM_PIN_PROFILES_FILE`, a TOML file of profiles matched by a claim of the caller's token (for example `azp`), each with per-kit pins and an `unpinned` policy (`earliest` or `latest`). The first matching profile applies. A kit's version is chosen by an explicit `version`, then the caller's pin, then the profile's pin, then the unpinned policy. The `min_version` floor still lifts unpinned picks. The *Upgrading* page of the documentation lists the steps.

- ☆ **[MCP] `resolve_kits` returns open questions as data, and
  `interactive=false` never asks** *@ 2026.12.4b1*

  Every `resolve_kits` response now carries `needs_clarification` (`null`, or `{reason, question}` with reason `empty_task` or `no_match` and a suggested question for the user) so an agent with nobody to ask can act on them or hand them to a human. The new `interactive` argument (default true) set to false means the server never sends an elicitation request for that call. `QM_ELICITATION_ENABLED=false` does the same for every call and cannot be overridden by a call. An empty task no longer raises an error, in any mode: the response has no kits and `needs_clarification.reason` is `empty_task`. Callers that caught the empty-task error should check that field instead.

- ☆ **[MCP] Kits are served as MCP skills
  (`skill://v<N>/<kit>/SKILL.md`)** *@ 2026.12.4b1*

  Quartermaster implements the MCP Skills extension (SEP-2640, `io.modelcontextprotocol/skills`): every major of every kit you can see is a skill at `skill://v<N>/<kit>/`, readable with `skills/get` (sessionless 2026-07-28 protocol) and `resources/read` (both protocols). `SKILL.md` is generated from the kit: its frontmatter carries the kit name, the summary as `description` and `metadata.version` (plus `metadata.requires-tools`), its body the `always_load` sections and links to the other sections, each served as `<section-id>.md`. Every file has a `sha256:` digest that changes only with its content. Private kits are skills for their owner only. Catalog edits are served on the next request. On a session-based connection, a skill file read counts as delivered, so a later `resolve_kits` in the session lists those sections under `already_delivered`. The *Upgrading* page of the documentation lists the steps.

- [API] Read a section of a private kit *@ 2026.12.4b1*

  `GET /api/private-kits/{name}/versions/{version}/sections/{section_id}`.

- [MCP] Kits can declare the tools they need, and `resolve_kits`
  returns them *@ 2026.12.4b1*

  A kit manifest takes an optional `requires_tools` list of opaque tool IDs (a capability tag such as `mail.send`, or `<mcp-server-label>/<tool-name>`). `resolve_kits` returns the sorted union for the selected kits as `requires_tools`, and each kit that needs tools repeats its own, so a platform can map them to its own tool registry. Quartermaster never interprets the IDs. An ID must be 1 to 200 characters of letters, digits and `. _ - / :`, listed once. A manifest that breaks this is rejected. Operators can set `QM_KNOWN_TOOLS_FILE` (one ID per line) to get a catalog warning for IDs it does not list.

- [Ops] `QM_MCP_INSTRUCTIONS_FILE` serves operator-supplied MCP
  instructions *@ 2026.12.4b1*

  Point the setting at a Markdown file to replace the bundled, coding-oriented MCP `instructions` without rebuilding the image. The file is read at startup and served verbatim as the whole string, so the bundled closing sentences (including the hint about the gap-request tools) are not appended. A missing, unreadable, non-UTF-8 or empty file stops startup with an error naming the setting and path. Unset keeps the bundled text.

- [Ops] `python -m app.skills_import` imports a skill folder as a kit
  *@ 2026.12.4b1*

  Turns an Agent Skills folder into the kit layout: the `SKILL.md` body becomes an `always_load` section, every other Markdown file an on-demand section, links to renamed files are rewritten. Files that are not Markdown are not imported. It creates the kit (with an `applicability.json` only when the skill names tools) or adds a new major to an existing kit, never overwrites a major, and prints what the author must review.

- [Ops] `QM_SKILLS_LISTING` sets what `skills/list` advertises *@
  2026.12.4b1*

  `none` (default) lists no skill in `skills/list` and `resources/list`. `all` lists every major of every kit the caller can see. Reading a skill works either way.

- [MCP] `resolve_kits` returns each kit's skill URI *@ 2026.12.4b1*

  Each kit in a `resolve_kits` response carries `skill`, the `SKILL.md` URI of the major it selected (pins and the version policy decide which). File digests are listed by `skills/get`, not in the response.

- [Ops] `python -m app.catalog_check` checks a kit catalog *@
  2026.12.4b1*

  Loads every kit as the server does and reports, with exit status 1 on errors, majors that fail to load or are not served as skills (with the reason), manifest keys with no effect, `requires_tools` unknown to `QM_KNOWN_TOOLS_FILE`, and descriptions that are too short or cut at 1024 characters. It also warns when a kit is not in the top 3 for the task derived from its own description and about near-duplicate descriptions (errors with `--strict`). It needs only `--kits-root`, so a catalog repository can run it in CI. `--json` prints the report as data. It replaces the `check_catalog.py` script of the *Upgrading* page.

- [UI] Set-up snippets include the client id to sign in with *@
  2026.12.4b1*

  With `QM_MCP_CLIENT_ID` set, the Claude Code, VS Code and opencode snippets carry a preconfigured client id, for providers where clients cannot register themselves.

- [UI] Editors can list and revoke the app tokens of all users *@
  2026.12.4b1*

  On the *Users* page, and through `GET /api/admin/app-tokens` and `DELETE /api/admin/app-tokens/{id}`.


### Changed
- ☆ **[UI] New web UI** *@ 2026.12.4b1*

  Kits and prompts show the list beside the open entry, with your private ones under *Only you*. The *Connect* page replaces *Integrate* and *Mount*. *Metrics* shows which kits are used, never used or missed by the search, instead of charts of the selection engine. There is no separate start page any more: Quartermaster opens on the kits. Old links to a kit editor, private kits, *Integrate* or *Mount* open the list of kits.

- ☆ **[Ops] `applicability.json` is optional, and its trait keys have
  no effect** *@ 2026.12.4b1*

  A kit's `applicability.json` now holds only `always_select` and `requires_tools`, and a kit without one gets the defaults. The trait keys (`kit_type`, `summary`, `domains`, `languages`, `frameworks`, `contexts`, `requires`, `excludes`, `optional_signals`, `related_kits`, `priority`) are ignored: a catalog that has them still loads, and all such kits are named in one catalog warning returned in the `resolve_kits` `warnings`. Kit descriptions are the only selection signal, so each major's `index.toml` summary must say what the kit is for. `PUT /api/kits/{name}/applicability` and kit creation reject the trait keys (422), an empty manifest removes the file, kit creation no longer needs one, and `GET /api/traits` is gone. The *Upgrading* page of the documentation lists the steps.

- ☆ **[Ops] `QM_UNPINNED_POLICY` replaces
  `QM_CONSERVATIVE_DEFAULT_ENABLED`** *@ 2026.12.4b1*

  `QM_UNPINNED_POLICY=latest` (the default) or `earliest` sets how a multi-version kit is served when no pin covers it. `QM_CONSERVATIVE_DEFAULT_ENABLED` is removed: replace `true` with `QM_UNPINNED_POLICY=earliest` and drop `false`. An unknown key left in a `.env` file fails settings validation. The *Upgrading* page of the documentation lists the steps.

- ☆ **[MCP] Agents get the newest version of a kit unless it is
  pinned** *@ 2026.12.4b1*

  A kit with several majors used to be served at its oldest one, with a `version_advisory` telling the agent to ask the user for a decision. Now the newest major is served, and the agent adds one short note after its work, once per conversation, naming the kits it used that exist in other versions and how to switch. The choice is saved as a pin in `.quartermaster.toml`. In the `resolve_kits` response, `version_note` and `version_report` replace `version_advisory`. Set `QM_UNPINNED_POLICY=earliest` to keep serving the oldest major. The *Upgrading* page of the documentation lists the steps.

- ☆ **[Ops] Invalid settings stop startup** *@ 2026.12.4b1*

  Any settings validation error (a missing required value, an unknown key in `.env`, a missing or malformed `QM_PIN_PROFILES_FILE`, `QM_KIT_LAYERS_FILE` or `QM_VERSION_POLICY_FILE`) now stops the server at startup with the validation message. Before, the server started anyway and the error surfaced later as failing requests. An empty value such as `QM_PIN_PROFILES_FILE=` counts as unset. The *Upgrading* page of the documentation lists the steps.

- ☆ **[Ops] Metrics measure what selection offers and what agents
  fetch** *@ 2026.12.4b1*

  Telemetry now answers whether `resolve_kits` offers the kits agents go on to use, without recording the task. Every response records the kits it offered and their rank, the response size in tokens, the retrieval candidates, the engine, whether a clarification is pending and, with an LLM, the rerank latency and whether it changed the order or failed. A fetch (`get_kit`, `resources/read` of a skill file, `skills/get`) is linked to the newest response that offered the kit to the same MCP session, or without a session to the same authenticated caller within 30 minutes, and records the rank it was offered at, or that it was not offered (a selection miss). New OpenTelemetry metrics: `qm.kit.offers`, `qm.kit.fetches`, `qm.resolve.response_tokens`, `qm.resolve.candidates`, `qm.resolve.kits`, `qm.rerank.duration`. `qm.resolve.calls` gains `engine` and `needs_clarification` labels and `qm.section.fetches` replaces `qm.section.deliveries`. Removed: `qm.resolve.engine`, `qm.resolve.confidence`, `qm.resolve.coverage`, `qm.resolve.broadening_recommended`, the delivered, offered and suppressed token histograms, `qm.kit.deliveries` and `qm.kit.delivered_tokens`. The in-app Metrics page shows the production recall proxy (the share of attributable fetches whose kit was offered), misses, the ranks fetched kits were offered at, offered against fetched per kit with never-offered kits listed, response tokens and rerank outcomes. Its resolve and delivery history restarts on the upgrade. Sessions and callers only key the in-memory linking and are never stored or used as metric labels. The *Upgrading* page of the documentation lists the steps.

- ☆ **[MCP] `resolve_kits` says when probably no kit applies** *@
  2026.12.4b1*

  When even the best kit is hardly similar to the task, the response reports `confidence: "low"` and lists the kits without inlining any, so the agent judges from their descriptions. `QM_SELECTION_MIN_SCORE` (default 0.55, `0` turns it off) sets the similarity to reach, and a successful LLM rerank decides instead of it. The `broaden` argument and the `broadening_recommended` field are removed. The *Upgrading* page of the documentation lists the steps.

- ☆ **[MCP] `resolve_kits` inlines only the best kit, and responses
  shrink sevenfold** *@ 2026.12.4b1*

  A `resolve_kits` response used to inline the `always_load` sections and list the on-demand sections of every kit, with every skill file's digest: about 12 800 tokens for a typical task. Now only the first kit carries `always_load_markdown` and `fetch_on_demand`. Every other kit is a pointer with `name`, `version`, `description` (formerly `summary`) and `skill` (the `SKILL.md` URI, a string), plus `requires_tools` and `version_note` when they apply. The agent reads a kit's `SKILL.md` (or calls `get_kit(name)`) when the work needs it. `fetch_on_demand` entries are `{id, title}`, `already_delivered` is a list of section ids, and `always_select` kits are appended as pointers marked `always_select: true` instead of being inlined into every response. On the evaluation corpus a typical response drops to about 1 700 tokens with the same selection (an expected kit in the top five for 71 % of tasks). The default `limit` stays 8. With `include_diagnostics=true` the response also reports the retrieval `candidates` and the `rerank` outcome. Code that read the inlined content of every kit must read the skills instead. The *Upgrading* page of the documentation lists the steps.

- ☆ **[Ops] Any OpenID Connect provider works, and an audience is
  required** *@ 2026.12.4b1*

  Quartermaster signs users in with any standard provider (Keycloak, Microsoft Entra ID and others) and reads its endpoints and keys from the discovery document. `QM_OIDC_ISSUER` replaces `QM_KEYCLOAK_URL` and `QM_KEYCLOAK_REALM`, `QM_OIDC_AUDIENCE` replaces `QM_KEYCLOAK_AUDIENCE` and is required, `QM_WEBUI_OIDC_CLIENT_ID` replaces `QM_WEBUI_KEYCLOAK_CLIENT_ID`. `QM_OIDC_USER_ID_CLAIM` names the claim that identifies a user (default `sub`, as before). Clients that send `X-Client-Id` and `X-Client-Secret` must get tokens for the same audience. The *Upgrading* page lists the steps, including the audience mapper Keycloak needs.

- [UI] Kits show when agents get them *@ 2026.12.4b1*

  The dialog edits `always_select` and `requires_tools` only and lists any ignored keys, which saving removes. OpenTelemetry catalog metrics lose their `domain` attribute, and `qm.trait.matched` is gone.


### Security
- ☆ **[Ops] App tokens stop working when their owner no longer signs
  in** *@ 2026.12.4b1*

  An app token is rejected (MCP, REST, WebDAV and metrics) once its owner has not signed in through the identity provider for 30 days (`QM_APP_TOKEN_MAX_ABSENCE_DAYS`). Signing in again reactivates it. Using the token does not count. Existing tokens get the full period from the upgrade. An app token can no longer create app tokens.


### Removed
- ☆ **[MCP] Kits are selected by their descriptions, and the trait
  vocabulary is gone** *@ 2026.12.4b1*

  `resolve_kits` no longer maps a task onto a trait vocabulary. It retrieves kits by their descriptions (kit name, the summary of each major's `index.toml`, section titles and glosses) with keyword search (BM25) and embeddings, fused by reciprocal rank, over the kits the caller may see. On a corpus of realistic tasks an expected kit is in the top five for 71 % of tasks, against 45 % before. With an LLM configured (`QM_LLM_*`), the top `QM_SELECTION_CANDIDATES` (default 25) go to the LLM with their name and description, which reorders them and may drop the ones that do not fit. Any LLM failure keeps the retrieval order. The response loses `inferred_traits` (and trait `provenance` under diagnostics), `needs_clarification` loses `missing`, and `engine` reads `hybrid`, `bm25` (no embeddings) or either with `+rerank`. Each kit's `summary` is now the served major's `index.toml` summary. The gap tools lose their `discovered_traits` argument and the canned prompt `trait_selection_bootstrap` is gone. Settings `QM_EMBEDDINGS_TOP_K_PER_CATEGORY`, `QM_GAP_DETECTION_ENABLED`, `QM_GAP_RECALL_MIN_SCORE` and `QM_GAP_LEXICAL_MIN_OVERLAP` are removed. An unknown key left in a `.env` file fails settings validation. The *Upgrading* page of the documentation lists the steps.

- ☆ **[MCP] MCP sampling removed, and Quartermaster now runs on
  FastMCP 4.2** *@ 2026.12.4b1*

  `resolve_kits` no longer borrows the connecting client's own LLM through MCP sampling: FastMCP 4 dropped server-initiated sampling and the sessionless MCP protocol (2026-07-28) cannot carry it. The only LLM is the server's own (`QM_LLM_*`), which reranks the selected kits. The `QM_SAMPLING_ENABLED` setting is removed. Drop it from any `.env` file, where an unknown key fails settings validation. The server now also speaks the sessionless 2026-07-28 protocol. On it, `resolve_kits` never asks a clarifying question (elicitation needs a session) and does not deduplicate `always_load` sections, so every call inlines them in full. Clients on the session-based protocol keep both. The *Upgrading* page of the documentation lists the steps.

- [MCP] Per-user memory removed *@ 2026.12.4b1*

  The `get_my_memory` and `reset_my_memory` tools, `GET`/`DELETE /api/me/memory` and the `QM_USER_MEMORY_*` settings are gone. The profile only nudged the order of trait-scored kits, which no longer exist. Drop the settings from any `.env` file, where an unknown key fails settings validation. The profile file can be deleted.

- [MCP] Superseded kit-discovery tools removed *@ 2026.12.4b1*

  With kits served as MCP skills, the MCP kit tools are `resolve_kits`, `get_kit`, `search_kit_content` and `compare_kit_versions`. Removed, with their replacements: `select_kits` → `resolve_kits(task)`. `list_available_traits` → none, kits are selected by their descriptions. `list_kits` → `resolve_kits` or `search_kit_content`. `explain_kit_candidate` → `resolve_kits(..., include_diagnostics=true)` (per-kit score and retrieval reasons). `get_kit_outline` → the `fetch_on_demand` sections of `resolve_kits` and each kit's `skill` files, with `version_note` on the `resolve_kits` kit entry. `list_kit_versions` → the `skill://v<N>/<kit>/` skills (`skills/list` with `QM_SKILLS_LISTING=all`). `search_kit_content` hits now carry `skill` (the kit's `SKILL.md` URI) and each matched section a `uri` (its skill file). Clients that allow-list tools by name must drop the removed names. Hooks matching `mcp__quartermaster__resolve_kits` are unaffected. The *Upgrading* page of the documentation lists the steps.


### Fixed
- [MCP] `resolve_kits` no longer fails without the embeddings extra *@
  2026.12.4b1*

  On an install without the `embeddings` extra (`fastembed`), a task that matched no trait made `resolve_kits` fail while checking for a catalog gap. Without `fastembed` the server now logs one warning and selects kits by keyword search.

- [API] Saving a section keeps the `binding` flags of a kit *@
  2026.12.4b1*

  Saving or deleting any section, in the web UI or through the API, removed `binding` from all sections, so other layers could override them. It also failed when a section had no `always_load` key. Check `index.toml` of kits with binding sections that were edited this way.

- [UI] Set-up snippets register the server as `quartermaster` *@
  2026.12.4b1*

  The Claude Code, VS Code and opencode snippets named the MCP server `instructions`, but the shipped hooks match `mcp__quartermaster__resolve_kits`, so hooks set up from the page never fired. Every snippet now uses `quartermaster`, and a test ties the snippet name to the hook matcher. If you copied an old snippet, rename the server entry. The *Upgrading* page lists the steps.

- [Ops] `QM_OAUTH_SCOPES` accepts space-separated scopes *@
  2026.12.4b1*

  The documented form `openid profile email` failed settings validation. Only a JSON list worked.


## Release 2026.10.29 (2026-10-29)

`resolve_kits` no longer fails with a `TypeError` when a task's traits

are inferred but the match is weak. Operators: the unused

`QM_RESOLVE_ELICIT_MIN_CONFIDENCE` setting is removed; drop it from 
any
`.env` file, where an unknown key now fails settings validation.



### Fixed
- [MCP] `resolve_kits` no longer fails on weak matches with inferred
  traits *@ 2026.10.29b1*

  When a task's traits were inferred but the selection was weak enough to recommend broadening, `resolve_kits` raised a `TypeError` instead of returning kits or asking for clarification. It now asks for clarification only when the selection confidence is low, and otherwise returns the best match. The unused `QM_RESOLVE_ELICIT_MIN_CONFIDENCE` setting is removed.


## Release 2026.9.18 (2026-09-18)

Catalog prompts get their own web UI: browse, create, edit, and delete

shared and private prompts without going through the REST API or MCP

tools directly.



### Added
- [UI] Prompts and Private Prompts management pages *@ 2026.9.18b1*

  The web UI can now browse, create, edit, and delete catalog prompts directly, mirroring the existing kit-management screens: a shared Prompts page (editor-role-gated writes) and a Private Prompts page (any authenticated user manages their own private prompts, no role required), both backed by the existing `/api/prompts` and `/api/private-prompts` REST endpoints.


## Release 2026.9.7 (2026-09-07)

Startup no longer blocks on, or spikes host CPU from, warming the

local embedding model — especially noticeable with a large kit

catalog. See the [Ops] entries below for the new

`QM_EMBEDDINGS_THREADS` / `QM_EMBEDDINGS_WARMUP_NICENESS` settings and

the new `/metrics` gauges for watching warmup progress.



### Added
- [Ops] `/metrics` gauges for embedding warmup state *@ 2026.9.7b2*

  Four new `qm.embeddings.*` observable gauges — `ready`, `warmup_docs_total`, `warmup_docs_done`, and `warmup_thread_niceness` — let operators watch background warmup progress through the catalog vocabulary and confirm `QM_EMBEDDINGS_WARMUP_NICENESS` actually took effect (read back live via `getpriority`), without shelling into the container. The vocabulary batch-encode is now chunked so progress advances visibly instead of jumping straight to done. A failed niceness syscall now logs at WARNING instead of DEBUG, so it is visible in default-level container logs.


### Fixed
- [Ops] Startup embedding warmup no longer blocks startup or spikes
  host CPU *@ 2026.9.7b1*

  A growing kit catalog could make the embedding-vocabulary warmup expensive enough, at full host CPU with no thread cap, that the container was killed and restarted before its listening socket ever opened. The warmup now runs on a dedicated background thread — capped to a configurable core count (`QM_EMBEDDINGS_THREADS`, default 2) and run at lower OS scheduling priority (`QM_EMBEDDINGS_WARMUP_NICENESS`, default 10, Linux-only) — so startup completes immediately and `resolve_kits` serves lexical-only results until embeddings finish warming in the background, with no risk of a request racing the warmup into a second concurrent model load.


## Release 2026.7.30 (2026-07-30)

Kits that are genuinely tech-agnostic (design principles, code style,

testing strategy) could never earn enough trait-match score to survive

ranking alongside implementation-specific kits, so they silently 
never
loaded. A kit can now set `always_select: true` in its manifest 
to be
appended to every `select_kits`/`resolve_kits` result once 
eligible,
bypassing score-based ranking and truncation entirely.



### Added
- ☆ **[MCP] Layered personal prompts catalog** *@ 2026.7.30b1*

  A second catalog type, sibling to kits: single-file Markdown prompts (optional title/description, no versions or sections) with full operator layering and a private per-owner overlay, so a user's own reusable prompts are available across every project without copy-pasting. New MCP tools `list_catalog_prompts`/`get_catalog_prompt`/`create_catalog_prompt`/`update_catalog_prompt`/`delete_catalog_prompt` (private-overlay-only writes), plus a native, user-invoked MCP prompt for every catalog entry. Unlike kits, no shared root is required at all — a deployment with nothing configured still serves each user's private prompts. Distinct from, and untouched by, the existing static `list_prompts`/`get_prompt` canned templates.

- ☆ **[MCP] `always_select` lets a kit bypass ranking and truncation
  entirely** *@ 2026.7.30b1*

  A kit's `applicability.json` can set `always_select: true` so it is appended to every `select_kits`/`resolve_kits` result once eligible, instead of competing on trait-match score — fixing tech-agnostic kits (design principles, code style, testing strategy, etc.) that could never earn enough score to survive ranking alongside implementation-specific kits.

- [API] REST triad for the prompts catalog *@ 2026.7.30b1*

  `/api/prompts` (merged view, editor-gated writes), `/api/prompts/layers` (per-layer CRUD), and `/api/private-prompts` (ownership-gated, any authenticated user manages their own) mirror the kit-catalog REST surface for the new prompts catalog.


## Release 2026.7.27 (2026-07-27)

Quartermaster's first beta release. Kit search now reaches inside

instruction content, not just declared metadata: a new catalog
search 
box and `search_kit_content` MCP tool find a kit by its
name, summary,
 applicability fields, or any section's text —
including matches that 
live only in a section body. `resolve_kits`
also got leaner: a per-
session ledger stops re-sending
`always_load` content already 
delivered this session, and the
default response drops diagnostic-only
 fields.



### Added
- ☆ **[MCP] Free-text search across kit metadata and instruction
  content** *@ 2026.7.27b1*

  New `search_kit_content` tool complements the trait-based `select_kits`/`resolve_kits` for literal-phrase lookups — finding which kit documents a specific config key, error message, or code pattern — by searching kit name, summary, applicability fields, and every section's title/gloss/body.

- [UI] Search box on the kit catalog page *@ 2026.7.27b1*

  The catalog page now has a debounced search box matching kit metadata and instruction content — a matched kit expands to show which section matched with a snippet, linking straight to that section in the kit editor.

- [API] `GET /api/search` for free-text kit search *@ 2026.7.27b1*

  Searches kit metadata and instruction content and returns ranked kits with matched applicability fields and matched section snippets, powering the new web-UI search box and the `search_kit_content` MCP tool.


### Changed
- ☆ **[MCP] `resolve_kits` dedupes always-load content per session,
  leaner payload** *@ 2026.7.27b1*

  A per-session ledger omits `always_load` sections already inlined earlier in the same session (listed under a new self-healing `already_delivered` field with a `get_kit` re-fetch note), and the default response drops fields redundant with the opt-in `include_diagnostics` block. Dedup savings are visible as a "Suppressed" series/KPI in the web UI Metrics view.


## Release 2026.7.14 (2026-07-14)

Quartermaster can now run fully without authentication for trusted

environments: set `QM_AUTH_DISABLED=true` to turn off all 
authentication
and authorization — no bearer token or client 
registration, every caller
a single local editor, and the web UI loads
 straight to the catalog with
no sign-in. Keycloak configuration 
becomes optional. Never enable it in
production.



### Added
- [Ops] Run fully without authentication for trusted environments *@
  2026.7.14a1*

  Setting `QM_AUTH_DISABLED=true` runs Quartermaster with all authentication and authorization turned off for trusted environments: the API, MCP, and WebDAV surfaces accept requests with no bearer token and no client registration, every caller is treated as a single local editor, and the web UI loads straight to the catalog with no sign-in. `QM_KEYCLOAK_URL`/`QM_KEYCLOAK_REALM` become optional. Never enable it in production.


## Release 2026.7.13 (2026-07-13)

Kit authors can now evaluate how well a catalog resolves — measuring

per-kit coverage, false-exclusions, and cross-kit interference — over 
any
kit folder, including kits that are not yet deployed. The 
evaluation works
for any domain and is available as a local CLI, an 
`evaluate_catalog` MCP
tool, a bundled prompt, and an asynchronous 
REST endpoint.



### Added
- ☆ **[MCP] Kit-catalog resolution evaluation for authors** *@
  2026.7.13a1*

  Kit authors can measure how well a catalog resolves — per-kit coverage, false-exclusions (a kit silently dropped when an over-inferred trait matches its `excludes`), and cross-kit interference — over any kit folder, including not-yet-deployed kits in any domain. Exposed through the `evaluate_catalog` MCP tool and the domain-agnostic `catalog_evaluation` prompt.

- [API] Asynchronous catalog-evaluation endpoint *@ 2026.7.13a1*

  `POST /api/eval/resolution` starts an evaluation run and `GET /api/eval/resolution/{id}` polls it for the scored report: failing cases, false-exclusions, cross-kit interference, and trait contamination.


### Changed
- [Ops] Embedding-model warmup is announced instead of looking like a
  hang *@ 2026.7.13a3*

  The server logs a "warming embedding model at startup" line before the blocking startup warmup (paired with the existing completion line), and the evaluation CLI prints a one-time model-load notice on non-terminal runs. Neither the container boot nor a piped eval run now goes silent while the model loads.

- [MCP] Agents can now run and explain the catalog evaluation for kit
  authors *@ 2026.7.13a3*

  The server instructions point kit authors at the `catalog_evaluation` prompt, and that runbook now carries a full interpretation guide — which findings fail a case versus which are advisory, the confirmed-spurious and runaway-trait nuance, a triage order, and a per-finding fix map. A coding agent with Quartermaster registered can discover the runbook, run the evaluation locally against the author's own kit folder, and explain the report with concrete manifest fixes rather than only naming sections.

- [Ops] Progress feedback and resource guidance for the
  catalog-evaluation CLI *@ 2026.7.13a2*

  `python -m app.eval` now shows a live progress bar while it runs and a prettified summary report at the end when run in a terminal (piped output stays plain text). The documented container command caps the resource-heavy run with `--cpus 2 --memory 2g`, which you can drop for full power.


### Fixed
- [MCP] Catalog-evaluation runbook drives docker instead of assuming
  local Python *@ 2026.7.13a4*

  The `catalog_evaluation` prompt now leads with the published container image (`docker run … ghcr.io/exhuma/quartermaster:alpha python -m app.eval`) so an agent whose environment has no Python or Quartermaster checkout can actually run the evaluation, with the direct-Python command kept only as a source-checkout fallback. The image tag is baked to match the release channel the docs and prompt ship in, and the same broken image reference in the evaluating-kits guide was corrected.


## Release 2026.7.12 (2026-07-12)

A public pre-login landing page and a tactical navy/brass redesign 
make
the web UI legible before sign-in, and repositories can now pin 
the kit
version they expect via a repo-side `.quartermaster.toml`. A 
single
malformed kit no longer takes the whole catalog down — it is 
isolated,
flagged in the UI, and skipped by selection.



### Added
- ☆ **[MCP] Per-repo kit version pinning via a repo-side
  `.quartermaster.toml`** *@ 2026.7.12a1*

  A repository can pin the kit version it expects in a `.quartermaster.toml`. Then `resolve_kits`/`get_kit` honour that pin so a repo stays on a known kit revision.

- [UI] Broken kits surfaced in the kit list *@ 2026.7.12a3*

  The kit list flags a malformed kit with an alert row and its load error (and no detail link) so it can be found and fixed.

- [UI] Public pre-login landing page *@ 2026.7.12a1*

  A public landing page now greets visitors before sign-in, so the product is legible without authenticating first.


### Changed
- [UI] Tactical navy/brass redesign with light and dark theming *@
  2026.7.12a1*

  The web UI was restyled with a coherent navy/brass palette across both the light and dark Vuetify themes.


### Fixed
- ☆ **[MCP] A broken kit no longer takes down the whole catalog** *@
  2026.7.12a3*

  A kit whose instructions index is missing or malformed is now isolated and excluded from selection instead of aborting the entire catalog load, so `list_kits`/`resolve_kits` keep serving every healthy kit.

- [UI] Bare `/docs` reaches the documentation site *@ 2026.7.12a3*

  Visiting `/docs` now redirects to the rendered docs index instead of returning the app shell, and a "Docs" link was added to the top navigation.


## Release 2026.7.4 (2026-07-04)

### Added
- [MCP] MCP prompt templates bundled as package markdown *@
  2026.7.4a1*

  The canned MCP prompts are now maintained as bundled markdown templates rather than inline strings, so the prompt text delivered to clients is easier to review and extend.


## Release 2026.7.3 (2026-07-03)

### Added
- ☆ **[MCP] Harness-enforced `resolve_kits` re-run triggers** *@
  2026.7.3a3*

  The MCP `instructions` string and the `resolve_kits` docstring now carry an explicit re-run trigger list: call it again on a change/plan request, when starting a new subsystem, on a direction shift, and after a context compaction.

- ☆ **[MCP] App tokens accepted as `Authorization: Bearer` on the MCP
  mount** *@ 2026.7.3a2*

  Long-lived app tokens now work as bearer credentials on the MCP mount and REST API, giving clients that cannot refresh OAuth (notably opencode) a stable credential.

- [UI] Integrate page ships copy-pasteable agent enforcement hooks *@
  2026.7.3a3*

  The Integrate page gained a harness-enforcement section with ready-to-paste Claude Code hooks (and guidance for opencode, Cursor, Cline, Windsurf and rules-only agents) that keep `resolve_kits` firing throughout a session.


### Fixed
- [UI] Metrics time-series render on a real UTC time axis *@
  2026.7.3a2*

  The metrics dashboard now plots its series against an actual UTC time axis instead of evenly-spaced buckets.


## Release 2026.7.2 (2026-07-02)

### Added
- ☆ **[MCP] Guided auto-evolution: catalog-recall gap detection** *@
  2026.7.2a3*

  When trait inference finds nothing, `resolve_kits` now runs a fuzzy recall pass and reports a genuine catalog gap. New tools `check_existing_gap_issue` and `request_clarification_or_addition` let an agent surface the gap to maintainers.

- [MCP] Per-user memory tools `get_my_memory` / `reset_my_memory` *@
  2026.7.2a3*

  A bounded, per-caller familiarity profile derived from your own resolve history nudges kit ranking (never overriding a real trait match). It is viewable and resettable over the MCP.


### Changed
- [UI] Catalog-growth metrics chart gains a domain selector *@
  2026.7.2a1*

  The catalog-growth chart can now be filtered by domain.


## Release 2026.7.1 (2026-07-01)

Authorization (editor/consumer roles) and owner-only private kits land

together — the largest behavioural change since the initial release.



### Added
- ☆ **[MCP] Owner-only private kits over the MCP** *@ 2026.7.1a4*

  Any authenticated user can author private kits that are visible only to them across `list_kits`, `select_kits`, `resolve_kits` and `get_kit`. Non-owner reads return 404 and private kits never poison the shared trait vocabulary.

- [UI] Users admin screen and Private kits screen *@ 2026.7.1a4*

  The web UI gained a Users admin screen (role management) and a Private screen for authoring owner-only kits. Edit controls are hidden for consumers.

- [API] Editor/consumer roles with `GET /api/me` and `/api/roles` *@
  2026.7.1a4*

  Two roles are introduced — editor (manages the shared catalog and grants roles) and consumer (read-only default) — with new endpoints to read your role and manage the subject-to-role mapping.

- [UI] Metrics dashboard 1h/1d granularity toggle *@ 2026.7.1a3*

  An Hourly/Daily switch re-buckets the token and catalog-growth charts. `GET /api/metrics/overview` gained a `granularity` parameter.


### Changed
- [UI] Kit-layer chip and centred app-bar navigation *@ 2026.7.1a2*

  The active kit layer is shown as a chip and the top navigation was centred.


### Security
- [Security] Kit mutations now require the editor role (HTTP 403 for
  consumers) *@ 2026.7.1a4*

  Every kit-writing REST route and WebDAV write method is gated to editors (default-deny). Breaking for existing deployments: set QM_INITIAL_EDITORS to keep editing.


## Release 2026.6.30 (2026-06-30)

### Added
- [UI] Always-on local metrics dashboard (independent of
  OpenTelemetry) *@ 2026.6.30a2*

  A built-in metrics dashboard now works without any external OTEL collector.

- [MCP] Onboarding prompts *@ 2026.6.30a1*

  New canned MCP prompts guide first-time integration.


### Changed
- ☆ **[MCP] `resolve_kits` aligned with MCP prompts, sampling and
  elicitation** *@ 2026.6.30a1*

  Trait inference now prefers the connecting client's own LLM via MCP sampling (degrading to embeddings, then a lexical floor) and can elicit a clarification. A diagnostic mode reports which engine produced the result.


## Release 2026.6.26 (2026-06-26)

Broad hardening pass plus the introduction of the one-shot 
`resolve_kits`
discovery tool. Note the breaking `QM_` environment-
variable prefix and
the DELETE-returns-204 API change.



### Added
- ☆ **[MCP] `resolve_kits` one-shot discovery tool** *@ 2026.6.26a4*

  Free-text task in, ranked kits out with each kit's always_load sections already inlined. Server-side trait inference collapses the whole list/select/explain/outline/get discovery loop into a single call.

- [UI] Build-identity strip: source-repository link and commit chip *@
  2026.6.26a3*

  The web UI can show a link to the source repository plus a commit chip and identicon, each hidden when its build variable is absent.

- [Ops] Health probes `/livez`, `/readyz`, `/healthz` and hardening
  middleware *@ 2026.6.26a3*

  Dedicated liveness/readiness probes, a per-request correlation id, standard security headers, an X-Quartermaster-Version header, and opt-in rate limiting on registration/token endpoints.

- [UI] Dark Vuetify theme alongside the existing light theme *@
  2026.6.26a3*

  The web UI ships both a light and a dark theme.

- [MCP] Tool-call audit logging *@ 2026.6.26a1*

  Every MCP tool call is now audit-logged on the server.


### Changed
- [MCP] Discovery surfaces now lead with `resolve_kits` *@
  2026.6.26a4*

  The tool docstrings and server instructions steer clients to `resolve_kits` as the default discovery entry point.

- [Ops] All server environment variables are now prefixed with `QM_`
  *@ 2026.6.26a3*

  Configuration is namespaced (e.g. KEYCLOAK_URL becomes QM_KEYCLOAK_URL, KITS_ROOT becomes QM_KITS_ROOT). Breaking: rename every server variable to the QM_ form. VITE_* build variables are unchanged.

- [API] POST creates return a Location header, DELETE returns 204 No
  Content *@ 2026.6.26a3*

  Resource-creating POSTs now return a Location header. DELETE of a kit version or section returns 204 No Content with no body (breaking for clients that read the old 200 payload).


## Release 2026.6.25 (2026-06-25)

### Added
- [UI] opencode integration setup on the Integrate page *@
  2026.6.25a3*

  The Integrate page documents how to connect the opencode client.

- [Ops] Configurable TLS verification for Keycloak validation *@
  2026.6.25a2*

  TLS verification against the Keycloak realm can be configured for self-hosted / proxied setups.


## Release 0.1.0 (2026-06-25)

First public release of Quartermaster — a self-hosted MCP server that

serves versioned AI instruction kits to coding agents.



### Added
- [UI] Vue 3 + Vuetify web UI for kit management and MCP integration

  A single-page web UI for browsing/managing kits and setting up MCP integration.

- [MCP] V2 trait-based selector: list_available_traits, select_kits,
  explain_kit_candidate

  Kits are ranked against a project's traits (languages/frameworks/capabilities/contexts) with requires/excludes/priority.

- [MCP] Initial kit toolset: list_kits, get_kit_outline, get_kit,
  list_kit_versions, compare_kit_versions

  First public release of the kit MCP tools for loading versioned instruction kits on demand.


### Support
- [Ops] Keycloak-gated auth, REST admin API and embedded WebDAV
  authoring

  Auth terminates in the application (Keycloak JWTs), with a REST admin API and a WebDAV authoring endpoint. The kit catalog is supplied at runtime and never bundled.


