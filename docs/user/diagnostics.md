# See what Quartermaster did

Kit discovery is meant to be invisible, but sometimes you want to check what
happened for a task: which kits were chosen and how the match was made. Everything here comes back
from the same tools your agent already uses — no special access.

## Which kits a task resolved to

Every `resolve_kits` response lists the kits best first: each with its
`description` and `skill` URI, the first one with its core sections inlined.
Kits marked `always_select` apply to any task and come last.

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
  `bm25:#1`, `embedding:#3`, `rerank:#1`, or `always-select`.

Kits are matched on their descriptions only: the kit name, its summary and
the title and gloss of each section.

Ask your agent to run `resolve_kits` for the task and show you those fields.

## What is still open

Two fields of every `resolve_kits` response say what Quartermaster could not
settle on its own:

- **`needs_clarification`** — `null` when nothing is open. Otherwise the task
  was empty or matched too weakly, and the field holds what to ask:

  ```json
  {
    "reason": "low_confidence",
    "question": "I couldn't confidently match kits to that request. What does the work involve? Add any detail that would narrow it down."
  }
  ```

  `reason` is `empty_task` or `low_confidence` (no kit matched). The agent asks you the
  `question` (or passes it to whoever can answer) and calls `resolve_kits` again with the
  task plus your answer. An empty task is not an error: the response has no
  kits and `reason` `empty_task`.
- **`pending_decisions`** — one `{"kit", "action_required"}` entry for each
  kit served below its latest major without a pin. The kit's own
  `version_advisory` explains the choice; see
  [Kit version pins](version-pins.md).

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
