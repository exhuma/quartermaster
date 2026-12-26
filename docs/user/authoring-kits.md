# Authoring kits

A **kit** is a guide for agents, in one or more major versions.
The server selects a kit by its descriptions and gives its text to agents.
All kits together, in one folder on the server, are the **kit catalog**.

This page tells you how to write a kit, how to check it and how to change it.

## Choose where to write

| Way | Use it for |
| --- | --- |
| [Web UI](#write-a-kit-in-the-web-ui) | Small kits, private kits, quick changes |
| [WebDAV](#write-a-kit-over-webdav) | Work with your own editor or agent |
| [Catalog repository](#write-a-kit-in-the-catalog-repository) | Catalogs that are kept in git |

You need the right to change the catalog.
Admins change company-wide kits, and editors change the kits of their teams.
Everybody can have private kits.
See [Roles and teams](../operator/teams.md#the-roles).

Agents get your changes immediately, without a restart of the server.

### Write a kit in the web UI

1. Open *Kits* and select *New*.
2. Enter the *Name*, in lowercase letters, digits and hyphens, such as
   `event-catering`.
3. Enter the *Summary*.
   Agents find the kit by this text, so say when the kit applies.
4. Under *Add it to*, select the place of the kit: a team, *Company-wide* or
   *Only you*.
5. Select *Create*.
   The kit opens with one section, *Invariants*.
6. Select *Edit section* and replace the text.
   Write Markdown, then select *Save*.
7. For each other subject, select *Add section*:
   - *Id*: a short name that you cannot change later.
   - *Title* and *One-line summary*: agents read these to decide whether they
     need the section.
   - *Always send this section with the kit*: only for text that every task
     needs.
8. If agents need tools for the kit, open *More → When agents get it* and enter
   the [tool IDs](#applicability-json-optional).
   Private kits do not have this menu item.
9. Do [Try what an agent gets](teams.md#try-what-an-agent-gets) with a task that
   the kit must match.

:::{figure} /_static/img/new-kit-dialog.png
:alt: The dialog New kit, with the fields Name and Summary and the choice Add it to, which offers Design team and Only you.
:width: 100%

The dialog for a new kit.
It offers only the places that you can change.
:::

The web UI does not change the summary, the domains, the changelog or the major
versions of an existing kit.
Use WebDAV, the catalog repository or the [REST API](#check-on-write) for these.

### Write a kit over WebDAV

WebDAV shows the kit catalog as a drive on your computer.
Private kits are not on this drive.

1. Create an [app token](connecting-an-agent.md#app-token).
2. Open *Connect → Mount kits as a drive* in the web UI and do the steps for
   your system.
   Enter any user name, and the app token as the password.
   With `rclone`, the commands are:

   ```bash
   rclone config create kits webdav vendor=other url=https://qm.example.com/dav \
     user=me pass=<app-token>
   rclone mount kits: /mnt/kits --vfs-cache-mode writes
   ```

   If the server has teams or more than one layer, each layer has its own
   address: `https://qm.example.com/dav/<layer>`.
   `/dav` alone then answers 404.
   Ask your operator for the names of the layers.
3. Create the folder `<kit-name>/v1/instructions`.
4. Write the section files into it, such as `invariant.md`.
5. Write [`index.toml`](#index-toml) last.
   The server ignores the folder until this file exists.
6. Write `CHANGELOG.md` into the folder of the kit.
7. Open the kit in the web UI.
   If the list shows *Cannot be loaded*, correct the reason that it gives.

### Write a kit in the catalog repository

Use this way if your catalog is in git.
The kit page in the web UI then says *Managed in git* and names the repository.

1. Clone the catalog repository and create a branch.
2. Create the files of the kit.
   [Files of a kit](#files-of-a-kit) describes them.
   To start from an Agent Skill, use the
   [import](skills.md#importing-an-existing-skill).
3. Do the [catalog check](#check-the-catalog).
4. Do the [evaluation](evaluating-kits.md), if the catalog has more than a few
   kits.
5. Commit the files and merge the branch.

The operator decides when the server gets the merged files.

## Files of a kit

```text
catalog.toml                optional: domains, mandatory kits, offers
eval-cases.yaml             optional: cases for the evaluation
<kit-name>/
  CHANGELOG.md              changes of each version
  applicability.json        optional: tools that the kit needs
  v1/                       one folder for each major version
    instructions/
      index.toml            list of the sections
      invariant.md          one file for each section
      setup.md
    scripts/                optional: programs that projects copy
    assets/                 optional: templates that projects copy
  v2/
    instructions/
      …
```

- The name of the folder is the name of the kit.
  Use lowercase letters, digits and single hyphens, at most 64 characters.
- The server finds a major version if `v<N>/instructions/index.toml` exists.
  `N` is a whole number from 1.
- `CHANGELOG.md` is not necessary to load the kit.
  Without it, agents cannot compare versions.
- The server does not give other files to agents.
  You can add a `README.md` for people.

(index-toml)=
### The sections, in `instructions/index.toml`

A kit has sections, so that an agent loads only what a task needs.
`index.toml` lists them in their order:

```toml
summary = "Adds PostgreSQL with SQLAlchemy and Alembic, one session per request."

[[sections]]
file = "invariant.md"
title = "Invariants"
gloss = "Alembic owns the schema; one session per request."
always_load = true

[[sections]]
file = "setup.md"
title = "Setup"
gloss = "Install the packages, start Alembic, connect the session factory."
```

`summary`
: Required.
  One sentence that says what the kit is for.
  Keep it below 150 characters.

`domains`
: Optional.
  The fields that the kit is made for.
  See [Domains](#domains-kits-for-different-fields).

`file`
: Required.
  A file in the same folder, in UTF-8 and not empty.
  Its name without `.md` is the id of the section, and each id is unique.
  Do not use the name `SKILL.md`.

`title`
: Required.

`gloss`
: One line that says what is in the section.
  Keep it below 100 characters.

`always_load`
: Optional, `false` by default.
  `true` sends the section with the kit, also if the task does not need it.
  Use it for rules that always apply.
  Put long code examples into other sections.

`binding`
: Optional, `false` by default.
  `true` keeps the section if a later layer replaces the kit.
  It has no effect on a server with one catalog.
  See [Binding sections](../operator/kit-layers.md#binding-sections).

Write the summary and each gloss as full descriptions.
Do not copy the first words of the text, and do not write only "Overview".

(applicability-json-optional)=
### Tools that a kit needs, in `applicability.json`

If an agent needs tools for the kit, list their IDs:

```json
{
  "requires_tools": ["mail.send", "files-server/read_file"]
}
```

Without this file, the kit needs no tools.

`resolve_kits` gives the IDs to the agent.
The server does not know what they mean, and the kit is not hidden if a tool is
missing.
The platform of the agent decides what to do with them.

- An ID has 1 to 200 characters: letters, digits and `.` `_` `-` `/` `:`.
- Uppercase and lowercase letters are different.
- Each ID occurs only once.

An ID that breaks these rules makes the kit unusable.
Other keys in the file have no effect, and the catalog warnings name them.
If the operator set `QM_KNOWN_TOOLS_FILE`, the warnings also name IDs that are
not in that list.

### `scripts/` and `assets/` (optional)

Projects often copy a script or a template from a kit.
Put it into a file, not into a section.
A script in a section goes into the context of each agent that loads the
section, and the agent must write it again to save it.
A client such as Claude Code saves a file and gives the agent only the path.

- Put programs into `scripts/`, and other files, such as templates, into
  `assets/`.
- Put the files directly into the folder.
  Use letters, digits, `.`, `_` and `-` in the name.
  The server ignores folders, links, hidden files and Markdown.
- Name each file in a section, such as `scripts/check.py`.
  Say where the project puts the file and how to run it.
- Put commands for daily work into a section with `always_load`.
  Agents often do not open the other sections.

If a kit is in more than one layer, agents get the files of the last layer.
If an earlier layer has a `binding` section in the kit, agents get its files
too, and these win over files with the same name.

The web UI and the REST API do not show the files.
Change them over WebDAV or in the catalog repository.

### Limits

- `catalog.toml`, `index.toml` and `applicability.json`: 256 KB each.
- One major version of a kit: 512 files and 16 MiB.

## How descriptions select a kit

`resolve_kits` compares the task only with these texts: the name, the summary,
and the title and the gloss of each section.
The text of the sections does not count.

- In the summary, use the words of the tasks that the kit is for.
  Write "add login with OIDC to a FastAPI backend", not "auth module".
- Give each section a clear title and gloss.
  The server searches them too.
- If two kits have similar summaries, say what is different.

[Evaluating kits](evaluating-kits.md) tells you how to measure the result.

## Domains: kits for different fields

One server can have kits for several fields, such as software, events and
networks.
An agent says what its work is about, the
[context](downstream-agent-guidance.md#the-context).
The server then leaves out the kits that are only for other fields.
If your catalog has one audience, you do not need domains.

**Declare the fields** as domains in `catalog.toml`, beside the folders of the
kits:

```toml
[domains.software-development]
description = "Building and running application software: web APIs and backend services, libraries, front ends, application databases, CI pipelines and releases."

[domains.event-planning]
description = "Planning events: venues and catering, guest lists and invitations, schedules, speakers and stage equipment."
```

The name of a domain has lowercase letters, digits and single hyphens, at most
64 characters.

**Tag a kit** with `domains`, beside the `summary` in `index.toml`:

```toml
summary = "Plan the catering of an event: guest numbers, diets and offers."
domains = ["event-planning"]
```

- **A kit without tags fits every context.**
  Do not tag general kits, such as a kit for writing style.
- **A kit with several tags** stays if the context fits one of them.
- **Tags belong to a major version.**
  For an agent with a pin to `v1`, the tags of `v1` count.
- **Mandatory kits follow the same rule.**
  A mandatory kit for software does not reach an agent that plans a holiday.
- **Without a context, the server leaves out nothing.**

The response tells the agent how many kits of which domain are missing.
If the task does belong to that field, the agent can call again.

### Describe a domain

The server compares the context with the description, one phrase at a time.
Commas, colons and full stops separate the phrases.

- Name the things that people work with in this field, in their words.
  Write "venues and catering", not "event excellence".
- Give each activity its own phrase.
  One near phrase is enough for a match.
- Do not use a phrase that fits every field, such as "planning", "team" or
  "projects" alone.

Several catalogs can declare the same domain.
The description in the later layer applies.
The description of a team applies only to people who see kits of that team.

**Check:** try different contexts with
[the kit finder](teams.md#try-what-an-agent-gets), or
[measure them](evaluating-kits.md#cases-with-a-context).
The server ignores a tag that no `catalog.toml` declares.
The [catalog check](#check-the-catalog) finds such a tag.

## Mandatory kits and offers

Three more parts of `catalog.toml` decide who gets a kit:

```toml
# Kits that agents always get, for every task.
mandatory = ["tone-of-voice", "brand-colours"]

# Kits that other teams can subscribe to: kit = the day of the offer.
[offer]
ux-principles = 2026-12-01

# Kits of other teams that this team uses: "team/kit" = major version.
[subscribe]
"programming/accessibility" = "v1"
```

- Agents get a mandatory kit with every response, as a description at the end.
  In the catalog of a team, it is mandatory for the team.
  In a company-wide catalog, it is mandatory for everybody.
  Keep the list short, because each entry makes every response longer.
- `[offer]` and `[subscribe]` work only in the catalog of a team.
  Other teams get an offered kit only after they subscribe.
- A subscriber gets every change that you make in the same major version.
  If the other teams must agree to a change, add a new major version.

You can edit all three on the [Teams page](teams.md#the-teams-page).
The web UI keeps the comments in the file.
[Roles and teams](../operator/teams.md#mandatory-kits-offers-and-domains) has
the full rules.

## Change a kit

Decide first whether the change breaks the work of people who use the kit:

| Change | What to do |
| --- | --- |
| People must change their code or their work | Add a new major version |
| New or clearer guidance | Edit the major, add a changelog entry |
| Correction of an error | Edit the major, add a changelog entry |

To add a major version, over WebDAV or in the catalog repository:

1. Copy the folder `v1` to `v2`.
2. Change the files in `v2`.
3. Add an entry at the top of `CHANGELOG.md`.

Agents without a [pin](version-pins.md) then get `v2`.
Teams that subscribe to the kit stay on `v1` until they switch.

Each entry in `CHANGELOG.md` has a heading `## v<version>`:

```markdown
# Changelog

## v2.0.0

- The kit uses SQLAlchemy 2. Change your queries to `select()`.

## v1.1.0

- New section on database migrations.
```

The heading must have this form.
Otherwise the comparison of versions does not find the entry.

## Check the catalog

The catalog check finds kits that the server cannot load, and descriptions that
do not work well.
It needs only the folder that contains the kits.
From the root of the catalog repository, with the kits in `kits/`:

```bash
docker run --rm -v "$PWD/kits:/data/kits:ro" \
  ghcr.io/exhuma/quartermaster:alpha \
  python -m app.catalog_check --kits-root /data/kits
```

Use the version tag of your server instead of `alpha`, so that the check has the
same rules.

`--team <id>`
: Checks the catalog of a team.
  `<id>` is the name of the layer of the team.
  Without this option, the check reports `[offer]` and `[subscribe]` as errors,
  because they have no effect in a company-wide catalog.

`--strict`
: Makes the quality findings errors.

`--json`
: Prints the report as JSON.

The command ends with the status 1 if there is an error.

Errors:

`load`
: The server cannot load `index.toml`, a section file or `applicability.json`.

`skill`
: The server cannot give the kit as a [skill](skills.md).
  The name is not valid, a section has the name `SKILL`, or the kit is above a
  [limit](#limits).

`manifest`
: `applicability.json` is not valid.

`unknown-domain`
: No `catalog.toml` declares a tag in `domains`.

`catalog`
: A part of `catalog.toml` is not valid and has no effect.

`offer-unknown-kit`
: `[offer]` names a kit that is not in the folder.

`empty`
: The folder contains no kit.

Warnings:

`file-ignored`
: The server ignores a file or folder in `scripts/` or `assets/`.
  See [the rules](#scripts-and-assets-optional).

`manifest-keys`
: `applicability.json` has keys without an effect.

`unknown-tools`
: `requires_tools` has an ID that is not in the file of `QM_KNOWN_TOOLS_FILE`.
  The check does this only if the variable is set.

`mandatory-unknown`
: `mandatory` names a kit that is not in the folder.
  Another catalog can have it.

`description-short`, `description-truncated`
: The summary has fewer than 20 or more than 1024 characters.

Quality findings:

`self-probe`
: A task that the check makes from the summary does not find the kit in the
  first three results.

`near-duplicate`
: The summaries of two kits have 60 % or more of their keywords in common.

For a quality finding, make the summaries of the kits more different.
The check searches only with keywords.
The server also compares the meaning, so it can find kits that the check does
not find.

### Check every push

Add a step to the GitHub Actions workflow of the catalog repository:

```yaml
- uses: actions/checkout@v4
- name: Check the catalog
  run: >
    docker run --rm -v "$PWD/kits:/data/kits:ro"
    ghcr.io/exhuma/quartermaster:alpha
    python -m app.catalog_check --kits-root /data/kits --strict
```

The image is public, so the workflow needs no secret.

### Check on write

What the server does with an error depends on how you write the kit:

- **Web UI and REST API**: the server checks the change first.
  If the kit would not load, it keeps the old files and shows the reason.
- **WebDAV and files on the disk**: the server accepts every file.
  If the kit does not load, agents do not get it.
  The web UI shows it as *Cannot be loaded*, with the reason.
  Teams that subscribe to the kit do not see it until you repair it.

The REST API can also change what the web UI cannot, such as a new major
version.
The *REST API* topic on the *Connect* page tells you how to use it.

## Evaluate the catalog

A kit that loads can still be hard to find, or can hide another kit.
Before you ship a new or changed kit, do the steps in
[Evaluating kits](evaluating-kits.md).
