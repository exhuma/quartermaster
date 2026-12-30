# See what Quartermaster did

An agent loads kits on its own, without a message to you.
This page tells you how to see which kits it got for a task, and why.
You need no special role.

## Ask your agent

Ask the agent for the result of `resolve_kits`, for example:

> Call `resolve_kits` for this task with `include_diagnostics=true`. Show me the
> kits, their reasons and what the context left out.

You can also try a task without an agent.
Open the *Kits* page of the web UI and
[enter the task](web-ui.md#try-what-an-agent-gets).

## Which kits a task gets

The response lists the kits in `kits`, the best match first.

`name`, `version`, `description`
: The kit, the major that the server selected and the summary of the kit.

`skill`
: The address of the text of the kit.
  See [Kits as MCP skills](skills.md).

`mandatory`
: `true` if agents always get this kit.
  Mandatory kits that do not match the task are at the end of the list.

`only_for`
: The [domains](authoring-kits.md#domains-kits-for-different-fields) of the kit,
  if the server is not sure that the context fits them.

`version_note`
: Present if a newer major exists, if the major is deprecated or if a
  [pin](version-pins.md) did not work.

The first kit also has its main text, in `always_load_markdown`.
Its other sections that match the task are in `fetch_on_demand`.
If the confidence is low, no kit has its text in the response.

`confidence` of the response is `medium` or `low`.
`low` means that probably no kit fits the task.

### Kits that the context left out

`left_out_by_context` counts the kits that are missing because of the
[context](downstream-agent-guidance.md#the-context):

```json
{
  "domains": { "software-development": { "kits": 39, "mandatory": 3 } },
  "hint": "Kits for these fields were left out: your context is about other work. If the task does belong to one of them, call again with a context that says so."
}
```

If you miss a kit, tell the agent to call again with a context that names the
field.

If the server is not sure about a domain, `unsure_by_context` names it.
The agent then decides whether the kits of that domain apply.

## What is still open

`needs_clarification` is `null` if the server has no question.
Otherwise it says what is missing:

```json
{
  "reason": "no_match",
  "question": "I couldn't confidently match kits to that request. Which language, framework, or capability does it involve? Add any detail that would narrow it down."
}
```

`reason` has one of these values:

`empty_task`
: The agent sent no task.
  It asks you the question and calls `resolve_kits` again with your answer.

`no_match`
: No kit matched the task.
  The agent asks you the question and calls `resolve_kits` again with your
  answer.

`no_context`
: The agent sent no context.
  The agent finds the context itself.
  See
  [When the context is missing](downstream-agent-guidance.md#when-the-context-is-missing).

Some MCP clients let a server ask the user directly.
With such a client, Quartermaster can ask you the question itself.
If your answer is sufficient, `needs_clarification` is then `null`.

An agent that runs without a user passes `interactive=false`.
The server then never asks directly.
An operator can stop these questions for all agents with
`QM_ELICITATION_ENABLED=false`.

## How the server selected the kits

With `include_diagnostics=true`, the response also says how the server made the
selection:

```text
resolve_kits(task="<your task>", context="<your context>", include_diagnostics=true)
```

These fields are then in the response:

`engine`
: How the server searched.
  `hybrid` uses keywords and the meaning of the text.
  `bm25` uses only keywords, because the embedding model is not available.
  `+rerank` at the end means that a language model also sorted the kits.

`candidates`
: The number of kits that the search found, before `limit` made the list
  shorter.

`rerank`
: `null` if the language model did not run.
  Otherwise it has the time in `ms` and the `outcome`: `changed`, `unchanged` or
  `failed`.
  After `failed`, the order of the search stays.

`context_filter`
: `applied` if the server compared the context with the domains.
  `skipped` if it could not compare them; it then left out nothing.
  `none` if there is no context or if the catalog has no domains.

`domains`
: The domains that the context fits, each with a `score`.

`coverage`
: `1.0` if the search found a kit, otherwise `0.0`.

Each kit also has these fields:

`score` and `confidence`
: How well the kit matches.

`reasons`
: Why the kit is in the list.
  `bm25:#1` means first place in the keyword search.
  `embedding:#3` means third place in the search by meaning.
  `rerank:#1` means first place in the order of the language model.
  `mandatory` means that the kit is in the list only because it is mandatory.

The block `_diagnostics` has the same facts in one place, and two more:

`context_source`
: `agent` if the agent passed a context, otherwise `none`.

`clarification_used`
: `true` if the user answered a question of the server during the call.

The block also tells the agent to give you a short report about the selection
at the end of its work.

The server compares a task only with the descriptions of the kits: the name, the
summary, and the title and the gloss of each section.
If a kit does not appear, its author can
[improve the descriptions](authoring-kits.md#how-descriptions-select-a-kit).

## Figures for the whole server

The *Metrics* page of the web UI shows how agents use the kits.
[Observability](../operator/observability.md) explains the figures to operators.
