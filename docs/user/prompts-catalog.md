# The prompts catalog

The prompts catalog keeps texts that you give to agents again and again, such as
the instructions for release notes.
You write a prompt once and use it in every project.

A prompt is one Markdown text with a name, a title and a description.
It has no versions and no sections.
Unlike a kit, a prompt never comes to an agent by itself.
You or your agent must ask for it.

There are three kinds of prompts:

| Kind | Who sees it |
| --- | --- |
| Private | Only you |
| Shared | Everybody |
| Built-in | Everybody |

Teams have no prompts of their own.
If a private and a shared prompt have the same name, you get your private one.

The server only reads prompts.
Shared prompts are [files](#files-of-shared-prompts), and you change them where
these files are kept.
Private prompts are files on the server too.
Ask your operator to change or delete one.

:::{figure} /_static/img/prompts-page.png
:alt: The Prompts page of the web UI. The list on the left has one private prompt, review-my-text. The prompt is open on the right, with the button Copy.
:width: 100%

A private prompt on the *Prompts* page.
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

- `list_catalog_prompts()` returns the `name`, `title`, `description` and
  `source_layer` of each prompt that you can see.
- `get_catalog_prompt(name)` returns the `name`, `title`, `description` and
  `body`.

## Write a prompt

## Built-in prompts

The server has prompts of its own, such as `integrate_project`, which writes the
section for `AGENTS.md`.
They are not on the *Prompts* page.
MCP clients show them together with the other prompts.
An agent gets them with `list_prompts` and `get_prompt`.

Do not give one of your prompts the name of a built-in prompt.
MCP clients then show only the built-in one.

## Files of shared prompts

This part is for people who keep shared prompts as files on the server or in
git.
Each prompt is a file `<name>.md` in the folder of the prompts catalog:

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

The WebDAV drive has only kits, no prompts.

Your operator sets the folder with `QM_PROMPTS_ROOT`.
With `QM_PROMPT_LAYERS_FILE`, several folders can be put together, as with
[kit layers](../operator/kit-layers.md).
There are three differences:

- A layer of prompts cannot belong to a team, so `role`, `title` and
  `source_url` are not permitted.
- If two layers have a prompt with the same name, the later layer replaces the
  whole prompt.
- `readonly` has no effect.

Private prompts work also if the server has no shared prompts.

## REST API

Use the REST API for your own scripts.
The *REST API* topic on the *Connect* page shows the headers that every request
needs.

| Path | Content |
| --- | --- |
| `/api/prompts` | Shared prompts of all layers |
| `/api/prompts/{name}` | One shared prompt |
| `/api/prompts/layers` | The layers |
| `/api/prompts/layers/{layer_id}` | Prompts of one layer |
| `/api/prompts/layers/{layer_id}/{name}` | One prompt of a layer |
| `/api/private-prompts` | Your private prompts |
| `/api/private-prompts/{name}` | One private prompt |

All paths have only the method `GET`.
`/api/prompts` never contains private prompts.

These errors are possible:

`404`
: The prompt or the layer does not exist.
  This is also the answer for the private prompt of another user.

`422`
: The file of the prompt is not valid.
