Quartermaster serves versioned *instruction kits*: guidance for agents on
specific kinds of work, such as an architecture, a tool or a way of writing.
Kits are loaded per task as extra context and never copied into a project.

**Call `resolve_kits` before you start a task**, and before you plan or change
anything: `resolve_kits(task="…", context="…")`. It finds the kits whose
descriptions match and returns the best one with its core text. Do not keep a
fixed kit list in AGENTS.md or CLAUDE.md: what a task touches often emerges
only on the way ("add login" becomes OIDC).

- `task`: the work in plain words. Name the language, framework or capability
  if you know it.
- `context`: one or two sentences on what the work is about, who it is for and
  its field ("Web shop of a small bakery, Python backend, for its customers.").
  Take it from a `Context:` line in AGENTS.md or your system prompt; without
  one, work it out from the conversation or the project. It describes the
  work, not the user's job: a programmer may be planning a holiday. Kits made
  for other fields are left out.

**Call it again** whenever the work changes shape, also late in a long session:
- the user asks for a new change or plan;
- you begin another subsystem, feature or aspect;
- your context was compacted or summarized, before your next edit.

**After each answer:**
- Follow `next_step`: it names the kits you have not loaded yet. Load the
  `mandatory` ones right away, and the others when their description fits the
  work.
- Load a kit by reading its `skill` address with `resources/read`, or with
  `get_kit(name)`. Pull single sections with `get_kit(name, sections=[…])`.
  Do not load what you still have in your context.
- Pass the `session_id` of the first answer to every later `resolve_kits` and
  `get_kit` call of the conversation. A subagent starts without one.
- `left_out_by_context` is normal when the work is not in those fields, even
  with no kit left. If it is, call again with a context that says so.
- `unsure_by_context`: you decide. Skip the kits whose `only_for` names a
  field your work is not in, mandatory ones too.
- `confidence` `low` with kits listed: probably none applies. Load one only if
  it clearly fits. With no kits and a `gap`: describe the task in more detail
  and call again before you conclude that no kit applies.
- `needs_clarification`: ask the user its `question` and call again with the
  answer. The reason `no_context` is an instruction for you instead. If nobody
  can answer, pass `interactive=false`.
- `no_kits`: tell the user what it says, then work without kits.

**Other tools:** `search_kit_content` finds a literal phrase, such as a config
key or an error message. If your instructions list kit pins, pass them on every
call: `resolve_kits(…, pins={…})`, `get_kit(name, pin="…")`.

**The full guide** covers version pins, what the server remembers, unattended
agents, reminders for long sessions, and writing or evaluating kits. Read
`skill://using-quartermaster/SKILL.md`, or call
`get_prompt("using_quartermaster")`, when you need one of these.
