# The prompts catalog

The prompts catalog keeps texts that you give to agents again and again, such as
the instructions for release notes.
You write a prompt once and use it in every project.

A prompt is one Markdown text with a name, a title and a description.
It has no versions and no sections.
Unlike a kit, a prompt never comes to an agent by itself.
You or your agent must ask for it.

There are three kinds of prompts:

| Kind | Who sees it | Who changes it |
| --- | --- | --- |
| Private | Only you | You |
| Shared | Everybody | [Admins](../operator/teams.md#the-roles) |
| Built-in | Everybody | Nobody |

Teams have no prompts of their own.
If a private and a shared prompt have the same name, you get your private one.

:::{figure} /_static/img/prompts-page.png
:alt: The Prompts page of the web UI. The list on the left has one private prompt, review-my-text. The prompt is open on the right, with the buttons Copy, Edit and Delete.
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

**In the web UI**

1. Open *Prompts* and select *New*.
2. Enter the *Name*, in lowercase letters, digits and hyphens.
   You cannot change it later.
3. Enter the *Title* and the *Description*, each in one line.
   They help people to find the prompt.
4. Enter the text in Markdown.
5. Under *Visible to*, select *Only you* or *Everyone*.
   Only admins can select *Everyone*.
6. Select *Create*.

To change or remove a prompt, open it and select *Edit* or *Delete*.
If you may not change it, the page shows *read-only* with the reason.

:::{warning}
Before you create a prompt, look for its name in the list.
If a prompt with this name exists in the same place, the new text replaces it.
:::

**With an agent**

Tell the agent to save a text as a prompt.
It has these tools:

- `create_catalog_prompt(name, body, title="", description="")`
- `update_catalog_prompt(name, body, title="", description="")`
- `delete_catalog_prompt(name)`

These tools change only your private prompts, never shared ones.
Both `create_catalog_prompt` and `update_catalog_prompt` replace a private
prompt that has the same name.

## Built-in prompts

The server has prompts of its own, such as `integrate_project`, which writes the
section for `AGENTS.md`.
They are not on the *Prompts* page.
MCP clients show them together with the other prompts.
An agent gets them with `list_prompts` and `get_prompt`.

You cannot use the name of a built-in prompt for your own prompt.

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
There are two differences:

- A layer of prompts cannot belong to a team, so `role`, `title` and
  `source_url` are not permitted.
- If two layers have a prompt with the same name, the later layer replaces the
  whole prompt.

Private prompts work also if the server has no shared prompts.

## REST API

Use the REST API for your own scripts.
The *REST API* topic on the *Connect* page shows the headers that every request
needs.

| Path | Methods | Purpose |
| --- | --- | --- |
| `/api/prompts` | `GET`, `POST` | Shared prompts of all layers |
| `/api/prompts/{name}` | `GET`, `PUT`, `DELETE` | One shared prompt |
| `/api/prompts/layers` | `GET` | The layers |
| `/api/prompts/layers/{layer_id}` | `GET`, `POST` | Prompts of one layer |
| `/api/prompts/layers/{layer_id}/{name}` | `GET`, `PUT`, `DELETE` | One prompt of a layer |
| `/api/private-prompts` | `GET`, `POST` | Your private prompts |
| `/api/private-prompts/{name}` | `GET`, `PUT`, `DELETE` | One private prompt |

`POST`, `PUT` and `DELETE` for shared prompts need the admin role.
`POST` also replaces a prompt that exists.
`/api/prompts` never contains private prompts.

These errors are possible:

`400`
: The name is not valid.

`403`
: You are not an admin, or the layer is read-only.

`404`
: The prompt or the layer does not exist.
  This is also the answer for the private prompt of another user.

`409`
: The name belongs to a built-in prompt.

`422`
: The text or its title and description are not valid.
