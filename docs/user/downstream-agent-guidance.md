# Recommended `AGENTS.md` guidance for Quartermaster-backed repos

This page explains the guidance you should put in a repository's `AGENTS.md`
(or `CLAUDE.md`) so a coding agent discovers applicable instruction kits from
Quartermaster *reliably* and *token-efficiently*.

It is **not** about authoring kits (see
[Authoring kits](authoring-kits.md)) or about working inside this
server's own codebase (see
[`.ai/rules.md`](https://github.com/exhuma/quartermaster/blob/main/.ai/rules.md)). It is the short briefing a downstream project
gives its agents so they drive Quartermaster well.

:::{note}
The detailed routine ships with the server as its MCP `instructions`, which
compliant clients surface on connect. Your `AGENTS.md` should *point at*
Quartermaster, not restate that routine, so the guidance can evolve
server-side without every repo drifting out of date.
:::

:::{important}
**Default to the one-shot path.** Quartermaster exposes `resolve_kits`,
which takes a plain-language task and returns the matching kits, the best
one with its core sections already inlined — discovery in a single call. We saw agents skip
`resolve_kits` when it was framed as optional, so lead with it.
:::

## Why this guidance exists

Kits are selected by their descriptions, so the quality of the match follows
the quality of the task description. The guidance below keeps agents calling
`resolve_kits` for every change, describing the work in plain words, and
loading only what they need.

### 1. Describe the task in plain words

`resolve_kits` matches the task text against each kit's name, summary and
section titles and glosses. There is no vocabulary to learn: the agent states
what it is about to do ("add login with OIDC to the FastAPI backend") and the
server finds the kits. A made-up label or a one-word query gives it less to
match on than a sentence.

### 2. Call it per task, not once per project

A task often changes shape mid-conversation: "add login" becomes OIDC after
some discussion, a new subsystem comes into scope, or the context was
compacted. Each of those is a new `resolve_kits` call, scoped to the change
at hand.

### 3. No match means *add detail and retry*, not "no kit applies"

When `resolve_kits` returns no kit, the description was probably too thin or
worded far from the kit. The agent should add detail (the stack, the concern,
the kind of change) and retry before concluding nothing fits. Giving up after
one query is the failure mode this guidance is designed against.

Kits listed with `confidence` `low` are different: probably none applies. The
agent judges from their descriptions and loads one only if it fits.

### 4. Load lean

Only the first kit comes inline. The other kits are pointers (a description
and a skill URI), and `fetch_on_demand` lists the inlined kit's other relevant
sections; reading them from the kit's skill files or with `get_kit` defers
the largest payload until the agent is implementing that specific aspect.
Each required section needs delivering only once per conversation.

The response helps with that. `next_step` names the kits the agent has not
loaded yet, and `session_id` tells the server which conversation a later call
belongs to. The agent passes it back; you have nothing to configure.

## Recommended `AGENTS.md` block

You have two options. **Prefer the minimal block**: it is light-touch and
survives Quartermaster's evolution. Reach for the explicit version only when a
team wants the steps spelled out in-repo.

### Minimal (recommended)

Add this section to a Quartermaster-backed repository's `AGENTS.md` /
`CLAUDE.md` and replace the `Context:` placeholder with one to three
sentences about the project:

```{literalinclude} ../../server/app/assets/text/agents-md-block.md
:language: md
```

The server's `integrate_project` prompt writes this section for an agent: it
infers the context from the repository, shows the change and writes it after
approval. The same text is on the *Connect* page of the web UI.

Why each part is there:

- **"When Quartermaster is available"**: conditional, so the repo stays usable
  when the server is not connected; nothing here hard-depends on it.
- **"`resolve_kits` ... a plain-language description of each task"**: one call
  per task, described in words, instead of a fixed kit list.
- **"source of truth for kit discovery"**: the repo defers to the server
  rather than restating its workflow, so that can change server-side without
  editing the repo.
- **"pass the context below as `context`"**: the agent hands the `Context:`
  line to every call (see [The context](#the-context)).
- **"when it matches nothing, add detail ... and retry"**: one weak query is
  not a dead end; give it more to match on before declaring a gap.

(the-context)=
### The context

The context says what the work is about, who it is for and the field it belongs
to.
For a repository, the `Context:` line says what the project or team does, its
field, who uses it and its main stack.

A catalog can serve several fields, its
[domains](authoring-kits.md#domains-kits-for-different-fields).
Kits made only for fields that the context does not fit are left out, mandatory
ones included.
Kits without a domain always stay.
The context never adds a kit: the task decides which of the remaining kits
match.

- Write the line for the project, not for the task.
  It stays the same across tasks.
- Name the field in the words people in that field use, even when it seems
  obvious.
- Describe the work, not the job of the person.
  A programmer who plans a holiday needs no coding kits.

An agent without a repository has no `AGENTS.md`:

- **An agent with one purpose** (a scheduled job, a support bot): put the
  context into its system prompt and have it pass the text as `context`.
- **A chat agent**: tell it to judge the context from each chat.
  [Connect your agent](connecting-an-agent.md#claude-chat) has a text for that.

### When the context left out too much

The answer says what was left out, in `left_out_by_context`: the number of kits
per domain and how many of them are mandatory for the user.
If the task does belong to one of these fields, the agent calls `resolve_kits`
again with a context that says so.

### When the server is not sure

Some contexts are close to a field without belonging to it, such as marketing
for a software company.
The kits of that field then stay, with three differences:

- `unsure_by_context` names the field and tells the agent to judge.
- Each of these kits names its field under `only_for`.
- None of them comes with its content.

The agent skips these kits, mandatory ones too, when the work is something else.
A context that names the field clearly avoids the question.

### When the context is missing

A `resolve_kits` call without a context returns kits of all fields. Once per MCP
session (on every call when the connection has no session) the response also
carries `needs_clarification` with reason `no_context`. Its text is an
instruction for the agent, not a question for the user:

- take the context from the `Context:` line of the Quartermaster section in
  `AGENTS.md`, or from the system prompt;
- otherwise infer it from the conversation or the repository and call again
  with it;
- offer the person the upgraded Quartermaster section from the
  `integrate_project` prompt and write it only after their approval;
- when no person can answer, edit no file.

A call made with `interactive=false` gets the same data and is never asked.

### Explicit (optional, spelled out)

When a team prefers the steps in-repo, this expanded block says the same thing
with more detail:

```md
## Selecting instruction kits from Quartermaster

This project uses the Quartermaster MCP to load instruction kits **per task**,
not as a fixed list. When a task may touch architecture, tooling, or a new
capability:

1. **Default to `resolve_kits`** — Call it on the initial user-prompt, on any
   subsequent user-prompts requesting planning or edits, and whenever you
   transition to plan or make edits during your agentic loop. Pass a
   plain-language task description and, as `context`, the `Context:` line
   of the Quartermaster section of this file; it ranks kits by their descriptions and
   returns them best first, the first with its `always_load` sections
   inlined.
2. If nothing matches, add detail to the description (stack, concern, kind of
   change) and retry before deciding no kit applies. If `confidence` is `low`
   but kits are listed, load one only if its description fits.
3. Read another listed kit's skill (`SKILL.md`, or `get_kit(name)`) when its
   description fits the work, and the first kit's `fetch_on_demand` sections
   from its skill files (or with section-scoped `get_kit`) when you reach
   them, not full kits up front. Read every kit marked `mandatory` once.
   `next_step` in the response lists what is not loaded yet.
   Pass the `session_id` of the response to later `resolve_kits` and
   `get_kit` calls, so that nothing is sent twice. Keep optional section offerings minimal,
   as they do not consume much context. If previous sections were cleared or
   "compacted away" from your context by environment policies, you are permitted
   to re-fetch and re-deliver them.
```

What each step is trying to achieve:

- **Step 1 (default to `resolve_kits`).** The one-shot path does the selection
  server-side and returns the best kit's core content inline, so a well-formed call is all
  the discovery an agent needs. Calling it whenever a change is planned or
  initiated keeps the agent aligned with the latest instruction guardrails
  throughout the session.
- **Step 2 (add detail and retry).** Turns an empty result into a second
  attempt rather than a premature "no kit applies".
- **Step 3 (load lean and deduplicate).** Defers the largest token cost until
  the agent is implementing that specific kit, enforces single delivery of
  section contents per conversation to keep context concise, and explicitly permits
  re-delivery if context compression wipes them out.
