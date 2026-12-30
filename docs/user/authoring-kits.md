# Authoring kits

A **kit** is a guide for agents, in one or more major versions.
The server selects a kit by its descriptions and gives its text to agents.
A folder with kits is a **kit catalog**, usually the content of a git repository.

This page tells you how to write a kit, how to check it and how to change it.

## Where the kits are kept

Kits come from the [sources](spaces.md#add-a-source) of a space: a git repository,
projects of a GitLab server, or a folder.
Quartermaster only reads them.
You write and change them there.
Ask a manager of the space if you do not know where a source is.

The steps on this page use a git repository.
In a folder without git, change the files in the same way.

Agents get your changes after the server has read the source again: after a few
minutes, or at once if a manager selects *Read now*.

## Write a kit

1. Clone the repository and create a branch.
2. Create the files of the kit.
   [Files of a kit](#files-of-a-kit) describes them.
   To start from an Agent Skill, use the
   [import](skills.md#importing-an-existing-skill).
3. Do the [catalog check](#check-the-catalog).
4. Do the [evaluation](evaluating-kits.md), if the catalog has more than a few
   kits.
5. Commit the files and merge the branch.

## Files of a kit

```text
catalog.toml                optional: domains, mandatory and offered kits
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

- The kits can be in any folder of the source, for example in `kits/`.
- The name of the folder is the name of the kit.
  Use lowercase letters, digits and single hyphens, at most 64 characters.
- The server finds a major version if `v<N>/instructions/index.toml` exists.
  `N` is a whole number from 1.
- If a source has two kits with the same name, the first one counts, in the order
  of their paths.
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
Other keys in the file have no effect, and the source shows them as a problem.
If the operator set `QM_KNOWN_TOOLS_FILE`, agents get a warning with a kit that
needs a tool which is not in that list.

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

The web UI and the REST API do not show the files.
Change them where your catalog is kept.

### Limits

- `catalog.toml`, `index.toml`, `applicability.json` and `eval-cases.yaml`:
  256 KB each, and 2 MB for all of them in a source.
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

**Declare the fields** as domains in a file `catalog.toml`.
It can be in any folder of the source, usually beside the folders of the kits:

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

The domains count for the kits of the same space.
If two `catalog.toml` files of a space describe the same domain, the first one
counts, and the source shows the other as a problem.

**Check:** try different contexts with
[the kit finder](web-ui.md#try-what-an-agent-gets), or
[measure them](evaluating-kits.md#cases-with-a-context).
The server ignores a tag that no `catalog.toml` declares.
The [catalog check](#check-the-catalog) finds such a tag.

## Mandatory kits

`mandatory` in `catalog.toml` lists the kits that everybody who gets the kits of
the space needs, for every task:

```toml
mandatory = ["tone-of-voice", "brand-colours"]
```

- Agents get a mandatory kit with every response, as a description at the end.
- Name kits of the same space, without the name of the space.
  They can be in another source of this space.
- If the space has several `catalog.toml` files, their lists are added together.
- Keep the list short, because each entry makes every response longer.

## Offer kits to other spaces

`offer` in `catalog.toml` lists the kits that [other spaces can subscribe
to](spaces.md#kits-of-other-spaces), each with the day of the offer:

```toml
[offer]
tone-of-voice = 2026-12-29
brand-colours = 2026-12-29
```

To offer every kit of the space, now and later, write this instead:

```toml
offer = "all"
```

- Everybody who is signed in to the web UI can find and read an offered kit.
  Agents get it only after a manager of one of their spaces subscribed to it.
- If a kit that you offer is also in `mandatory`, it is mandatory for the
  subscribers too.
- You can offer only kits of the same space.
  Prompts cannot be offered.
- Write `offer = "all"` and `mandatory` above the first `[…]` table.
  Below it, TOML reads them as a part of this table, and they have no effect.
- The page of the space shows its managers the offered kits and the spaces that
  subscribe.
- To end an offer, remove the kit from the list.
  After the next sync, the subscribers do not get the kit any more.

Other people now depend on the kit, so add a new major version when you
[change it](#change-a-kit) in a way that breaks their work.
Subscribers get the new major by itself, unless they hold an older one.
A major that you delete is gone for those who hold it.

## Change a kit

Decide first whether the change breaks the work of people who use the kit:

| Change | What to do |
| --- | --- |
| People must change their code or their work | Add a new major version |
| New or clearer guidance | Edit the major, add a changelog entry |
| Correction of an error | Edit the major, add a changelog entry |

To add a major version:

1. Copy the folder `v1` to `v2`.
2. Change the files in `v2`.
3. Add an entry at the top of `CHANGELOG.md`.

Agents without a [pin](version-pins.md) then get `v2`.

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
It needs only the files, in the folder that a source would read.
From the root of the repository:

```bash
docker run --rm -v "$PWD:/kits:ro" \
  ghcr.io/exhuma/quartermaster:alpha \
  python -m app.catalog_check --kits-root /kits
```

Use the version tag of your server instead of `alpha`, so that the check has the
same rules.

The report also lists the kits that the folder offers to other spaces.

`--strict`
: Makes the quality findings errors.

`--json`
: Prints the report as JSON.

The command ends with the status 1 if there is an error.

Errors, which the source of a space shows too:

`broken-kit`, `broken-prompt`
: The server cannot load `index.toml`, a section file, `applicability.json` or
  the prompt.

`kit-name`
: The name of the folder cannot be the name of a kit.
  Or `v<N>` lies at the top, so that no folder names the kit.

`duplicate-kit`, `duplicate-prompt`
: Another kit or prompt has the same name and comes first.

`catalog-file`
: A part of `catalog.toml` is not valid and has no effect.

`cases-file`
: The server cannot load `eval-cases.yaml`.

`unknown-kit`
: `mandatory` or `offer` names a kit that does not exist.
  If the kit is in another source of the space, this is correct, and the source
  does not show it.

`unknown-domain`, `domain-declared-twice`
: No `catalog.toml` declares a tag in `domains`, or two describe it differently.

`no-content`
: The folder contains no kit and no prompt.

An error that only the check reports:

`skill`
: The server cannot give the kit as a [skill](skills.md).
  The name is too long, a section has the name `SKILL`, or the kit is above a
  [limit](#limits).

Warnings:

`file-ignored`
: The server ignores a file or folder in `scripts/` or `assets/`.
  See [the rules](#scripts-and-assets-optional).

`ignored-keys`
: `applicability.json` has keys without an effect.

`unknown-tools`
: `requires_tools` has an ID that is not in the file of `QM_KNOWN_TOOLS_FILE`.
  The check does this only if the variable is set.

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

Add a step to the GitHub Actions workflow of the repository:

```yaml
- uses: actions/checkout@v4
- name: Check the catalog
  run: >
    docker run --rm -v "$PWD:/kits:ro"
    ghcr.io/exhuma/quartermaster:alpha
    python -m app.catalog_check --kits-root /kits --strict
```

The image is public, so the workflow needs no secret.

### Kits that do not load

The server reads the files as they are.
If a kit does not load, agents do not get it.
The web UI shows it as *Cannot be loaded*, with the reason.
The source shows it as a problem.

## Evaluate the catalog

A kit that loads can still be hard to find, or can hide another kit.
Before you ship a new or changed kit, do the steps in
[Evaluating kits](evaluating-kits.md).
