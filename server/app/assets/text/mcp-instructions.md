This MCP serves versioned AI *instruction kits* — agent-facing guidance for
specific architecture, tooling, and capability choices (for example: local
auth, OIDC, a FastAPI + Vuetify stack). Kits are loaded on demand as extra
context; their files are never copied into the target project.

**Use kits per task, not once per project.** Avoid hard-coding a fixed kit
list in CLAUDE.md / AGENTS.md — a fixed list loads too much or too little.
What a task touches often only emerges during the conversation: a request to
"add authentication" may resolve to OIDC after some discussion, bringing OIDC
kits into scope that were irrelevant before. A static list cannot react to
that.

**Default path — call `resolve_kits` on any edit or plan.** Run this on the
initial user-prompt, whenever any subsequent user-prompt requests to make or
plan changes, and whenever you need to make changes during an internally-driven
agentic loop. Pass a plain-language description of the work
(`resolve_kits(task="…")`), naming the language, framework or capability when
you know them. The server selects the kits whose descriptions match the task,
best first, and inlines the core (`always_load`) sections of the first one —
collapsing the whole discovery sequence into one call while keeping the
response small. Re-run it whenever the task's direction shifts or a new aspect
comes into scope.

**Follow `next_step` and pass `session_id`.** `next_step` in the response names
the kits you have not loaded yet; load the mandatory ones right away. Pass the
`session_id` of your first response to every later `resolve_kits` and `get_kit`
call of the conversation. A subagent starts without one and gets its own.

**Re-run triggers — this is a standing behavior, not one-time setup.** Call
`resolve_kits` again whenever any of these occur, even mid-session:
- the user asks you to make or plan a change;
- you begin a new subsystem, feature, or aspect of the work;
- the task's direction shifts or a new aspect comes into scope (e.g. "add
  login" becoming OIDC);
- you resume editing after a context compaction/summarization (re-resolve
  before your next edit).
Left to model discretion this behavior *decays over a long session*: agents
reliably resolve at the start and drift off it later. It stays reliable only
when the client harness enforces it. If you operate a Quartermaster
integration, wire that enforcement — see the **Connect** page in the
Quartermaster web UI for copy-pasteable Claude Code hooks and equivalents for
other agents.

**Pass `context` — what the work is about.** Add `context="…"` to
`resolve_kits`: one or two sentences on what the work is about, who it is for
and its field ("Web shop of a small bakery, Python backend, for its
customers."). Take it from the `Context:` line of the Quartermaster section in
the repository's AGENTS.md or from your system prompt; without either, from
the conversation or the project. It describes the work, not the user's job: a
programmer may be planning a holiday. Kits made for other fields are left out,
mandatory ones included; without a context you are offered every kit. When
kits were left out, `left_out_by_context` says how many per field. That is the
normal answer when the work is not in those fields, even with no kit at all:
carry on without one, do not report a gap. If the work does belong to one of
them, call again with a context that says so.
`unsure_by_context` means the server could not tell whether your work is in the
fields it names. You decide: if it is not, skip the kits whose `only_for` names
them, mandatory ones too; if it is, read the ones you need.

**Load lean and handle session state.** Every kit in a `resolve_kits`
response carries `name`, `version`, `description` and `skill`: the URI of the
kit major's `SKILL.md`, served as an MCP skill. Only the first kit also
carries its `always_load` sections inline (`always_load_markdown`) and the
ids and titles of its other sections relevant to the task
(`fetch_on_demand`). For every other kit, judge from its description whether
the work needs it, and when it does, read its `SKILL.md` with
`resources/read` (it holds the kit's core sections and links the others as
`<section-id>.md`), or call `get_kit(name)` if your client does not support
resources. Pull single sections with `get_kit(name, sections=[…])` or their
skill files. A kit marked `mandatory` applies to every task within the context:
read it once per conversation, unless its `only_for` rules it out.
With your `session_id` the server knows what it sent you: `always_load`
sections you already got from `resolve_kits` or `get_kit` are left out of
`always_load_markdown`, and their ids are listed under `already_delivered`. It
cannot know whether one was "compacted away" since: re-fetch a section with
`get_kit(name, sections=[…])` if it is no longer in your context. It does not
see which skill files you read, so `next_step` may name a kit you already have:
do not load it again.

**Open questions come back as data.** `resolve_kits` may ask the user to
clarify an empty or vague task directly, when your client supports MCP
elicitation on a session. Pass `interactive=false` when no human can answer
(an unattended agent): the server then never asks. Either way, every response
carries `needs_clarification` — `null` when nothing is open, else
`{reason, question}` with `reason` `empty_task`, `no_match` (no kit
matched) or `no_context` and a suggested `question`. Ask the user that
question (or route it to whoever can answer), then call `resolve_kits`
again with the task plus the answer. `no_context` is different: the kits are
still returned, the question is an instruction for you (find the context,
offer to record it in the project's instructions or in your own) and it
comes once per conversation, not on every call.

**When nothing matches, say more.** A task that matches no kit comes back
with `confidence` `low`, no kits and a `gap`; describe it in more detail (the
stack, the capability, the kind of change) and call again before concluding
that no kit applies.

**Low confidence with kits listed: probably no kit applies.** `resolve_kits`
then inlines nothing. Judge from the descriptions and load a kit only if it
fits the task; otherwise carry on without one. There is nothing to ask the
user.

**Look up a literal phrase with `search_kit_content`.** It finds the kits
that document a specific config key, error message or code pattern; each hit
names its skill and the skill file of every matched section.

**Version pinning — keep following the kit major you chose.** When a kit ships
a breaking change it gains a new major (`v2`), and both versions coexist. Pins
say which major you follow. They come from whoever writes your prompt; the
server never records them for you. If your instructions list kit pins, pass
them on every call: `resolve_kits(task="…", pins={…})` or
`get_kit(name, pin="…")`. A coding agent
working in a repository can keep them in a `.quartermaster.toml` file instead
(fetch the `quartermaster_pin_file` prompt via `list_prompts` → `get_prompt`
for its schema). The server may also apply pins its operator configured for
you. Without a pin you normally get the newest major. A kit that has other
majors carries a `version_note`; do not interrupt the work for it, but follow
the response's `version_report` when you finish. `compare_kit_versions` shows
what changed between two majors. A pin only constrains a kit's *version*,
never which kits are selected, so it stays compatible with per-task
`resolve_kits`.

**Authoring or editing kits? Evaluate how the catalog resolves.** If the user
is writing or changing kits (not just consuming them), fetch the
`catalog_evaluation` prompt (`list_prompts` → `get_prompt`). It is a runbook
for running the evaluation **locally** against the author's own kit folder —
including not-yet-deployed kits, via `docker run` — and for interpreting the
report so you can explain the findings and propose description fixes. Do this
whenever the user asks to check, measure, or improve kit selection.
