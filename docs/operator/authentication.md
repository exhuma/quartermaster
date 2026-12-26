# Authentication

Users sign in to Quartermaster through your identity provider.
Quartermaster accepts access tokens from one OpenID Connect provider, for
example Keycloak or Microsoft Entra ID.
The provider must publish a discovery document and sign JWT access tokens with
RS256 or ES256.

Every user who can get a token for Quartermaster can read the company-wide
kits.
Roles in the token decide who may change kits, and who sees the kits of a team.
See [Roles and teams](teams.md).

## Settings

You need these settings to connect a provider:

- `QM_OIDC_ISSUER`: the issuer URL of the provider.
  Copy it exactly from `issuer` in the discovery document
  (`<issuer>/.well-known/openid-configuration`).
- `QM_OIDC_AUDIENCE`: a value that the `aud` claim of every access token must
  contain.
- `QM_MCP_CLIENT_ID`: the public client id for MCP clients.
  The *Connect* page puts it into its setup snippets.
- `QM_OIDC_USER_ID_CLAIM`, `QM_OAUTH_SCOPES` and `QM_WEBUI_OIDC_CLIENT_ID`:
  Microsoft Entra ID needs other values than the defaults.

[Configuration](configuration.md#sign-in) describes all settings for the
sign-in.
The settings for roles are in [Roles and teams](teams.md#settings).

:::{warning}
Choose `QM_OIDC_USER_ID_CLAIM` before the first users sign in.
Private kits, private prompts and app tokens belong to its value.
If you change it later, users lose access to what they own.
:::

If the provider is not reachable:

- `GET /healthz` reports `degraded`;
- the server refuses access tokens that it cannot check;
- app tokens continue to work;
- the server starts, and accepts access tokens when the provider is back.

## Keycloak

The examples use the realm `company` on `auth.example.com` and
`https://qm.example.com` as Quartermaster's address.

1. **Audience.** *Client scopes → Create client scope*: name `quartermaster`,
   type *Default*.
   In this scope, open *Mappers → Configure a new mapper → Audience*.
   Set *Included Custom Audience* to `quartermaster` and switch *Add to access
   token* on.
2. **Web UI client.** *Clients → Create client*: id `quartermaster-webui`,
   *Client authentication* off, *Standard flow* on.
   - *Valid redirect URIs*: `https://qm.example.com/auth/callback`
   - *Valid post logout redirect URIs*: `https://qm.example.com/`
   - *Web origins*: `https://qm.example.com`
3. **MCP client.** Create a second client in the same way with the id
   `quartermaster-cli`.
   Use the redirect URIs of the clients that you support (see
   [MCP clients](#mcp-clients)).
4. In every client that calls Quartermaster, check that *Client scopes* lists
   `quartermaster` as *Default*.
   If a client is older than the scope, add the scope by hand.

```bash
QM_OIDC_ISSUER=https://auth.example.com/realms/company
QM_OIDC_AUDIENCE=quartermaster
QM_MCP_CLIENT_ID=quartermaster-cli
```

**Check:** open *Clients → quartermaster-webui → Client scopes → Evaluate*,
select a user and open *Generated access token*.
`aud` contains `quartermaster`.

**Next:** [create the roles](teams.md#create-the-roles-in-keycloak). Without
the admin role nobody can change the company-wide kits.

## Microsoft Entra ID

:::{note}
This section follows Microsoft's documentation. The server is tested with
tokens and metadata of this format, but not with a real tenant.
:::

1. **API registration.** *App registrations → New registration*: name
   `Quartermaster API`, single tenant.
   - *Expose an API*: set the Application ID URI (`api://<api-client-id>`) and
     add a scope named `access`.
   - *Manifest*: set `requestedAccessTokenVersion` to `2`.
     Without it, Entra issues v1.0 tokens, and their issuer does not match.
2. **Client registration.** *New registration*: name `Quartermaster clients`,
   single tenant.
   - *Authentication → Add a platform → Single-page application*:
     `https://qm.example.com/auth/callback`.
   - *Authentication → Add a platform → Mobile and desktop applications*: the
     redirect URIs of the MCP clients you support (see
     [MCP clients](#mcp-clients)). Entra ignores the port of `localhost`
     URIs. `http://127.0.0.1` URIs can only be added in the manifest.
3. Back in the API registration, *Expose an API → Add a client application*:
   authorize the client registration for the `access` scope.
   Then Entra does not ask the users for consent.
4. **Assignment.** In *Enterprise applications → Quartermaster API →
   Properties*, set *Assignment required* to *Yes* and assign the users or
   groups who may use Quartermaster.
   Without it, any application in your tenant can get a token for the API.

```bash
QM_OIDC_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0
QM_OIDC_AUDIENCE=<api-client-id>
QM_OIDC_USER_ID_CLAIM=oid
QM_OAUTH_SCOPES="openid profile offline_access api://<api-client-id>/access"
QM_WEBUI_OIDC_CLIENT_ID=<client-registration-id>
QM_MCP_CLIENT_ID=<client-registration-id>
```

- Use the tenant id, not `common` or `organizations`.
  Their issuer is a template that matches no token.
- `oid` identifies a user in all applications of the tenant.
  The `sub` of Entra is different for each application.
- `oid` needs the `profile` scope.

**Check:** sign in to the web UI. `GET /api/me` shows the user's object id
from the Entra admin centre (see
[Check what a user has](teams.md#check-what-a-user-has)).

**Next:** [create the roles](teams.md#create-the-roles-in-microsoft-entra-id).
Without the admin role nobody can change the company-wide kits.

(mcp-clients)=
## MCP clients

MCP clients sign users in with the OAuth authorization code flow and a public
client id.
They find the provider through the discovery documents of Quartermaster.
Entra does not let clients register themselves, and Keycloak does so only if
you allow it.
Create one client for them and set `QM_MCP_CLIENT_ID`.
Register these redirect URIs:

| Client | Redirect URI |
| --- | --- |
| Claude Code | `http://localhost:8080/callback` |
| VS Code | `http://127.0.0.1:33418/` and `https://vscode.dev/redirect` |
| opencode | `http://127.0.0.1:19876/mcp/oauth/callback` |
| Claude chat | `https://claude.ai/api/mcp/auth_callback` |

Claude chat means Claude in the browser, in the desktop app and on the phone.
Its connectors run in the cloud of Anthropic:

- Quartermaster **and** the identity provider must be reachable from there.
  Anthropic publishes the
  [addresses](https://platform.claude.com/docs/en/api/ip-addresses).
- Users enter the client id in the advanced settings of the connector and
  leave the secret empty.
  To change it later, they remove the connector and add it again.
- With Entra, also add `https://qm.example.com/kits/mcp` as an Application ID
  URI of the API registration (*Expose an API*).
  Otherwise Entra refuses the token with `AADSTS9010010`.

VS Code can also use its built-in Microsoft sign-in with Entra.
For that, authorize its client id `aebc6443-996d-45c2-90f0-388ff96faa56` in
step 3 above.

:::{important}
**With Entra, test each MCP client with your tenant first.**
The documentation of Microsoft leaves two questions open:

- MCP clients send the OAuth parameter `resource`.
  Entra documents an error for it (`AADSTS901002`).
  It is not clear if Entra accepts the parameter together with a matching
  scope.
- The discovery document of Entra does not announce PKCE.
  A strict client can require it.

A client that cannot sign in can use an app token instead (web UI,
*Connect → App tokens*).
:::

(clients-without-a-browser)=
## Clients without a browser

A service account gets a token with the client credentials grant.
Create one confidential client for each use.
Then you can revoke each one alone.
The client has its own identity and its own roles.
In Keycloak, assign the roles to the service account of the client.
In Entra, grant it the app role.

```bash
QUARTERMASTER_TOKEN=$(curl -fsS "$TOKEN_ENDPOINT" \
  -d grant_type=client_credentials \
  -d client_id="$CLIENT_ID" \
  --data-urlencode client_secret="$CLIENT_SECRET" \
  | jq -r .access_token)
```

`TOKEN_ENDPOINT` is the `token_endpoint` of the discovery document. With Entra,
add `-d scope=api://<api-client-id>/.default`.

Some clients can only send fixed headers.
Set `QM_COPILOT_AUTH_ENABLED=true` for them.
They then send `X-Client-Id` and `X-Client-Secret`, and Quartermaster requests
the token itself.
The token needs the audience like any other token.
With Entra, also set `QM_COPILOT_AUTH_SCOPE=api://<api-client-id>/.default`.

(app-tokens)=
## App tokens

App tokens are for clients that cannot sign in through the provider: WebDAV
drives, Prometheus and some MCP clients.
Users create them in the web UI under *Connect → App tokens*.
A token acts as its owner, with the roles that the owner had at the latest
sign-in.

- The token stops if its owner does not sign in for
  `QM_APP_TOKEN_MAX_ABSENCE_DAYS` days.
  Every request with an access token of the identity provider is a sign-in.
  A request with the app token is not.
- When the owner signs in again, the token works again.
- Admins see and revoke the tokens of all users in the web UI under *App
  tokens*.
  A revoked token stops at once.

If you take a role away, the tokens of the owner keep it for some time.
See [When a role is taken away](teams.md#when-a-role-is-taken-away).

Prometheus gets no metrics if the owner of its token does not sign in.
To prevent this, block `/metrics` at the proxy for all other clients and set
`QM_METRICS_ALLOW_ANONYMOUS=true`.

(ending-access)=
## Ending someone's access

1. Disable the account at the identity provider and end its sessions.
   - **Keycloak:** *Users → the user*: switch *Enabled* off, then *Sessions →
     Logout all sessions*.
     Also revoke offline tokens under *Consents*.
     Otherwise they work again if you enable the account again.
   - **Entra:** *Users → the user → Account status → Edit*: clear *Account
     enabled*.
     Then select *Overview → Revoke sessions*.
     Both steps are necessary.
2. As an admin, revoke the app tokens of the person in Quartermaster under *App
   tokens*.
   Without this step, they stop after `QM_APP_TOKEN_MAX_ABSENCE_DAYS` days.

An access token stays valid until it expires.
With Entra, this takes 60 to 90 minutes by default.
With Keycloak, *Access Token Lifespan* of the realm sets the time.

(shared-agent-platform)=
## Shared agent platforms

On some platforms, many people run agents.
Such a platform must call Quartermaster as the person who uses the agent, not as
itself.
Then the agent sees what the person may see.
When the account of the person ends, the access of the agent ends too.

:::{warning}
Do not use one service token for all users.
All users would have the same identity, the same private kits and the same
roles.
:::

### Chat: exchange the user's token

The platform already has a token of the user.
It exchanges this token for a Quartermaster token, and sends that token with
the requests of the user.
Use a separate MCP client for each user.

**Keycloak** (token exchange).
Switch on *Standard token exchange* in the confidential client of the platform.
Give this client the `quartermaster` client scope.
The token of the user must have the client id of the platform in `aud`.

```bash
curl -fsS "$TOKEN_ENDPOINT" \
  -d grant_type=urn:ietf:params:oauth:grant-type:token-exchange \
  -d subject_token_type=urn:ietf:params:oauth:token-type:access_token \
  -d subject_token="$USER_TOKEN" \
  -d client_id="$PLATFORM_CLIENT_ID" \
  --data-urlencode client_secret="$PLATFORM_CLIENT_SECRET"
```

**Entra** (on-behalf-of).
Authorize the registration of the platform for the `access` scope of the
Quartermaster API.
The token of the user must be for the API of the platform.

```bash
curl -fsS "$TOKEN_ENDPOINT" \
  -d grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer \
  -d requested_token_use=on_behalf_of \
  -d assertion="$USER_TOKEN" \
  -d scope="api://<api-client-id>/access" \
  -d client_id="$PLATFORM_CLIENT_ID" \
  --data-urlencode client_secret="$PLATFORM_CLIENT_SECRET"
```

The Keycloak request is tested with Keycloak 26.8.
The Entra request follows the documentation of Microsoft and is not tested with
a real tenant.
Test it before you use it.

### Scheduled jobs: keep the owner's refresh token

When a user creates a job, the platform requests the `offline_access` scope.
It stores the refresh token of this user, encrypted.
Each run uses it to get an access token.
If you disable the account, the provider refuses the refresh and the job has no
access.
With Entra, also revoke the sessions (see
[Ending someone's access](#ending-access)).

If the platform cannot store refresh tokens, the owner of the job can create an
[app token](#app-tokens) for it.
The token stops if the owner does not sign in.
