# Roles and teams

This page is for operators who decide who sees which kits, and who chooses the
kits that agents always get.
Quartermaster keeps no list of users and roles.
It reads the roles from the access token of your identity provider.
Connect the provider first: see [Authentication](authentication.md).

## The roles

| Role | Setting | What it allows |
| --- | --- | --- |
| Admin | `QM_ADMIN_ROLE` | Choose the kits that are mandatory for everybody |
| Editor | `QM_EDITOR_ROLE` | Choose the mandatory kits, offers and subscriptions of the user's teams |
| Team role | `role` in the layers file | See the kits of that team |

- **Admin** also lists and revokes the app tokens of all users.
  The role gives no view of the teams: an admin sees a team's kits only with
  that team's role.
- **Editor** alone allows nothing.
  A person changes the lists of a team with both the editor role and the team
  role.
- **Without a role**, a signed-in user reads the company-wide kits.

If nobody has the admin role, nobody can change the company-wide list in the web
UI.
You can always edit [`catalog.toml`](#mandatory-kits-offers-and-domains).

No role is necessary to write kits and prompts.
They are [files](../user/authoring-kits.md), and whoever can change these files
can change the kits.

## Settings

After a change, create the container again.

`QM_ADMIN_ROLE`
: Optional, default `ai-skill-admin`.
  Name of the admin role, exactly as the token lists it.

`QM_EDITOR_ROLE`
: Optional, default `ai-skill-editor`.
  Name of the editor role, exactly as the token lists it.

`QM_ROLE_CLAIMS`
: Optional, default
  `realm_access.roles,resource_access.{audience}.roles,roles`.
  Where the token lists the roles.
  The default finds realm roles and client roles of Keycloak and app roles of
  Microsoft Entra.

`QM_KIT_LAYERS_FILE`
: Optional, default unset.
  The file that declares the teams.
  See [Declare a team](#declare-a-team).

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
   Do the same for `ai-skill-editor` and for one role per team, for example
   `team-design`.
2. *Users → the user → Role mapping → Assign role*: select the roles and
   click *Assign*.
   To give a role to many people, assign it to a group instead: *Groups → the
   group → Role mapping*.
3. Check that the clients pass the roles on.
   For `quartermaster-webui` and `quartermaster-cli`, open *Clients → the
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

**Check:** open *Clients → quartermaster-webui → Client scopes → Evaluate*,
select the user and open *Generated access token*.
`realm_access.roles`, or `resource_access.quartermaster.roles`, lists the
roles.

## Create the roles in Microsoft Entra ID

Use **app roles**, and create them in the **API registration**, not in the
client registration.
Only then does the access token for Quartermaster carry them.

1. *Entra ID → App registrations → Quartermaster API → App roles → Create app
   role*:
   - *Display name*: any text, for example `Quartermaster admin`.
   - *Allowed member types*: *Users/Groups*.
     Choose *Both* if service accounts need the role too.
   - *Value*: `ai-skill-admin`.
     This is the name that the token carries.
   - *Do you want to enable this app role?*: checked.

   Do the same for `ai-skill-editor` and for one role per team.
2. *Entra ID → Enterprise apps → Quartermaster API → Users and groups → Add
   user/group*: choose people or groups, then *Select a role*, and *Assign*.
3. For a service account, open its own registration: *API permissions → Add a
   permission → My APIs → Quartermaster API → Application permissions*, check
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

`GET /api/me` answers with the user and the two rights:

```json
{
  "sub": "4f9c2d1e-7a0b-4c55-9d1e-2b6a8f3c0d17",
  "label": "anna",
  "admin": false,
  "editor": true
}
```

The request `teams` on the *Teams* page lists the teams the user is in.
The names of the roles are never part of an answer.

`admin` and `editor` are `false`
: Cause: the role is not in the access token.
  Check: look at the token in the provider, as above.

`admin` and `editor` are `false`, but the token has the role
: Cause: its name or its claim differs from the settings.
  Check: compare the token with `QM_ADMIN_ROLE`, `QM_EDITOR_ROLE` and
  `QM_ROLE_CLAIMS`.

The web UI has no *Teams* page
: Cause: the user has neither a team role nor the admin role.
  Check: compare the token with `role` in the layers file.

If you give a user a role, it counts after the next sign-in.

## Declare a team

A team is a [kit layer](kit-layers.md) with a role.
Declare the layers in a TOML file and set `QM_KIT_LAYERS_FILE` to its path:

```toml
# /data/layers.toml

# A layer without a role is company-wide: everybody sees its kits.
[[layer]]
name = "company"
path = "company-kits"          # relative to this file: /data/company-kits

[[layer]]
name = "design"                # the team id, part of kit names
path = "design-kits"
role = "team-design"           # who has this role is in the team
title = "Design"               # shown in the web UI

[[layer]]
name = "programming"
path = "programming-kits"
role = "team-programming"
title = "Programming"
readonly = true                # changes are made in git
source_url = "https://git.example.com/programming/kits"
```

`role`
: Makes the layer a team's.
  The value is the name of the role in the token.

`title`
: Optional, default the layer name.

`source_url`
: Optional.
  Address of the git repository that the kits come from.
  The web UI links to it, so that people find the place to change the kits.

The name of a team layer is the **team id**: lowercase letters, digits and
single hyphens.
Kit names, `catalog.toml` files and web addresses contain it.
Choose a name that you do not have to change.

The file is read at startup.
An invalid file stops the startup with a message that names the layer.

**Check:** restart, sign in as a member of the team and open *Teams* in the
web UI.
The team's page opens.

:::{important}
Give every team a folder of its own.
It must not be inside the folder of another layer, and must not contain one.
Over WebDAV, a user of the outer folder could read the inner one.
The server does not start with such a layers file.
The server follows symbolic links, but it does not find two mounts of one
folder.
:::

## Who sees which kits

A user sees:

- the kits of all company-wide layers;
- the kits of their own teams;
- kits of other teams that one of their teams subscribes to;
- their own private kits.

For everything else, Quartermaster answers as if the kit did not exist.
This applies to agents, the web UI, the API, WebDAV and the *Metrics* page.

Two teams may have a kit of the same name.
`design/colours` always means the kit of the team `design`.
The plain name `colours` means the first of these that exists:

1. the user's private kit;
2. the company-wide kit;
3. the kit of one of the user's teams, in the order of the layers file;
4. a kit one of them subscribes to, in the same order.

Teams can also offer their kits to each other.
Everybody who signs in to the web UI can read an offered kit.
Agents get it, and learn that it exists, only when their team subscribes.

## Mandatory kits, offers and domains

Every kit layer may have a file `catalog.toml` next to its kit folders.
Editors of a team change it on the *Teams* page, admins change the company-wide
one there too.
You can also edit the file.
Changes count at once, without a restart.

```toml
# /data/design-kits/catalog.toml

# Kits that every agent of this team is told about, whatever the task.
# Own kits, company-wide kits and kits this team subscribes to.
mandatory = ["brand-colours", "programming/accessibility"]

# Kits of this team that other teams may subscribe to: kit = day offered.
[offer]
ux-principles = 2026-12-01

# Kits of other teams that this team uses: "team/kit" = major version.
[subscribe]
"programming/accessibility" = "v1"

# What "domains" tags on kits mean. The context of a task is compared with
# the description.
[domains.visual-design]
description = "Designing how products look: colours, type, icons, layouts."
```

`mandatory`
: In a team's file, the kits are mandatory for that team.
  In the file of a company-wide layer, they are mandatory for everybody, and
  no team can take them out.
  An entry that the team cannot see has no effect.
  It stays in the file, and the *Teams* page reports it.

`[offer]`
: Other teams may subscribe to the kit.
  They can use it, but not change it.
  Only kits of the layer itself can be offered.
  Without the entry, a kit reaches no other team, whatever their files say.

`[subscribe]`
: The members of this team get the kit, in the major version named.
  Changes within that version arrive by themselves, a newer major version does
  not.
  An entry for a kit that is not offered has no effect.
  It stays in the file, and the *Teams* page reports it.

Both tables have no effect in a company-wide layer.

`[domains.<id>]`
: See
  [Domains](../user/authoring-kits.md#domains-kits-for-different-fields).
  With a kit it subscribes to, a team also gets the domains that the kit is
  tagged with, but no others.
  A domain that is declared company-wide or in the team's own file keeps the
  description from there.

A part of the file that is not valid has no effect: a broken `[offer]` table
offers nothing.
A file of more than 256 KB, or one that is no valid TOML, has no effect at all.
The server keeps running and lists the problem in the catalog warnings.
The API refuses to edit such a file until you repair it.

**Check:** run the [catalog check](../user/authoring-kits.md#check-the-catalog)
with `--team <id>` on the folder.
It reports unknown kits and invalid parts.

### Catalogs kept in git

A team can keep its kits and its `catalog.toml` in a git repository:

1. Set `readonly = true` and `source_url` on the layer.
2. Update the folder with a job of your own, for example `git pull` after each
   merge.
   Quartermaster does not fetch anything.
3. Let the repository run the
   [catalog check](../user/authoring-kits.md#check-the-catalog) on every push.

The web UI then links to the repository and offers no buttons to change the
lists.

## WebDAV

Users can open the kits as a network drive.
They sign in with their user name and an [app token](authentication.md#app-tokens).

| Setup | Address |
| --- | --- |
| `QM_KITS_ROOT` | `https://qm.example.com/dav/` |
| `QM_KIT_LAYERS_FILE` | `https://qm.example.com/dav/<layer>/` |

- With a layers file, users connect one drive per layer.
  `/dav/` itself answers 404.
- A user reaches the company-wide layers and those of their own teams.
  Every other layer answers 404.
- Kits that other teams offer are not on WebDAV, also with a subscription.
- Changing files needs the same roles as in the web UI: admin for a
  company-wide layer, editor and team role for a team's layer.
  Otherwise the answer is 403.
- `readonly` and `readonly_webdav` forbid changes for everybody.
- Files can be copied and moved inside one layer only.

## When a role is taken away

A role counts for as long as a token carries it.

- **Access tokens** already issued keep the role until they expire.
- **App tokens** have the roles that their owner had at the latest sign-in.
  They keep a removed role until the owner signs in again, or until they stop
  after `QM_APP_TOKEN_MAX_ABSENCE_DAYS` days without a sign-in (30 by
  default).

A sign-in is any request with a token of the identity provider: opening the
web UI, or an agent that signs in through the provider.

To end the access at once:

1. Take the role away at the identity provider, and end the user's sessions
   there.
2. As an admin, open *App tokens* in the web UI and revoke the user's tokens.

**Check:** the user signs in again, and `GET /api/me` shows the right you took
away as `false`.
For a team role, the team is missing from the *Teams* page.

## Test environments

With `QM_AUTH_DISABLED=true`, the one local user has every role: admin, editor
and all teams.
See
[Running without authentication](operations.md#running-without-authentication-trusted-environments-only).
