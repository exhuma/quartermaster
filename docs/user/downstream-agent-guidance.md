# How agents use Quartermaster in a repository

Connecting an agent to the server is enough.
The server tells the agent when to call `resolve_kits`, how to describe the task
and how to find out what the work is about.
A section in `AGENTS.md` (or `CLAUDE.md`) is optional.

This page is not about [authoring kits](authoring-kits.md).

## When a section in `AGENTS.md` helps

- **Agents get the context wrong**, because the repository does not say what it
  is for. The section fixes it for everybody who works there.
- **Your agent ignores server instructions.** Not every MCP client passes them
  on. Ask the agent what the Quartermaster server told it: if it knows nothing,
  add the section.
- **Agents forget to call `resolve_kits` in long sessions.** The section helps
  little here. Use the hooks from the *Connect* page of the web UI, which repeat
  the reminder.

### The section

Replace the `Context:` placeholder with one to three sentences about the
project:

```{literalinclude} ../../server/app/assets/text/agents-md-block.md
:language: md
```

The `integrate_project` prompt writes it for an agent: it infers the context
from the repository, shows the change and writes it after approval.
The same text is on the *Connect* page of the web UI.

Do not add a fixed list of kits, or the routine itself.
The server's version of the routine can change, a copy in your repository goes
out of date.

(the-context)=
## The context

The context says what the work is about, who it is for and the field it belongs
to.
Agents work it out from the conversation and the project.
A `Context:` line fixes it: what the project or team does, its field, who uses
it and its main stack.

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
Others belong to two fields, such as a program that makes models for 3D printers.
The kits of the less certain field then stay, with three differences:

- `unsure_by_context` names the field and tells the agent to judge.
- Each of these kits names its field under `only_for`.
- None of them comes with its content.

The agent skips these kits, mandatory ones too, when the work is something else.
A context that names the field clearly avoids the question.

### When the context is missing

A `resolve_kits` call without a context returns kits of all fields.
Once per conversation the response also carries `needs_clarification` with
reason `no_context`.
Its text is an instruction for the agent, not a question for the user:

- take the context from a `Context:` line in `AGENTS.md` or from the system
  prompt;
- otherwise infer it from the conversation or the repository;
- pass it with every call, and change no file for it.

A call made with `interactive=false` gets the same data and is never asked.

## What agents are told

The server tells every agent the points below when it connects.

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
