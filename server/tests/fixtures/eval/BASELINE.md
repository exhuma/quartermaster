# Selection baseline: trait-based `resolve_kits`

The yardstick for replacing trait-based selection with retrieval over
skill descriptions. A new pipeline replaces `traits` only if it beats
these numbers on the same corpus and catalog.

- **Date:** 2026-12-02
- **Catalog:** github.com/exhuma/ai-instruction-kits, commit `209b815`
  (45 kits, 48 kit majors)
- **Corpus:** `description-selection-cases.yaml` (67 realistic, 17
  negative) plus 47 self-probes, one per kit major with a distinct
  summary (the two majors of `module-http-middleware-hardening` share
  one): 131 cases
- **Engine:** `embedding` for all 131 cases (fastembed 0.8.0,
  `BAAI/bge-small-en-v1.5`, the production default); no LLM engine
- **Tokens:** tiktoken `cl100k_base`

Command (from `server/`, catalog cloned to `/tmp/qm-catalog`):

```bash
QM_KEYCLOAK_URL=https://auth.example.test QM_KEYCLOAK_REALM=t \
QM_RESOURCE_BASE_URL=http://localhost:8000 \
uv run python -m app.eval --kits-root /tmp/qm-catalog/kits \
    --selection tests/fixtures/eval/description-selection-cases.yaml
```

## Results, pipeline `traits`

| subset     | recall@1 | recall@3 | recall@5 | recall@all | precision@3 | precision@5 |   MRR | miss@5 | kits | tokens |
|------------|---------:|---------:|---------:|-----------:|------------:|------------:|------:|-------:|-----:|-------:|
| all        |    0.126 |    0.260 |    0.405 |      0.629 |       0.102 |       0.097 | 0.272 |  0.544 | 10.8 | 13 288 |
| realistic  |    0.154 |    0.294 |    0.450 |      0.682 |       0.124 |       0.116 | 0.325 |  0.463 | 10.7 | 13 291 |
| self-probe |    0.085 |    0.213 |    0.340 |      0.553 |       0.071 |       0.068 | 0.197 |  0.660 | 10.9 | 13 280 |
| negative   |        – |        – |        – |          – |           – |           – |     – |      – | 10.5 | 13 298 |

`kits` is the mean number of kits delivered (`limit=8` plus
`always_select` kits) and `tokens` the mean size of that response. Recall
and precision are over the 114 cases that expect a kit.

## Observations

- Every case, negatives included, gets about 11 kits and 13 k tokens;
  no negative comes back empty. Size does not depend on the task.
- 37 of 114 positive cases never receive an expected kit at all.
- The top rank is dominated by broad stack kits: `module-fastapi` is
  first for 35 cases, `stack-fastapi-vuetify` for 30,
  `module-python-library` for 24.
- With embeddings disabled (lexical floor), `traits` scores recall@5
  0.475 and MRR 0.328 overall (realistic recall@5 0.420): the lexical
  floor does better on self-probes, which reuse kit wording, and worse
  on realistic tasks.

## Limits of this measurement

- One labeller, labels set by reading the kits; no second opinion.
- The realistic tasks never expect 14 kits (logging, telemetry,
  twelve-factor, release metadata and others); only their self-probes
  cover them.
- Token sizes offer the first eight on-demand sections in kit order
  instead of ranking them against the task, and assume a fresh MCP
  session (no dedup).
- Self-probes come from the summaries a description-based pipeline
  will index, so they favour such pipelines; compare on `realistic`
  first.
