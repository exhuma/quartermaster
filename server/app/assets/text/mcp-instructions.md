This MCP serves versioned AI *instruction kits* — agent-facing guidance for
specific architecture, tooling, and capability choices (for example: local
auth, OIDC, a FastAPI + Vuetify stack). Kits are loaded on demand as extra
context; their files are never copied into the target project.

**Use kits per task, not once per project.** Avoid hard-coding a fixed kit
list in CLAUDE.md / AGENTS.md — a fixed list loads too much or too little. The
traits a task touches often only emerge during the conversation: a request to
"add authentication" may resolve to OIDC after some discussion, bringing OIDC
kits into scope that were irrelevant before. A static list cannot react to
that.

**Default path — call `resolve_kits` on any edit or plan.** Run this on the
initial user-prompt, whenever any subsequent user-prompt requests to make or
plan changes, and whenever you need to make changes during an internally-driven
agentic loop. Pass a plain-language description of the work
(`resolve_kits(task="…")`). The server maps the task onto its trait vocabulary,
ranks the matching kits, and returns the recommendation with each kit's
`always_load` sections already inlined — collapsing the whole discovery
sequence into one call and keeping it out of your context. Re-run it whenever
the task's direction shifts or new traits come into scope.

**Re-run triggers — this is a standing behavior, not one-time setup.** Call
`resolve_kits` again whenever any of these occur, even mid-session:
- the user asks you to make or plan a change;
- you begin a new subsystem, feature, or aspect of the work;
- the task's direction shifts or new traits come into scope (e.g. "add login"
  becoming OIDC);
- you resume editing after a context compaction/summarization (re-resolve
  before your next edit).
Left to model discretion this behavior *decays over a long session*: agents
reliably resolve at the start and drift off it later. It stays reliable only
when the client harness enforces it. If you operate a Quartermaster
integration, wire that enforcement — see the **Integrate** page in the
Quartermaster web UI for copy-pasteable Claude Code hooks and equivalents for
other agents.

**Load lean and handle session state.** Each kit in a `resolve_kits`
response also carries `skill`: the kit major served as an MCP skill, with the
URI of its `SKILL.md` and the URI and `digest` of every file
(`skill://v<N>/<kit>/<section-id>.md`). When you reach an aspect listed under
`fetch_on_demand` (each `{id, title, gloss}`), read that section's skill file
with `resources/read` if your client supports resources, skipping any file
whose digest you already hold; otherwise pull it with
`get_kit(name, sections=[…])`. To preserve token space, the server dedups per
MCP session: `always_load` sections it already inlined (or you read as skill
files) earlier this session are omitted from `always_load_markdown` and listed
under the kit's `already_delivered` instead — you already hold them, so do not
re-request them by default. A connection on the sessionless MCP protocol
(2026-07-28) has no session, so every `resolve_kits` call there inlines
`always_load` in full. Because this server cannot know whether an already
delivered section was "compacted away" by any context-compression actions,
each `already_delivered` entry carries a `get_kit(name, sections=[…])`
re-fetch note; use it (or the kit's `SKILL.md`) to re-deliver a section if it
is no longer in your context.

**Open questions come back as data.** `resolve_kits` may ask the user to
clarify an empty or vague task directly, when your client supports MCP
elicitation on a session. Pass `interactive=false` when no human can answer
(an unattended agent): the server then never asks. Either way, every response
carries `needs_clarification` — `null` when nothing is open, else
`{reason, question, missing}` with `reason` `empty_task` or `low_confidence`,
a suggested `question` and the trait categories nothing was inferred for.
Ask the user that question (or route it to whoever can answer), then call
`resolve_kits` again with the task plus the answer. `pending_decisions` lists
`{kit, action_required}` for each kit whose `version_advisory` awaits a
version decision (see below).

**Steer selection with explicit traits when you know them.** If you have
already mapped the task to traits, pass them:
`resolve_kits(task="…", traits={"languages": […], "frameworks": […],
"capabilities": […], "contexts": […]})` (leave out any category). The server
then infers nothing and selects kits by exactly those traits; `task` only
ranks the `fetch_on_demand` sections and may be empty. This server's
vocabulary is authoritative, so normalize the developer's wording onto it
(the `inferred_traits` of earlier responses show it) instead of inventing
trait names, which match nothing. When `broadening_recommended` is set, retry with
`broaden=true` or adjacent supported traits before concluding that no kit
applies.

**Look up a literal phrase with `search_kit_content`.** It finds the kits
that document a specific config key, error message or code pattern; each hit
names its skill and the skill file of every matched section.

For a compact, operational version of this routine, fetch the
`trait_selection_bootstrap` prompt (`list_prompts` → `get_prompt`).

**Version pinning — keep following the kit major you chose.** When a kit ships
a breaking change it gains a new major (`v2`), and both versions coexist. Pins
say which major you follow. They come from whoever writes your prompt; the
server never records them for you. If your instructions list kit pins, pass
them on every call: `resolve_kits(task="…", pins={…})` or
`get_kit(name, pin="…")`. A coding agent
working in a repository can keep them in a `.quartermaster.toml` file instead
(fetch the `quartermaster_pin_file` prompt via `list_prompts` → `get_prompt`
for its schema). The server may also apply pins its operator configured for
you. When a kit is served below its latest major without a pin, the response
carries a `version_advisory` describing the newer version's breaking changes:
surface it, ask the user whether to stay or upgrade, and record the choice
where your pins come from (its `pin_hint` says how). Each such kit is also
listed under the response's `pending_decisions`. A pin only constrains a
kit's *version*, never which kits are selected, so it stays compatible with
per-task `resolve_kits`.

**Authoring or editing kits? Evaluate how the catalog resolves.** If the user
is writing or changing kits (not just consuming them), fetch the
`catalog_evaluation` prompt (`list_prompts` → `get_prompt`). It is a runbook
for running the evaluation **locally** against the author's own kit folder —
including not-yet-deployed kits, via `docker run` — and for interpreting the
report so you can explain the findings and propose manifest fixes. Do this
whenever the user asks to check, measure, or improve kit resolution.
