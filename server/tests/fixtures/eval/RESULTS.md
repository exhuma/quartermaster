# Selection results: hybrid retrieval vs. traits

Measured against the [baseline](BASELINE.md): same catalog, corpus, engine
and token counter.

- **Date:** 2026-12-02
- **Catalog:** github.com/exhuma/ai-instruction-kits, commit `209b815`
  (45 kits, 48 kit majors)
- **Corpus:** `description-selection-cases.yaml` (67 realistic, 17
  negative) plus 47 self-probes: 131 cases
- **Pipelines:** `traits` (production default), `hybrid`
  (`QM_SELECTION=hybrid`, `app/retrieval.py`), `hybrid+rerank` (the same
  through the rerank step with a stub LLM that keeps the order)
- **Hybrid settings:** documents = kit name + major summary + one
  `title: gloss` line per section; BM25 (`bm25s` 0.3.17, English
  stopwords, no stemming) and cosine over `BAAI/bge-small-en-v1.5`
  (fastembed 0.8.0), fused by reciprocal rank fusion with `k = 60`;
  `limit=8`, `always_select` kits appended; no LLM

Command (from `server/`, catalog cloned to `/tmp/qm-catalog`):

```bash
QM_KEYCLOAK_URL=https://auth.example.test QM_KEYCLOAK_REALM=t \
QM_RESOURCE_BASE_URL=http://localhost:8000 \
uv run python -m app.eval --kits-root /tmp/qm-catalog/kits \
    --selection tests/fixtures/eval/description-selection-cases.yaml
```

## Results

| pipeline | subset | recall@1 | recall@3 | recall@5 | recall@all | precision@3 | precision@5 | MRR | miss@5 | kits | tokens |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| traits | realistic | 0.154 | 0.293 | 0.450 | 0.682 | 0.124 | 0.116 | 0.325 | 0.463 | 10.7 | 13 291 |
| hybrid | realistic | 0.557 | 0.664 | 0.709 | 0.791 | 0.279 | 0.182 | 0.729 | 0.194 | 10.6 | 12 767 |
| traits | all | 0.126 | 0.260 | 0.405 | 0.629 | 0.102 | 0.097 | 0.272 | 0.544 | 10.8 | 13 288 |
| hybrid | all | 0.740 | 0.803 | 0.829 | 0.877 | 0.301 | 0.190 | 0.841 | 0.114 | 10.7 | 12 919 |
| traits | self-probe | 0.085 | 0.213 | 0.340 | 0.553 | 0.071 | 0.068 | 0.197 | 0.660 | 10.9 | 13 280 |
| hybrid | self-probe | 1.000 | 1.000 | 1.000 | 1.000 | 0.333 | 0.200 | 1.000 | 0.000 | 10.8 | 12 956 |
| traits | negative | – | – | – | – | – | – | – | – | 10.5 | 13 298 |
| hybrid | negative | – | – | – | – | – | – | – | – | 10.8 | 13 412 |

`hybrid+rerank` matches `hybrid` exactly: its stub LLM keeps the order,
so its numbers check the wiring and say nothing about a real model. No
LLM was available for this measurement.

The `tokens` column measures the response shape of that time, which
inlined every kit; [Response budget](#response-budget) below replaces it.

## Observations

- On realistic tasks, hybrid retrieval alone beats the trait baseline:
  recall@5 0.709 vs 0.450, MRR 0.729 vs 0.325, miss@5 0.194 vs 0.463.
- Self-probes are trivial for hybrid (1.000): they are derived from the
  summaries it indexes. Judge on `realistic`.
- Response size barely moves: both deliver `limit=8` kits plus the three
  `always_select` kits, all inlined. The ranking quality above is what
  makes inlining fewer kits safe; see [Response budget](#response-budget).
- Negatives are never empty: the `always_select` kits are appended to
  every response, as with `traits`.

## Tuning log

Run with a scratch script over the same cases (retrieved kits only, no
`always_select`), realistic subset:

| variant | recall@1 | recall@5 | MRR | miss@5 |
|---|---:|---:|---:|---:|
| hybrid, glosses, k=60 (chosen) | 0.557 | 0.709 | 0.729 | 0.194 |
| hybrid, no glosses, k=60 | 0.550 | 0.711 | 0.716 | 0.194 |
| hybrid, glosses, k=10 | 0.542 | 0.761 | 0.727 | 0.149 |
| hybrid, glosses, k=30 | 0.557 | 0.724 | 0.730 | 0.179 |
| hybrid, glosses, k=100 | 0.557 | 0.709 | 0.726 | 0.194 |
| BM25 only, glosses | 0.505 | 0.667 | 0.656 | 0.254 |
| BM25 only, no glosses | 0.463 | 0.682 | 0.615 | 0.239 |
| embeddings only, glosses | 0.512 | 0.769 | 0.728 | 0.134 |
| embeddings only, no glosses | 0.483 | 0.711 | 0.675 | 0.179 |

- Glosses help the embedding side (MRR +0.05) and are neutral for the
  fused result; kept.
- A smaller fusion constant (k=10) gains recall@5 by about three cases
  out of 67; within the noise of one labeller and one catalog, so the
  standard `k = 60` stays.
- Embeddings alone are as good as the fusion here. BM25 earns its place
  on names and exact terms that a small embedding model blurs; with
  hundreds of kits, re-measure.

## Weak matches

Retrieval always finds a closest kit, also for a task no kit covers. A hard
cut-off would return nothing there, but none works (2026-12-03). The target
was to empty 70 % of the 17 negatives and keep realistic recall@5 above
0.689:

| best score per task, below a cut-off | negatives emptied at recall ≥ 0.689 | recall@5 at 70 % emptied | same, held out |
|---|---:|---:|---:|
| cosine similarity | 24 % | 0.493 | 0.488 |
| cosine, gap to the catalog median | 18 % | 0.515 | 0.506 |
| BM25 | 59 % | 0.627 | 0.634 |
| cross-encoder `ms-marco-MiniLM-L6` int8, full documents | 53 % | 0.687 | 0.639 |

"Held out" chooses the cut-off on half of the cases and scores the other
half (mean of 200 random splits). Multilingual and larger cross-encoders did
no better. Scoring 25 full documents took about 4 s on two cores, and the
cross-encoder's cut-off rejected at least 86 % of the on-topic German and
French tasks of the two small catalogs below.

So the score only flags a match as weak: below `QM_SELECTION_MIN_SCORE`
(0.55) the kits are still listed, but with `confidence: "low"` and none
inlined. A wrong flag costs the agent one extra read.

Share of tasks flagged `low` by `resolve_kits` (default settings, no LLM):

| catalog | on-topic English | on-topic German/French | off-topic English | off-topic German/French | tasks of another department |
|---|---:|---:|---:|---:|---:|
| this one (45 kits) | 3 % of 67 | – | 24 % of 17 | – | 62 % of 16 |
| bakery (8 kits) | 0 % of 8 | 43 % of 7 | 62 % of 8 | 60 % of 5 | 93 % of 67 |
| travel agency (8 kits) | 0 % of 8 | 29 % of 7 | 88 % of 8 | 60 % of 5 | 93 % of 67 |

The bakery and the travel agency are small catalogs with English
descriptions, written and labelled by hand for this check and not kept in
the repository. "Another department" puts the realistic software tasks to
those two, and their English on-topic tasks to this catalog. The negatives
here are software tasks close to the catalog, which is why few are flagged.

## Response budget

Same catalog, corpus and command, after `resolve_kits` stopped inlining
every kit (2026-12-02). Selection is unchanged (the recall and MRR above
hold); only the response shape changed. `tokens` is the mean size of the
default response (diagnostics stripped, no session dedup), assembled by
the resolver itself (`app.eval.runner.response_tokens`).

Where the tokens went, per kit entry, in the old shape (mean over the
kits the realistic cases retrieve):

| part | tokens |
|---|---:|
| `skill`: URI plus the URI and `sha256` digest of every file | 585 |
| `fetch_on_demand` with glosses (up to 8 sections) | 293 |
| `always_load_markdown` | 236 |
| `name`, `version`, `summary` | 45 |

The digests are for client software, not the model, and `skills/get`
lists them; `SKILL.md` already links every section with its gloss. So
each kit is now a pointer (`name`, `version`, `description`, `skill` as
the `SKILL.md` URI), and only the top `N` retrieved kits carry
`always_load_markdown` and `fetch_on_demand` as `{id, title}`.

How often the kit at each rank is an expected one (realistic positives):

| rank | 1 | 2 | 3 | 4 | 5 |
|---|---:|---:|---:|---:|---:|
| P(expected) | 0.657 | 0.119 | 0.060 | 0.030 | 0.045 |

Recall and mean response tokens by `limit` (retrieved kits) and `N`
(inlined kits), realistic subset; `always_select` kits are appended as
pointers:

| limit | recall@limit | kits | N=0 | N=1 | N=2 | N=3 | N=1, negatives |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 0.664 | 5.8 | 705 | 1 122 | 1 393 | 1 698 | 948 |
| 5 | 0.709 | 7.8 | 1 010 | 1 427 | 1 698 | 2 003 | 1 230 |
| 6 | 0.746 | 8.7 | 1 118 | 1 535 | 1 805 | 2 111 | 1 476 |
| 8 | 0.791 | 10.6 | 1 319 | 1 736 | 2 007 | 2 313 | 1 838 |
| 10 | 0.806 | 12.5 | 1 509 | 1 926 | 2 196 | 2 502 | 2 095 |

Chosen: `limit=8` (unchanged), `N=1`.

- **N=1.** The top kit is an expected one two times in three; inlining
  it costs about 420 tokens. The second kit is expected one time in
  eight for another 270, the third one time in sixteen. The agent fetches
  the others from their pointers when it needs them.
- **limit=8.** A pointer costs about 100 tokens. Going from 5 to 8 kits
  costs about 310 tokens and lifts recall from 0.709 to 0.791; past 8 the
  curve flattens (0.806 at 10). One knob (`limit`) and one constant
  (`N`) stay simpler than a token budget, which would also make the
  number of kits depend on how long their descriptions are.
- **`always_select` kits.** Inlining their `always_load` sections costs
  1 174 tokens on every response, negatives included; as pointers they
  cost about 300 for the three and are still named in every response,
  marked `always_select: true` so the agent reads them once per
  conversation. On a session-based connection the old behaviour inlined
  them once per session thanks to dedup, but sessionless clients paid on
  every call.

| subset | recall@5 | MRR | kits | tokens before | tokens after |
|---|---:|---:|---:|---:|---:|
| realistic | 0.709 | 0.729 | 10.6 | 12 767 | 1 736 |
| all | 0.829 | 0.841 | 10.7 | 12 919 | 1 720 |
| self-probe | 1.000 | 1.000 | 10.8 | 12 956 | 1 653 |
| negative | – | – | 10.8 | 13 412 | 1 838 |

The rank and curve tables were produced with a scratch script over the
same cases, calling `select_hybrid` and `app.resolver.assemble` with each
`limit` and `inline_kits`.

