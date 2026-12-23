# Authentication

Quartermaster accepts access tokens from one OpenID Connect provider:
Keycloak, Microsoft Entra ID, or any other that publishes a discovery document
and signs JWT access tokens with RS256 or ES256. Every user who can obtain a
token for Quartermaster can read the company-wide kits.
Who may change kits, and who sees the kits of a team, depends on roles in the
token: see [Roles and teams](teams.md).

## Settings

| Variable | Required | Purpose |
| --- | --- | --- |
| `QM_OIDC_ISSUER` | Yes | The provider's issuer URL, character for character as the `issuer` in its discovery document (`<issuer>/.well-known/openid-configuration`). |
| `QM_OIDC_AUDIENCE` | Yes | A value that the `aud` claim of every access token must contain. It keeps out tokens issued for other applications. |
| `QM_OIDC_USER_ID_CLAIM` | No | The claim that identifies a user for good. Default `sub`; use `oid` for Entra. |
| `QM_OAUTH_SCOPES` | No | Space-separated scopes the web UI and MCP clients request. Default `openid profile email`. |
| `QM_WEBUI_OIDC_CLIENT_ID` | No | Public client id of the web UI. Default `quartermaster-webui`. |
| `QM_MCP_CLIENT_ID` | No | Public client id for MCP clients. The *Connect* page puts it into its setup snippets. |
| `QM_APP_TOKEN_MAX_ABSENCE_DAYS` | No | Days without a login after which a user's app tokens stop working. Default `30`. |

The settings for roles are in [Roles and teams](teams.md#settings).

:::{warning}
Choose the user id claim before the first users sign in. Private kits,
private prompts and app tokens belong to its value: changing it later detaches
users from what they own.
:::

While the provider is unreachable, `GET /healthz` reports `degraded` and tokens
that cannot be checked are rejected. App tokens keep working. The server starts
without the provider and recovers on its own.

## Keycloak

The examples use the realm `company` on `auth.example.com` and
`https://qm.example.com` as Quartermaster's address.

1. **Audience.** *Client scopes → Create client scope*: name `quartermaster`,
   type *Default*. In the new scope, *Mappers → Configure a new mapper →
   Audience*: set *Included Custom Audience* to `quartermaster` and *Add to
   access token* on.
2. **Web UI client.** *Clients → Create client*: id `quartermaster-webui`,
   *Client authentication* off, *Standard flow* on. *Valid redirect URIs*
   `https://qm.example.com/auth/callback`, *Valid post logout redirect URIs*
   `https://qm.example.com/`, *Web origins* `https://qm.example.com`.
3. **MCP client.** The same with id `quartermaster-cli` and the redirect URIs
   of the clients you support (see [MCP clients](#mcp-clients)).
4. In every client that calls Quartermaster, check that *Client scopes* lists
   `quartermaster` as *Default*. Clients created before the scope need it
   added by hand.

```bash
QM_OIDC_ISSUER=https://auth.example.com/realms/company
QM_OIDC_AUDIENCE=quartermaster
QM_MCP_CLIENT_ID=quartermaster-cli
```

**Check:** *Clients → quartermaster-webui → Client scopes → Evaluate*, pick a
user and open *Generated access token*. `aud` contains `quartermaster`.

**Next:** [create the roles](teams.md#create-the-roles-in-keycloak). Without
the admin role nobody can change the company-wide kits.

## Microsoft Entra ID

:::{note}
This section follows Microsoft's documentation. The server is tested with
tokens and metadata of this shape, but not against a real tenant.
:::

1. **API registration.** *App registrations → New registration*: name
   `Quartermaster API`, single tenant.
   - *Expose an API*: set the Application ID URI (`api://<api-client-id>`) and
     add a scope named `access`.
   - *Manifest*: set `requestedAccessTokenVersion` to `2`. Without it, Entra
     issues v1.0 tokens, whose issuer does not match.
2. **Client registration.** *New registration*: name `Quartermaster clients`,
   single tenant.
   - *Authentication → Add a platform → Single-page application*:
     `https://qm.example.com/auth/callback`.
   - *Authentication → Add a platform → Mobile and desktop applications*: the
     redirect URIs of the MCP clients you support (see
     [MCP clients](#mcp-clients)). Entra ignores the port of `localhost`
     URIs. `http://127.0.0.1` URIs can only be added in the manifest.
3. Back in the API registration, *Expose an API → Add a client application*:
   authorise the client registration for the `access` scope, so users are not
   asked for consent.
4. **Assignment.** In *Enterprise applications → Quartermaster API →
   Properties*, set *Assignment required* to *Yes* and assign the users or
   groups who may use Quartermaster. Without it, any application in your
   tenant can obtain a token for the API.

```bash
QM_OIDC_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0
QM_OIDC_AUDIENCE=<api-client-id>
QM_OIDC_USER_ID_CLAIM=oid
QM_OAUTH_SCOPES="openid profile offline_access api://<api-client-id>/access"
QM_WEBUI_OIDC_CLIENT_ID=<client-registration-id>
QM_MCP_CLIENT_ID=<client-registration-id>
```

Use the tenant id, not `common` or `organizations`: their issuer is a template
that matches no token. `oid` identifies a user across all applications of the
tenant, while Entra's `sub` differs for each application. `oid` needs the
`profile` scope.

**Check:** sign in to the web UI. `GET /api/me` shows the user's object id
from the Entra admin centre (see
[Check what a user has](teams.md#check-what-a-user-has)).

**Next:** [create the roles](teams.md#create-the-roles-in-microsoft-entra-id).
Without the admin role nobody can change the company-wide kits.

(mcp-clients)=
## MCP clients

MCP clients sign users in with the OAuth authorization code flow and a public
client id. They find the provider through Quartermaster's well-known documents.
Entra does not let clients register themselves, and Keycloak does so only if
you allow it, so create one client for them and set `QM_MCP_CLIENT_ID`. Register
these redirect URIs:

| Client | Redirect URI |
| --- | --- |
| Claude Code | `http://localhost:8080/callback` |
| VS Code | `http://127.0.0.1:33418/` and `https://vscode.dev/redirect` |
| opencode | `http://127.0.0.1:19876/mcp/oauth/callback` |
| Claude chat | `https://claude.ai/api/mcp/auth_callback` |

Claude chat means Claude in the browser, in the desktop app and on the phone.
Its connectors run in Anthropic's cloud:

- Quartermaster **and** the identity provider must be reachable from there.
  Anthropic publishes the
  [addresses](https://platform.claude.com/docs/en/api/ip-addresses).
- Users enter the client id in the advanced settings of the connector and
  leave the secret empty.
  To change it later, they remove the connector and add it again.
- With Entra, also add `https://qm.example.com/kits/mcp` as an Application ID
  URI of the API registration (*Expose an API*).
  Otherwise Entra refuses the token with `AADSTS9010010`.

VS Code can also use its built-in Microsoft sign-in with Entra. For that,
authorise its client id `aebc6443-996d-45c2-90f0-388ff96faa56` in step 3 above.

:::{important}
**With Entra, test each MCP client against your tenant first.** Two points are
not settled by Microsoft's documentation:

- MCP clients send the OAuth `resource` parameter. Entra documents an error
  for it (`AADSTS901002`). Whether it accepts the parameter alongside a
  matching scope is unconfirmed.
- Entra's discovery document does not announce PKCE support, which a strict
  client may require.

A client that cannot sign in can use an app token instead (web UI,
*Connect → App tokens*).
:::

(clients-without-a-browser)=
## Clients without a browser

A service account gets a token with the client credentials grant. Create a
confidential client per use, so you can revoke each one alone. It acts under
its own identity, not a person's. It gets roles like a person:
assign them to the client's service account (Keycloak) or grant it the app role
(Entra).

```bash
QUARTERMASTER_TOKEN=$(curl -fsS "$TOKEN_ENDPOINT" \
  -d grant_type=client_credentials \
  -d client_id="$CLIENT_ID" \
  --data-urlencode client_secret="$CLIENT_SECRET" \
  | jq -r .access_token)
```

`TOKEN_ENDPOINT` is the `token_endpoint` of the discovery document. With Entra,
add `-d scope=api://<api-client-id>/.default`.

Clients that can only send fixed headers use `X-Client-Id` and
`X-Client-Secret`, after you set `QM_COPILOT_AUTH_ENABLED=true`. Quartermaster
then requests the token itself, so the client's tokens need the audience like
any other. With Entra, also set
`QM_COPILOT_AUTH_SCOPE=api://<api-client-id>/.default`.

(app-tokens)=
## App tokens

Users create app tokens in the web UI (*Connect → App tokens*) for clients that
cannot sign in through the provider: WebDAV mounts, metrics scrapers and some MCP clients. A token acts
as its owner, with the roles the owner had at the latest sign-in:

- It is rejected once its owner has not signed in for
  `QM_APP_TOKEN_MAX_ABSENCE_DAYS` days. Any request with a valid token of the
  identity provider counts as signing in; using the app token does not.
- When the owner signs in again, the token works again.
- Admins list and revoke the tokens of all users in the web UI under *App
  tokens*. Revoking takes effect at once.

A role that you take away stays in the owner's tokens for a while: see
[When a role is taken away](teams.md#when-a-role-is-taken-away).

A metrics scraper stops when the owner of its token does not sign in. To avoid
that, restrict `/metrics` at the network and set `QM_METRICS_ALLOW_ANONYMOUS=true`.

(ending-access)=
## Ending someone's access

1. Disable the account at the identity provider and end its sessions.
   - **Keycloak:** *Users → the user*: switch *Enabled* off, then *Sessions →
     Logout all sessions*.
     Also revoke offline tokens under *Consents*: they work again if the
     account is re-enabled.
   - **Entra:** *Users → the user → Account status → Edit*: clear *Account
     enabled*. Then *Overview → Revoke sessions*. Both are needed.
2. Revoke the person's app tokens in Quartermaster (*App tokens*, as
   an admin).
   Without this they stop on their own after the absence period.

Access tokens already issued stay valid until they expire: 60 to 90
minutes by default with Entra, the realm's *Access Token Lifespan* with
Keycloak.

(shared-agent-platform)=
## Shared agent platforms

A platform on which many people run agents should call Quartermaster as the
person responsible, never as itself. Access then follows the person: what they
may see, the agent may see, and when their account ends, so does the agent's
access.

:::{warning}
Don't use one service token for everyone. Every user would get the same
identity, with the same private kits and the same roles.
:::

### Chat: exchange the user's token

The platform already has a token of the person chatting. It exchanges that token
for a Quartermaster token and sends it on that person's requests. Keep each
person's connection and state separate: do not share an MCP client between
people.

**Keycloak** (token exchange). Switch on *Standard token exchange* in the
platform's confidential client and give it the `quartermaster` client scope. The
user's token must have the platform's client id in `aud`.

```bash
curl -fsS "$TOKEN_ENDPOINT" \
  -d grant_type=urn:ietf:params:oauth:grant-type:token-exchange \
  -d subject_token_type=urn:ietf:params:oauth:token-type:access_token \
  -d subject_token="$USER_TOKEN" \
  -d client_id="$PLATFORM_CLIENT_ID" \
  --data-urlencode client_secret="$PLATFORM_CLIENT_SECRET"
```

**Entra** (on-behalf-of). Authorise the platform's registration for the `access`
scope of the Quartermaster API. The user's token must be issued for the
platform's own API.

```bash
curl -fsS "$TOKEN_ENDPOINT" \
  -d grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer \
  -d requested_token_use=on_behalf_of \
  -d assertion="$USER_TOKEN" \
  -d scope="api://<api-client-id>/access" \
  -d client_id="$PLATFORM_CLIENT_ID" \
  --data-urlencode client_secret="$PLATFORM_CLIENT_SECRET"
```

The Keycloak request is tested with Keycloak 26.8. The Entra request follows
Microsoft's documentation and has not been run against a real tenant, so try it
before you build on it.

### Scheduled jobs: keep the owner's refresh token

When someone creates a job, the platform requests the `offline_access` scope and
stores that person's refresh token, encrypted. Each run uses it to get a fresh
token. Once the account is disabled, the provider refuses the refresh and the
job loses its access. With Entra, also revoke the sessions (see
[Ending someone's access](#ending-access)).

If the platform cannot store refresh tokens, the job's owner can create an
[app token](#app-tokens) for it. It stops when the owner no longer signs in.
