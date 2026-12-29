# Using Quartermaster

The server instructions have the routine: call `resolve_kits` with a task and a
context, follow `next_step`, pass the `session_id`. This guide has the details
they leave out.

## Read the answer of `resolve_kits`

Every kit carries `name`, `version`, `description` and `skill`, the address of
its `SKILL.md`. Only the first kit also carries:

- `always_load_markdown`: its core sections;
- `fetch_on_demand`: ids and titles of its other sections that fit the task.

A `SKILL.md` holds the core sections of a kit and links the others as
`<section-id>.md`. `get_kit(name)` returns the same text for clients that
cannot read resources, and `get_kit(name, sections=[…])` single sections.

A `mandatory` kit applies to every task within the context: read it once per
conversation, unless its `only_for` rules it out.

## Spaces and names

Kits belong to spaces, and you get those of the spaces your user may read. Use
a kit's `name` as the answers write it. It is a bare name such as
`module-auth-oidc` as long as only one of these spaces has it, else
`space/name`, which always works. If a bare name is refused as ambiguous, the
error lists the names to use instead.

`no_kits` in an answer means that your user's spaces hold none at all. It says
what your user can do about it: pass that on, then work without kits.

## What the server remembers

With your `session_id` the server knows what `resolve_kits` and `get_kit` sent
you. Core sections you already got are left out of `always_load_markdown`, and
their ids are listed under `already_delivered`.

- It cannot know what was compacted away since. Fetch a section again with
  `get_kit(name, sections=[…])` if it is no longer in your context.
- It does not see which skill files you read. So `next_step` may name a kit you
  already have: do not load it again.
- A subagent has a context of its own. Do not hand it your `session_id`: it
  gets one with its first call.

## Open questions, and agents without a user

`needs_clarification` is `null`, or `{reason, question}`:

| `reason` | What to do |
| --- | --- |
| `empty_task`, `no_match` | Ask the user the `question`, or whoever can answer. Call again with the task and the answer. |
| `no_context` | The kits are there. Follow the `question` yourself: find the context and pass it from now on. It comes once per conversation. |

The server may also ask the user directly, if your client supports it. An
unattended agent passes `interactive=false`: then the server never asks.

An agent with one purpose, such as a scheduled job, best has its context as a
fixed sentence in its system prompt.

## Version pins

A kit with a breaking change gets a new major (`v2`) next to the old one. A pin
says which major you follow. Without a pin you normally get the newest one.

- The server never stores your pins. Pass them on every call,
  by either name of a kit:
  `resolve_kits(task="…", pins={"module-auth-oidc": "v2"})` or
  `get_kit(name, pin="v2")`.
- They come from your system prompt or, in a repository, from a
  `.quartermaster.toml` file. `get_prompt("quartermaster_pin_file")` has its
  format. The operator of the server may have set some as well.
- A kit served below its newest major carries a `version_note`. Do not
  interrupt the work for it: do what `version_report` says when you finish.
- `compare_kit_versions` shows what changed between two majors.
- A pin sets the version of a kit. It never decides which kits you get.

## Set up a project

Connecting to the server is enough. Two additions help some projects:

- **A fixed context.** Agents work the context out by themselves. If they get
  it wrong, or your client does not show server instructions to the agent, add
  the Quartermaster section to the instruction file of the repository.
  `get_prompt("integrate_project")` has the text and the steps.
- **Reminders.** Agents call `resolve_kits` at the start and forget it in long
  sessions. Hooks that repeat the reminder prevent that. The *Connect* page of
  the web UI has them for Claude Code.

A fixed kit list in the instruction file is acceptable only when the kits of a
project really never change.

## Write or change kits

When the user writes kits, or wants to check or improve how they are found,
follow `get_prompt("catalog_evaluation")`. It evaluates the user's own kit
folder locally, kits that are not deployed yet included, and explains the
report.

`list_prompts` shows the other guided workflows.
