# Authentication

Users sign in to Quartermaster through your identity provider.
Quartermaster works with one OpenID Connect provider, for example Keycloak or
Microsoft Entra ID.
The provider must publish a discovery document and sign JWT access tokens with
RS256 or ES256.

There are two kinds of callers:

- **People** use the web UI.
  Quartermaster signs them in and gives the browser a session cookie.
  The tokens of the provider stay on the server.
- **Agents** send a token with every request: an access token of the provider,
  or an [app token](#app-tokens) that a user created.

An agent acts as its user and sees the same kits.
It cannot change anything, and it is never an admin, whatever roles its user
has.

Which kits a user gets depends on the [spaces](../user/spaces.md) that they
are in.
Roles in the token decide who can sign in, who is an admin and who can create
spaces.
See [Roles](roles.md).

(who-can-sign-in)=
## Who can sign in

:::{warning}
**By default, everybody who has an account at the provider can sign in**, with the
web UI and with agents.
They can then create spaces and read the kits that are for everybody.
This includes strangers if people can create their own account at the provider,
or sign in there with an account of another one, for example Google.
In Keycloak, look at *Realm settings → Login → User registration* and at
*Identity providers*.
:::

`QM_SIGN_IN_ROLES` lets only people with certain roles in:

```bash
QM_SIGN_IN_ROLES=quartermaster-user
```

1. Create the role at the provider, and give it to the people who may use
   Quartermaster: see [Roles](roles.md#create-the-roles-in-keycloak).
   Do this before you change the setting, because it locks everybody else out.
2. Do not use a role that new accounts get by themselves.
   In Keycloak, these are the roles in *Realm settings → User registration →
   Default roles*, and `default-roles-<realm>` itself.
   *Default groups* on the same page and the *Mappers* of an identity provider can
   give roles to new accounts as well.
3. Set `QM_SIGN_IN_ROLES` and create the container again.

One of the roles is enough, and admins always get in.
The setting also counts for agents, for app tokens and for service accounts:
give the role to them too.
If somebody loses the role, the server notices it when it next gets a token of
this person from the provider.
Their app tokens stop at the same moment, or when the person has not signed in
for `QM_APP_TOKEN_MAX_ABSENCE_DAYS` days.
To stop an app token at once, revoke it.

**Check:** a user without the role gets an error page after the sign-in, and
the log has `Sign-in failed` with the reason `no required role`.

## Settings

You need these settings to connect a provider:

- `QM_OIDC_ISSUER`: the issuer URL of the provider.
  Copy it exactly from `issuer` in the discovery document
  (`<issuer>/.well-known/openid-configuration`).
- `QM_OIDC_AUDIENCE`: a value that the `aud` claim of every access token must
  contain.
- `QM_OIDC_CLIENT_ID` and `QM_OIDC_CLIENT_SECRET`: the client that Quartermaster
  signs the users of the web UI in with.
- `QM_ENCRYPTION_KEY`: the key that encrypts the sessions in the database.
  Create it once and keep it secret:

  ```bash
  openssl rand -base64 32 | tr '+/' '-_'
  ```

- `QM_MCP_CLIENT_ID`: the public client id for MCP clients.
  The *Connect* page puts it into its setup snippets.
- `QM_OIDC_USER_ID_CLAIM`, `QM_OIDC_SCOPE` and `QM_OAUTH_SCOPES`: Microsoft
  Entra ID needs other values than the defaults.

The provider needs two clients:

| Client | Kind | Used by |
| --- | --- | --- |
| Web UI | Confidential, with a secret | The Quartermaster server |
| MCP | Public, without a secret | The agents of the users |

[Configuration](configuration.md#sign-in) describes all settings for the
sign-in.
The settings for roles are in [Roles](roles.md#settings).

:::{warning}
Choose `QM_OIDC_USER_ID_CLAIM` before the first users sign in.
Quartermaster recognises a user by this claim and the issuer URL.
If one of them changes, everybody is a new user and loses their spaces and app
tokens.
:::

If the provider is not reachable:

- `GET /healthz` reports `degraded`;
- nobody can sign in, and the server answers 503 to access tokens that it cannot
  check;
- sessions in the web UI work until their access token expires, then the server
  answers 503.
  Nobody is signed out;
- app tokens continue to work;
- the server starts, and people can sign in when the provider is back.

## Sessions in the web UI

The browser has one cookie, `__Host-quartermaster-session`.
Scripts cannot read it, and the browser sends it only to Quartermaster.
Browsers accept this cookie only over HTTPS, or on `localhost`.

A session ends when one of these things happens:

- The user does nothing for `QM_SESSION_IDLE_MINUTES` minutes (8 hours by
  default).
- `QM_SESSION_MAX_HOURS` hours have passed since the sign-in (24 by default).
- The provider refuses to renew the access token, for example because the account
  is locked.
- The user signs out.
  This also ends the session at the provider.

The server renews the access token by itself.
For this, the provider must allow the scope `offline_access`.
Without it, a session ends with its first access token.

A new `QM_ENCRYPTION_KEY` signs everybody out.
App tokens keep working.

## Keycloak

The examples use the realm `company` on `auth.example.com` and
`https://qm.example.com` as Quartermaster's address.

1. **Audience.** *Client scopes → Create client scope*: name `quartermaster`,
   type *Default*.
   In this scope, open *Mappers → Configure a new mapper → Audience*.
   Set *Included Custom Audience* to `quartermaster` and switch *Add to access
   token* on.
2. **Web UI client.** *Clients → Create client*: id `quartermaster-web`,
   *Client authentication* on, *Standard flow* on.
   - *Valid redirect URIs*: `https://qm.example.com/auth/callback`
   - *Valid post logout redirect URIs*: `https://qm.example.com/`
   - *Credentials*: copy the client secret.
3. **MCP client.** Create a second client with the id `quartermaster-cli`,
   *Client authentication* off and *Standard flow* on.
   Use the redirect URIs of the clients that you support (see
   [MCP clients](#mcp-clients)).
4. In every client that calls Quartermaster, check that *Client scopes* lists
   `quartermaster` as *Default*.
   If a client is older than the scope, add the scope by hand.

```bash
QM_OIDC_ISSUER=https://auth.example.com/realms/company
QM_OIDC_AUDIENCE=quartermaster
QM_OIDC_CLIENT_ID=quartermaster-web
QM_OIDC_CLIENT_SECRET=<client-secret>
QM_ENCRYPTION_KEY=<encryption-key>
QM_MCP_CLIENT_ID=quartermaster-cli
```

A session in Quartermaster never lasts longer than the session at Keycloak.
*Realm settings → Sessions* has its limits.

**Check:** open *Clients → quartermaster-web → Client scopes → Evaluate*,
select a user and open *Generated access token*.
`aud` contains `quartermaster`.

**Next:** [create the roles](roles.md#create-the-roles-in-keycloak). Without
the admin role nobody can link roles to spaces or set up shared runners.

## Microsoft Entra ID

:::{note}
This section follows Microsoft's documentation. The server is tested with
tokens and metadata of this format, but not with a real tenant.
:::

1. **Quartermaster registration.** *App registrations → New registration*: name
   `Quartermaster`, single tenant.
   It is the API and the client of the web UI.
   - *Expose an API*: set the Application ID URI (`api://<client-id>`) and add a
     scope named `access`.
   - *Manifest*: set `requestedAccessTokenVersion` to `2`.
     Without it, Entra issues v1.0 tokens, and their issuer does not match.
   - *Authentication → Add a platform → Web*:
     `https://qm.example.com/auth/callback`.
   - *Certificates & secrets → New client secret*: copy its value.
2. **MCP registration.** *New registration*: name `Quartermaster agents`, single
   tenant.
   - *Authentication → Add a platform → Mobile and desktop applications*: the
     redirect URIs of the MCP clients you support (see
     [MCP clients](#mcp-clients)). Entra ignores the port of `localhost`
     URIs. `http://127.0.0.1` URIs can only be added in the manifest.
3. Back in the Quartermaster registration, *Expose an API → Add a client
   application*: authorize the MCP registration for the `access` scope.
   Then Entra does not ask the users for consent.
4. **Assignment.** In *Enterprise applications → Quartermaster →
   Properties*, set *Assignment required* to *Yes* and assign the users or
   groups who may use Quartermaster.
   Without it, any application in your tenant can get a token for the API.

```bash
QM_OIDC_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0
QM_OIDC_AUDIENCE=<client-id>
QM_OIDC_CLIENT_ID=<client-id>
QM_OIDC_CLIENT_SECRET=<client-secret>
QM_OIDC_USER_ID_CLAIM=oid
QM_OIDC_SCOPE="openid profile email offline_access api://<client-id>/access"
QM_OAUTH_SCOPES="openid profile offline_access api://<client-id>/access"
QM_ENCRYPTION_KEY=<encryption-key>
QM_MCP_CLIENT_ID=<mcp-client-id>
```

- `<client-id>` belongs to the Quartermaster registration, and `<mcp-client-id>`
  to the MCP registration.
- Do not use a third registration for the web UI.
  Entra gives a user another `sub` in each registration, and the server refuses
  a sign-in with two different ones.
- A client secret of Entra expires.
  Nobody can sign in to the web UI after that, so replace it in time.
- Use the tenant id, not `common` or `organizations`.
  Their issuer is a template that matches no token.
- `oid` identifies a user in all applications of the tenant.
  The `sub` of Entra is different for each application.
- `oid` needs the `profile` scope.

**Check:** sign in to the web UI.
The menu at the top right shows your name.

**Next:** [create the roles](roles.md#create-the-roles-in-microsoft-entra-id).
Without the admin role nobody can link roles to spaces or set up shared runners.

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
  URI of the Quartermaster registration (*Expose an API*).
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
It gets kits only if a role that it has is
[linked to a space](roles.md), because it cannot accept an invitation.

```bash
QUARTERMASTER_TOKEN=$(curl -fsS "$TOKEN_ENDPOINT" \
  -d grant_type=client_credentials \
  -d client_id="$CLIENT_ID" \
  --data-urlencode client_secret="$CLIENT_SECRET" \
  | jq -r .access_token)
```

`TOKEN_ENDPOINT` is the `token_endpoint` of the discovery document. With Entra,
add `-d scope=api://<client-id>/.default`.

(app-tokens)=
## App tokens

App tokens are for clients that cannot sign in through the provider:
Prometheus and some MCP clients.
Users create them in the web UI under *Connect → App tokens*, one for each
client.
A token acts as its owner and sees the kits that the owner had at the latest
sign-in.
Like every agent, it cannot change anything.

- The token stops if its owner does not sign in for
  `QM_APP_TOKEN_MAX_ABSENCE_DAYS` days.
  Every use of the web UI and every request with an access token of the identity
  provider is a sign-in.
  A request with the app token is not.
- When the owner signs in again, the token works again.
- Admins see and revoke the tokens of all users in the web UI under *App
  tokens*.
  A revoked token stops at once.

If you take a role away, the tokens of the owner keep it for some time.
See [When a role is taken away](roles.md#when-a-role-is-taken-away).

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
3. In each space where the person was a manager, let another manager remove the
   person, and delete the runners whose token the person may know.
   The token of a runner belongs to the space, so it works until somebody deletes
   the runner.

The session in the web UI and access tokens of agents work until the access token
expires.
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
All users would have the same identity, the same spaces and the same kits.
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
  -d scope="api://<client-id>/access" \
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
