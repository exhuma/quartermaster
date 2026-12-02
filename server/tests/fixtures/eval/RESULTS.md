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

## Observations

- On realistic tasks, hybrid retrieval alone beats the trait baseline:
  recall@5 0.709 vs 0.450, MRR 0.729 vs 0.325, miss@5 0.194 vs 0.463.
- Self-probes are trivial for hybrid (1.000): they are derived from the
  summaries it indexes. Judge on `realistic`.
- Response size barely moves: both deliver `limit=8` kits plus the three
  `always_select` kits. Smaller responses need a smaller `limit`, a score
  floor or the LLM rerank dropping candidates; the ranking quality above
  is what makes a smaller `limit` safe (recall@3 0.664).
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
