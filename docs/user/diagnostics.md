# See what Quartermaster did

Kit discovery is meant to be invisible, but sometimes you want to check what
happened for a task: which kits were chosen and how the match was made. Everything here comes back
from the same tools your agent already uses — no special access.

## Which kits a task resolved to

Every `resolve_kits` response lists the kits best first: each with its
`description` and `skill` URI, the first one with its core sections inlined.
Kits marked `mandatory` are always offered to you and come last, unless the task
matches them better.

When the context left kits out, `left_out_by_context` counts them per
[domain](authoring-kits.md#domains-kits-for-different-fields):

```json
{
  "domains": { "software-development": { "kits": 39, "mandatory": 3 } },
  "hint": "Kits for these fields were left out: your context is about other work. If the task does belong to one of them, call again with a context that says so."
}
```

If you miss a kit, have the agent call again with a context that names the
field.

When the context fits a domain only just, `unsure_by_context` names it, and the
kits made for it carry `only_for`.
They are listed without content, and the agent decides whether they apply.

With `include_diagnostics=true` the response also reports how it decided:

- **`engine`** — how the kits were retrieved: `hybrid` (keyword search and
  local semantic matching, fused) or `bm25` (keyword search only). `bm25`
  means embeddings were unavailable and matching was coarser. With a
  language model configured, `+rerank` is appended when it reordered the top
  candidates.
- **`candidates`** — how many kits retrieval found before the `limit` cut.
- **`rerank`** — `null` without a language model, else its latency (`ms`)
  and `outcome`: `changed` (it reordered or dropped kits), `unchanged`, or
  `failed` (the retrieval order was kept).
- **`kits`** — each with a `score` and the `reasons` it matched, such as
  `bm25:#1`, `embedding:#3`, `rerank:#1`, or `mandatory`.
- **`context_source`** — `agent` when the call passed a context, else `none`.
- **`context_filter`** — `applied` when the context was compared with the
  domains, `skipped` when the server could not compare them (nothing is left
  out then), or `none` without a context or without domains.
- **`domains`** — the domains the context fits, each with its `score`.

Kits are matched on their descriptions only: the kit name, its summary and
the title and gloss of each section.

Ask your agent to run `resolve_kits` for the task and show you those fields.

## What is still open

Two fields of every `resolve_kits` response say what Quartermaster could not
settle on its own:

- **`needs_clarification`** — `null` when nothing is open. Otherwise the
  field holds what to ask:

  ```json
  {
    "reason": "no_match",
    "question": "I couldn't confidently match kits to that request. Which language, framework, or capability does it involve? Add any detail that would narrow it down."
  }
  ```

  `reason` is `empty_task`, `no_match` (no kit matched) or `no_context` (see
  [When the context is missing](downstream-agent-guidance.md#when-the-context-is-missing)).
  For the first two, the agent asks you the `question` (or passes it to whoever
  can answer) and calls `resolve_kits` again with the task plus your answer. An
  empty task is not an error: the response has no kits and `reason`
  `empty_task`.

If your agent connects with a session-based MCP client that supports
elicitation, Quartermaster may ask you these questions directly instead, and
`needs_clarification` is `null` once your answer resolved the task. An agent
that runs with nobody to answer passes `interactive=false` and is never asked;
an operator can switch asking off for a whole instance with
`QM_ELICITATION_ENABLED=false`, which no call can override.

## Full diagnostics

For the complete picture, request diagnostics explicitly:

```text
resolve_kits(task="<describe your task>", include_diagnostics=true)
```

This adds a `_diagnostics` block with the engine, the candidates, the
rerank outcome, per-kit scores, coverage, and whether a clarification round
ran — the evidence behind the
recommendation.

## Instance-wide metrics

The above is scoped to a single task or to you. Aggregate usage across the
whole instance — which kits are offered and then fetched, how many tokens a
response costs, selection health — is an operator concern; see
[Observability](../operator/observability.md).
