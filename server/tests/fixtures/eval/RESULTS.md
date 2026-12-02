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

The cosine-floor row adds `QM_SELECTION_MIN_SCORE=0.55 --pipeline hybrid`.

## Results

| pipeline | subset | recall@1 | recall@3 | recall@5 | recall@all | precision@3 | precision@5 | MRR | miss@5 | kits | tokens |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| traits | realistic | 0.154 | 0.293 | 0.450 | 0.682 | 0.124 | 0.116 | 0.325 | 0.463 | 10.7 | 13 291 |
| hybrid | realistic | 0.557 | 0.664 | 0.709 | 0.791 | 0.279 | 0.182 | 0.729 | 0.194 | 10.6 | 12 767 |
| hybrid, min 0.55 | realistic | 0.557 | 0.679 | 0.709 | 0.776 | 0.289 | 0.182 | 0.725 | 0.194 | 9.7 | 11 620 |
| traits | all | 0.126 | 0.260 | 0.405 | 0.629 | 0.102 | 0.097 | 0.272 | 0.544 | 10.8 | 13 288 |
| hybrid | all | 0.740 | 0.803 | 0.829 | 0.877 | 0.301 | 0.190 | 0.841 | 0.114 | 10.7 | 12 919 |
| hybrid, min 0.55 | all | 0.740 | 0.811 | 0.829 | 0.868 | 0.307 | 0.190 | 0.838 | 0.114 | 9.9 | 11 914 |
| traits | self-probe | 0.085 | 0.213 | 0.340 | 0.553 | 0.071 | 0.068 | 0.197 | 0.660 | 10.9 | 13 280 |
| hybrid | self-probe | 1.000 | 1.000 | 1.000 | 1.000 | 0.333 | 0.200 | 1.000 | 0.000 | 10.8 | 12 956 |
| traits | negative | – | – | – | – | – | – | – | – | 10.5 | 13 298 |
| hybrid | negative | – | – | – | – | – | – | – | – | 10.8 | 13 412 |
| hybrid, min 0.55 | negative | – | – | – | – | – | – | – | – | 7.9 | 10 117 |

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

## Negatives and a score floor

Top cosine similarity per case: positives 0.518 to 0.927 (median 0.709),
negatives 0.468 to 0.684 (median 0.622). The ranges overlap, so no floor
separates them cleanly:

| floor | realistic recall@5 | realistic kits | negative kits | negatives empty |
|---:|---:|---:|---:|---:|
| none | 0.709 | 8.0 | 8.0 | 0.00 |
| 0.55 | 0.709 | 7.1 | 5.0 | 0.24 |
| 0.60 | 0.612 | 3.8 | 2.6 | 0.41 |
| 0.65 | 0.470 | 1.3 | 0.5 | 0.71 |

(Retrieved kits only; `always_select` kits come on top.) `0.55` trims
about a third of the kits for unrelated tasks at no recall cost and is
available as `QM_SELECTION_MIN_SCORE`, unset by default: the value is
specific to the embedding model and this catalog. Dropping unrelated
candidates is the LLM rerank's job.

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

