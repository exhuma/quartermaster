# How agents use Quartermaster in a repository

Connect an agent to the server, and it can use kits.
The server tells the agent when to call `resolve_kits`, how to describe the task
and how to find out what the work is about.
A section in `AGENTS.md` (or `CLAUDE.md`) is optional.

To write kits, see [Authoring kits](authoring-kits.md).

## When a section in `AGENTS.md` helps

- **Agents get the context wrong**, because the repository does not say what it
  is for.
  The section fixes the context for everybody who works there.
- **Your agent ignores server instructions.**
  Not every MCP client gives them to the agent.
  Ask the agent what the Quartermaster server told it.
  If it knows nothing, add the section.

If an agent forgets `resolve_kits` in a long session, the section helps little.
Use the hooks from the *Connect* page of the web UI instead.
They repeat the reminder.

### The section

Copy this text into the file.
Replace the text after `Context:` with one to three sentences about the project:

```{literalinclude} ../../server/app/assets/text/agents-md-block.md
:language: md
```

The *Connect* page of the web UI has the same text.
You can also let the agent do this work with the `integrate_project` prompt.
The agent finds the context in the repository and shows you the change.
It writes the change after you approve it.

Do not add a fixed list of kits.
Do not copy the instructions of the server.
The server can change them, and a copy in your repository goes out of date.

(the-context)=
## The context

The context says what the work is about, who it is for and its field.
Agents find it in the conversation and in the project.
A `Context:` line fixes it: what the project or team does, its field, who uses
it and its main stack.

A catalog can serve several fields, its
[domains](authoring-kits.md#domains-kits-for-different-fields).
If the context does not fit a domain, the server leaves out the kits that are
only for that domain.
This also applies to mandatory kits.
Kits without a domain always stay.
The context never adds a kit.
The task decides which of the remaining kits match.

- Write the line for the project, not for the task.
  It stays the same for all tasks.
- Name the field in the words of the people who work in it, even if it seems
  obvious.
- Describe the work, not the job of the person.
  A programmer who plans a holiday needs no kits for coding.

An agent without a repository has no `AGENTS.md`:

- **An agent with one purpose**, such as a scheduled job or a support bot: put
  the context into its system prompt.
  Tell the agent to pass the text as `context`.
- **A chat agent**: tell it to judge the context from each chat.
  [Connect your agent](connecting-an-agent.md#claude-chat) has a text for that.

### When the context left out too much

The response says what the server left out, in `left_out_by_context`.
It has the number of kits for each domain, and how many of them are mandatory.
If the task does belong to one of these fields, the agent calls `resolve_kits`
again, with a context that says so.

### When the server is not sure

Some contexts are near a field but do not belong to it, such as marketing for a
software company.
Others belong to two fields, such as a program that makes models for 3D
printers.
The kits of the less certain field then stay, with three differences:

- `unsure_by_context` names the field and tells the agent to judge.
- Each of these kits names its field in `only_for`.
- The response has only their descriptions, not their text.

If the work is something else, the agent ignores these kits, also the mandatory
ones.
A context that names the field clearly prevents the question.

### When the context is missing

Without a context, `resolve_kits` returns kits of all fields.
Once in each conversation, the response also has `needs_clarification` with the
reason `no_context`.
Its text is an instruction for the agent, not a question for you:

- Take the context from a `Context:` line in `AGENTS.md` or from the system
  prompt.
- If there is none, find it in the conversation or in the repository.
- Pass it with every call, and change no file for it.

## What the server tells agents

The server gives every agent these rules when it connects.

### Describe the task in plain words

`resolve_kits` compares the task with the name, the summary and the section
titles and glosses of each kit.
There is no special vocabulary.
The agent says what it is about to do, such as "add login with OIDC to the
FastAPI backend".
A full sentence gives better results than one word.

### Call it for each task

A task often changes during a conversation.
"Add login" becomes OIDC, or a new part of the system comes into the work.
The agent then calls `resolve_kits` again, with a description of that change.
It also does so after its client shortens the conversation.

### Add detail when nothing matches

If `resolve_kits` returns no kit, the description possibly has too little
detail.
The agent adds the stack, the subject or the kind of change, and tries again.
It does not do this if the context left out the kits and the work is not in
their field.

If a kit has the `confidence` `low`, probably no kit applies.
The agent reads the descriptions and loads a kit only if it fits.

### Load only what the task needs

Only the first kit comes with its main text.
The other kits come as a description and a [skill URI](skills.md).
`fetch_on_demand` lists the other sections of the first kit that match the task.
The agent reads these texts when it needs them.

`next_step` names the kits that the agent did not load yet.
`session_id` tells the server which conversation a call belongs to.
The agent passes it with later calls, so the server does not send the same text
twice.
You do not have to configure this.
