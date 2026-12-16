# Selection results: caller context and domain tags

One deployment may serve kits for several domains. The task text alone
does not pick the right kit there: "Deploy a new user-service to handle
incoming requests" needs a web-API kit in an application team and a
service-provisioning kit in a service provider's network team. The caller
therefore passes a short free-text context (what the project or team
does), and kits carry domain tags.

- **Date:** 2026-12-16
- **Catalog:** the [multi-domain fixture](multi-domain/README.md): 18 kits,
  five per domain (`software-development`, `network-operations`,
  `transit-operations`) and three untagged
- **Corpus:** `multi-domain/eval-cases.yaml`: 30 `paired` cases (13 tasks,
  each asked with the context of two or three domains), 5 `cross` (a
  context, but the needed kit is untagged or from another domain), 5
  `no-context`; plus 18 self-probes (no context): 58 cases
- **Pipeline:** `hybrid`, settings as in [RESULTS.md](RESULTS.md):
  `BAAI/bge-small-en-v1.5` (fastembed 0.8.0), BM25 (`bm25s` 0.3.17), RRF
  `k = 60`, `limit=8`, no LLM
- **Metrics** (`app/eval/selection.py`): besides recall and MRR, over the
  cases that name forbidden kits, `forbid@1` (the first kit, the one
  `resolve_kits` inlines, is forbidden) and `ordered` (every expected kit
  ranks ahead of every forbidden kit). A paired case **passes** when it is
  `ordered`. Selection delivers `limit` kits and never filters, so a
  forbidden kit being delivered at all is no failure.

Command (from `server/`):

```bash
QM_OIDC_ISSUER=https://auth.example.test QM_OIDC_AUDIENCE=t \
QM_RESOURCE_BASE_URL=http://localhost:8000 \
uv run python -m app.eval --kits-root tests/fixtures/eval/multi-domain \
    --selection tests/fixtures/eval/multi-domain/eval-cases.yaml \
    --pipeline hybrid
```

## Before: the context is ignored

The eval passes each case's context to `select_hybrid`, which only shows
it to the LLM rerank (none here), so the ranking is the task's alone.

| subset | cases | recall@1 | recall@3 | MRR | forbid@1 | ordered |
|---|---:|---:|---:|---:|---:|---:|
| paired | 30 | 0.317 | 0.783 | 0.585 | 0.533 | 0.400 |
| cross | 5 | 0.700 | 1.000 | 0.900 | – | – |
| no-context | 5 | 0.800 | 1.000 | 0.900 | – | – |
| self-probe | 18 | 1.000 | 1.000 | 1.000 | – | – |

- 18 of the 30 paired cases fail: a kit of another domain ranks ahead of
  the expected one, and in 16 cases it is the inlined first kit. Each
  task gets one ranking whatever the context, so at most one context of a
  pair can win.
- The self-probes all pass: the kits are distinct by their descriptions;
  the failures come from tasks that use the shared words only.
- Two paired cases miss the expected kit in the top 5 (`roll-back-change-sw`
  and `go-live-date-sw`): the task's words fit other domains better.
