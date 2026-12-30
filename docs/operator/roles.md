# Roles

Quartermaster keeps no list of users and roles.
It reads the roles from the access token of your identity provider.
Connect the provider first: see [Authentication](authentication.md).

Who gets which kits is decided in the [spaces](../user/spaces.md), by the people
who manage them.
A role of the identity provider does one of these things:

| Role | Where you name it | What it allows |
| --- | --- | --- |
| User | `QM_SIGN_IN_ROLES` | Sign in |
| Admin | `QM_ADMIN_ROLE` | Manage what concerns all spaces |
| Creator | `QM_SPACE_CREATOR_ROLES` | Create spaces |
| Linked role | On the page of a space | Get the kits of this space, or manage it |

**Admins**

- list and revoke the app tokens of all users;
- link roles of the identity provider to a space that they manage;
- create any number of spaces, also with a short name that is reserved for a
  runner;
- appoint a manager for a space whose managers are gone;
- set up the [shared runners](sources.md).

Being an admin gives no access to a space, its kits or its people.

**Everybody with an account at the provider** can sign in, unless you set
`QM_SIGN_IN_ROLES`: see [Who can sign in](authentication.md#who-can-sign-in).

**Everybody who is signed in** can create up to 10 spaces, unless you set
`QM_SPACE_CREATOR_ROLES` or `QM_SPACES_PER_PERSON`.

**A linked role** is the way to give a space to a whole department: nobody has to
accept an invitation.
[Linked roles](../user/spaces.md#linked-roles) has the steps.

Agents cannot change anything, whatever roles their user has.

No role is necessary to write kits and prompts.
They are [files](../user/authoring-kits.md), and whoever can change these files
can change the kits.

## Settings

After a change, create the container again.

`QM_ADMIN_ROLE`
: Optional, default `ai-skill-admin`.
  Name of the admin role, exactly as the token lists it.

`QM_SIGN_IN_ROLES`
: Optional, default unset.
  Names of the roles that may sign in, separated by commas.

`QM_SPACE_CREATOR_ROLES`
: Optional, default unset.
  Names of the roles that may create spaces, separated by commas.

`QM_SPACES_PER_PERSON`
: Optional, default `10`.
  The number of spaces that one person can create.

`QM_ROLE_CLAIMS`
: Optional, default
  `realm_access.roles,resource_access.{audience}.roles,roles`.
  Where the token lists the roles.
  The default finds realm roles and client roles of Keycloak and app roles of
  Microsoft Entra.

`QM_ROLE_CLAIMS` takes claim paths, separated by commas, or a JSON array of
them.
The roles found at all paths are added together.

- A dot goes one level down: `realm_access.roles` is `roles` inside
  `realm_access`.
- A dot that belongs to a name is written `\.`, as in
  `https://example\.com/roles`.
- `{audience}` stands for the value of `QM_OIDC_AUDIENCE`.
- The claim must hold a list of names or one name.
  Anything else counts as no role.

## Create the roles in Keycloak

Realm roles are the simplest choice.
They apply to the whole realm.

1. *Realm roles → Create role*: enter `ai-skill-admin` as the name and save.
   Do the same for each role that you want to link to a space, for example
   `team-design`.
2. *Users → the user → Role mapping → Assign role*: select the roles and
   click *Assign*.
   To give a role to many people, assign it to a group instead: *Groups → the
   group → Role mapping*.
3. Check that the clients pass the roles on.
   For `quartermaster-web` and `quartermaster-cli`, open *Clients → the
   client → Client scopes → `<client-id>-dedicated` → Scope*.
   With *Full scope allowed* on, the token lists all roles of the user.
   With it off, assign the Quartermaster roles there: a role that is not
   listed is missing from the token.

Client roles belong to one client, so other applications do not see them
among the realm roles.
Quartermaster reads them only from the client whose id equals
`QM_OIDC_AUDIENCE`:

1. *Clients → Create client* with the id `quartermaster`, if there is none.
   Nobody signs in through it, so *Standard flow* can be off.
2. *Clients → quartermaster → Roles → Create role* for each role.
3. Assign them as above.
   The dialog of *Assign role* lists client roles separately from realm roles.

**Check:** open *Clients → quartermaster-web → Client scopes → Evaluate*,
select the user and open *Generated access token*.
`realm_access.roles`, or `resource_access.quartermaster.roles`, lists the
roles.

## Create the roles in Microsoft Entra ID

Use **app roles**, and create them in the **Quartermaster registration**, not in
the registration for MCP clients.
Only then does the access token for Quartermaster carry them.

1. *Entra ID → App registrations → Quartermaster → App roles → Create app role*:
   - *Display name*: any text, for example `Quartermaster admin`.
   - *Allowed member types*: *Users/Groups*.
     Choose *Both* if service accounts need the role too.
   - *Value*: `ai-skill-admin`.
     This is the name that the token carries.
   - *Do you want to enable this app role?*: checked.

   Do the same for each role that you want to link to a space.
2. *Entra ID → Enterprise apps → Quartermaster → Users and groups → Add
   user/group*: choose people or groups, then *Select a role*, and *Assign*.
3. For a service account, open its own registration: *API permissions → Add a
   permission → My APIs → Quartermaster → Application permissions*, check
   the role, then *Grant admin consent*.

:::{note}
Do not use the `groups` claim.
Entra leaves it out of the token for a user in more than 200 groups, and that
user would lose all roles.
You can still work with groups: assign the group to the app role.
:::

**Check:** sign in to the web UI again and follow
[Check what a user has](#check-what-a-user-has).

## Check what a user has

1. The user signs in to the web UI.
2. In the browser's developer tools, open the *Network* tab, reload the page
   and select the request `me`.

`GET /api/me` answers with the user and the rights:

```json
{
  "sub": "4f9c2d1e-7a0b-4c55-9d1e-2b6a8f3c0d17",
  "label": "anna",
  "admin": false,
  "may_create_spaces": true
}
```

The names of the roles are never part of an answer.

`admin` or `may_create_spaces` is `false`
: Cause: the role is not in the access token.
  Check: look at the token in the provider, as above.

It is `false`, but the token has the role
: Cause: its name or its claim differs from the settings.
  Check: compare the token with `QM_ADMIN_ROLE`, `QM_SPACE_CREATOR_ROLES` and
  `QM_ROLE_CLAIMS`.

A linked role does not give a space
: Cause: the role on the page of the space is written differently.
  Check: compare the token with *Linked roles* on the page of the space.

If you give a user a role, it counts after the next sign-in.

## When a role is taken away

A role counts for as long as a token carries it.

- **Access tokens** already issued keep the role until they expire.
- **Sessions of the web UI** get the current roles with each new access token,
  so a removed role ends when the present access token expires.
- **App tokens** have the roles that their owner had at the latest sign-in.
  They keep a removed role until the owner signs in again, or until they stop
  after `QM_APP_TOKEN_MAX_ABSENCE_DAYS` days without a sign-in (30 by
  default).

A sign-in is any use of the web UI, or a request of an agent that signs in through
the provider.

To end the access at once:

1. Take the role away at the identity provider, and end the user's sessions
   there.
2. As an admin, open *App tokens* in the web UI and revoke the user's tokens.

**Check:** the user signs in again, and `GET /api/me` shows the right you took
away as `false`.
For a linked role, the space is missing from the *Spaces* page.

## Test environments

With `QM_AUTH_DISABLED=true`, the one local user is an admin.
See
[Running without authentication](operations.md#running-without-authentication-trusted-environments-only).
