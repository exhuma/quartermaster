# Prompts

A prompt is a text that you give to agents again and again, such as the
instructions for release notes.
You write it once and use it in every project.

It is one Markdown text with a name, a title and a description.
It has no versions and no sections.
Unlike a kit, a prompt never comes to an agent by itself.
You or your agent must ask for it.

You have the prompts of the [spaces](spaces.md) that you get the kits of, and the
[prompts of the server](#built-in-prompts).
If two of your spaces have a prompt with the same name, use the full name, such
as `design/review`.

:::{figure} /_static/img/prompts-page.png
:alt: The Prompts page of the web UI. The list on the left has the groups Design and Events, one for each space. The prompt review-my-text is open on the right, with the button Copy.
:width: 100%

A prompt on the *Prompts* page.
:::

## Use a prompt

**In the web UI**

1. Open *Prompts* and select a prompt.
2. Select *Copy*.
3. Paste the text into your agent.

**In an agent with MCP prompts**

Many MCP clients show the prompts of a server in a menu or as commands.
In Claude Code, type `/` to see them.
The server sends the current text each time.

**In all other agents**

Ask the agent for the prompt, for example "use the prompt release-notes from
Quartermaster".
The agent has two tools for this:

- `list_catalog_prompts()` returns the `name`, `title`, `description` and `space`
  of each prompt that you have.
- `get_catalog_prompt(name)` returns the `name`, `title`, `description` and
  `body`.

## Built-in prompts

The server has prompts of its own, such as `integrate_project`, which writes the
section for `AGENTS.md`.
They are not on the *Prompts* page.
MCP clients show them together with the other prompts.
An agent gets them with `list_prompts` and `get_prompt`.

Do not give one of your prompts the name of a built-in prompt.
MCP clients then show only the built-in one.

## Write a prompt

Each prompt is a file `<name>.md` in a folder `prompts` of a
[source](spaces.md#add-a-source).
The folder can be anywhere in the source, for example beside the kits:

```markdown
---
title: Release notes
description: Writes release notes for users from the commits
---
Read the commits since the last tag. Write one line for each change that a user
notices.
```

The block between the two `---` lines is optional.
It can have only `title` and `description`.
If the file is not valid, agents do not get the prompt.
The *Prompts* page shows it as *Cannot be loaded*, with the reason.

## REST API

Use the REST API for your own scripts.
The *REST API* topic on the *Connect* page shows the headers that every request
needs.

| Path | Content |
| --- | --- |
| `/api/prompts` | The prompts that you have |
| `/api/prompts/{name}` | One prompt |

If two of your spaces have the prompt, add `?space=<short name>`.

These errors are possible:

`404`
: The prompt does not exist.
  This is also the answer for a prompt of a space that you do not get the kits of.

`409`
: Several of your spaces have the prompt.
  The answer names them.

`422`
: The file of the prompt is not valid.
