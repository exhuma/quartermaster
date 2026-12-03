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
Each required section needs delivering only once per session.

## Recommended `AGENTS.md` block

You have two options. **Prefer the minimal block** — it is light-touch and
survives Quartermaster's evolution. Reach for the explicit version only when a
team wants the steps spelled out in-repo.

### Minimal (recommended)

Add this single paragraph to a Quartermaster-backed repository's `AGENTS.md` /
`CLAUDE.md`:

```md
When Quartermaster is available, call its `resolve_kits` tool with a plain-language description of each task as the source of truth for kit discovery; when it matches nothing, add detail to the description and retry.
```

Why each phrase is there:

- **"When Quartermaster is available"** — conditional, so the repo stays usable
  when the server is not connected; nothing here hard-depends on it.
- **"`resolve_kits` … a plain-language description of each task"** — one call
  per task, described in words, instead of a fixed kit list.
- **"source of truth for kit discovery"** — the repo defers to the server
  rather than restating its workflow, so that can change server-side without
  editing the repo.
- **"when it matches nothing, add detail … and retry"** — one weak query is not
  a dead end; give it more to match on before declaring a gap.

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
   plain-language task description; it ranks kits by their descriptions and
   returns them best first, the first with its `always_load` sections
   inlined.
2. If nothing matches, add detail to the description (stack, concern, kind of
   change) and retry before deciding no kit applies. If `confidence` is `low`
   but kits are listed, load one only if its description fits.
3. Read another listed kit's skill (`SKILL.md`, or `get_kit(name)`) when its
   description fits the work, and the first kit's `fetch_on_demand` sections
   from its skill files (or with section-scoped `get_kit`) when you reach
   them, not full kits up front. Read every kit marked `always_select` once. To preserve token space, deliver each required section's contents
   only once per session/conversation. Keep optional section offerings minimal,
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
  section contents per session to keep context concise, and explicitly permits
  re-delivery if context compression wipes them out.
