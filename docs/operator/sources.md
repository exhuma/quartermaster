# Sources and runners

A *source* is a place with kits and prompts: a git repository, groups and
projects of a GitLab server, or a folder.
Each source belongs to one [space](../user/spaces.md), and the
managers of the space add, change and remove it.
A *runner* reads the sources and delivers their files to the server.
It never writes to a source.

You decide in the configuration of the runner which servers, folders and access
tokens the managers can use.

## What a runner reads

The runner takes only the files that kits and prompts consist of.
A kit can be in any folder of the source:

| Files | Content |
| --- | --- |
| `<kit>/v<N>/instructions/*` | Sections of a kit |
| `<kit>/v<N>/scripts/*`, `<kit>/v<N>/assets/*` | Files that belong to a kit, also binary ones |
| `<kit>/CHANGELOG.md`, `<kit>/applicability.json` | Changes and requirements of a kit |
| `prompts/*.md` | Prompts |
| `catalog.toml`, `eval-cases.yaml` | Mandatory kits, domains and test cases |

- Files in folders below `instructions`, `scripts` and `assets` do not arrive.
  Names that start with a dot do not arrive either.
- The name of a kit has lowercase letters, digits and single hyphens.
  Other folders are not kits, and the managers see a problem.
  This is also the case for `v<N>` at the top of a source, where no folder names
  the kit.
- One file can have 16 MB, and one source 10,000 files with 50 MB together.
  A larger file is left out, and the managers see a problem.
  A source that is too large as a whole is not updated.
- The files `catalog.toml`, `index.toml`, `applicability.json` and
  `eval-cases.yaml` of a source can have 2 MB together.
  The server reads them in the order of their paths, up to this limit.
  Kits with a file after it do not work, and the managers see a problem.
- The runner does not follow symbolic links, and does not read submodules.
- Of a file in Git LFS, only the pointer arrives, not the content.

| Type | Settings |
| --- | --- |
| `git` | The address of a repository, `https://` or `ssh://` |
| `gitlab` | The address of a GitLab server, and its groups and projects |
| `folder` | The name of a folder in the configuration of the runner |

All types can name a folder inside the source.
Git and GitLab can also name a branch or a tag.
A source is read again after its interval: 5 minutes by default, and between one
minute and 30 days.

## The built-in runner

The server starts a runner of its own.
Without more settings, it reads every repository that needs no access token.
Give it a configuration file if you want to offer folders and access tokens, or
to limit the servers:

```toml
# The runner reads from no other servers.
[hosts."gitlab.example.com"]
spaces = ["*"]

# An access token that managers select by its name.
[credentials.gitlab-read]
token_env = "KITS_GITLAB_TOKEN"
hosts = ["gitlab.example.com"]
spaces = ["platform", "design"]

# A folder that managers select by its name.
[folders.company-kits]
path = "/srv/company-kits"
spaces = ["platform"]
```

`spaces` has the short names of spaces, or `"*"` for all.
The [documentation of the runner](https://github.com/exhuma/purveyor/blob/v0.3.0/docs/runner.md)
describes the complete format.

1. Mount the file and the folders it names read-only.
   The user with the number 1001 must be able to read them.
2. Set [`QM_RUNNER_CONFIG`](configuration.md#sources-of-spaces) to the path of
   the file in the container.
3. Create the container again.
   A mistake in the file stops the startup.

**Check:** an admin opens *Spaces* → *Shared runners* and sees `built-in` as
online, with the names of the folders and tokens.

:::{warning}
The built-in runner is in the network of the server.
Without `[hosts]`, everybody who manages a space can let it read from every
server that Quartermaster can reach.
By default, everybody who is signed in can create a space.
List the hosts, limit [`QM_SPACE_CREATOR_ROLES`](configuration.md#roles), or use
a runner in another network.
:::

(kits-from-a-folder)=
### Kits from a folder

For kits that lie on the host of the server, offer the folder to the managers of
a space:

1. Write the configuration, for example as `runner.toml` beside `compose.yaml`:

   ```toml
   [folders.company-kits]
   path = "/srv/company-kits"
   spaces = ["*"]
   ```

2. Mount the file and the folder, and name the file:

   ```yaml
       environment:
         QM_RUNNER_CONFIG: /etc/quartermaster/runner.toml
       volumes:
         - qm-data:/data
         - ./runner.toml:/etc/quartermaster/runner.toml:ro
         - /srv/company-kits:/srv/company-kits:ro
   ```

3. Create the container again.
4. On the page of the space, a manager selects *Add a source*, the kind *Folder
   on a runner*, and the folder `company-kits`.

**Check:** the source shows the number of files, and the space shows the kits.

The built-in runner is *shared*: it works for every space, except those whose
managers refuse shared runners.
Set `QM_BUILT_IN_RUNNER=false` to turn it off.
After that, an admin can delete it under *Shared runners*.

(one-folder-for-everybody)=
### One folder for everybody

In a small installation, all users often share one folder of kits.
`QM_KITS_ROOT` then replaces the configuration of the runner and the steps in
the web UI:

```yaml
    environment:
      QM_KITS_ROOT: /srv/kits
    volumes:
      - qm-data:/data
      - /srv/kits:/srv/kits:ro
```

At the start, the server creates a space with the short name `default` and this
folder as its source.
It reads the folder every minute.

:::{warning}
**Everybody who can sign in gets these kits**, and nobody is asked.
If different people need different kits, or the kits are not for everybody, do
not set `QM_KITS_ROOT`: create [spaces](../user/spaces.md) instead.
:::

**Check:** a user without any role sees the kits on the page *Kits*.

Admins manage the space like any other.
They can add sources, invite people, or unlink *Everybody who can sign in* under
*Linked roles*.
The server never changes the space again, and does not create it if the short
name `default` is in use or belonged to a deleted space.
If you remove the setting, the kits stay until an admin removes the source or
deletes the space.

## A runner on another machine

Use one if the server cannot reach a source, or if you do not trust every
manager with the network of the server.
The runner connects to Quartermaster, never the other way round.

1. Create the runner and copy its token.
   The server shows it only once.
   An admin creates a shared runner under *Spaces* → *Shared runners*, and a
   manager one for a single space on the page of the space.
2. Start the runner with the command that the page shows:

   ```bash
   docker run --detach --restart unless-stopped --name runner \
     --env PURVEYOR_RUNNER_SERVER=https://qm.example.com/api/runner \
     --env PURVEYOR_RUNNER_TOKEN=<token> \
     ghcr.io/exhuma/purveyor-runner:0.3.0
   ```

**Check:** the log of the runner shows `Registered`, and the page shows the
runner as online.

The reverse proxy must let `/api/runner/` through without a sign-in of its own,
and allow requests that stay open for 30 seconds.
It must also accept requests with a body of 16 MB.

## Access tokens

For GitLab, use a token with the scopes `read_api` and `read_repository`, and at
least the role *Reporter* in the projects.
Do not use a token that can write.
There are two places for it:

- **In the configuration of the runner.**
  Managers see its name and never its value.
  `hosts` says where the runner can send it, and `spaces` who can use it.
- **In Quartermaster.**
  A manager enters it together with the source.
  The server stores it encrypted and does not show it again.
  But every manager of the space can add a runner, and the runner gets the
  token.

If you change `QM_ENCRYPTION_KEY`, the managers must enter the stored tokens
again.

## When a source cannot be read

Files never disappear because a runner cannot read them.

| What happened | The files |
| --- | --- |
| The server is down, the token is refused, or the folder is not mounted | Stay |
| One of several GitLab projects cannot be read | Stay. The other projects are updated |
| A project was archived, left the group or lost the branch | Go |
| Somebody deleted a file in the source | Goes |
| A manager removed the source | Go |

The managers of the space see the problems of the last sync at the source.
The new files replace the old ones all at once, and only if the server could take
over the whole source.

If a sync waits for more than 5 minutes, probably no runner can read the source:

1. Check that a runner of the space is online.
2. Check that its configuration has the folder, the access token or the host,
   and that `spaces` names this space.
3. Check that the space accepts shared runners.

## Your own certificates

If a source has a certificate of your own certificate authority, name it in
[`QM_EXTRA_CA_CERTS`](configuration.md#sign-in).
The built-in runner uses it too, unless its configuration has a `ca_file`.
Other runners need `ca_file` in their configuration.
