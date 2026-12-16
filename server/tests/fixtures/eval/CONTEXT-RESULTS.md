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
  `k = 60`, `limit=8`, no LLM; after the change also
  `QM_DOMAIN_MIN_SCORE=0.62` and `QM_DOMAIN_BOOST_WEIGHT=0.025` (the
  defaults)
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

`QM_DOMAIN_BOOST_WEIGHT=0` turns the boost off; `QM_EMBEDDINGS_ENABLED=false`
runs on keywords alone (engine `bm25`).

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

## After: the context boosts the kits of its domain

The context is matched against the domain descriptions
(`app.domains.match_domains`). The kits tagged with a matched domain form
one more ranked list in the reciprocal rank fusion, before the candidate
cut (`app.retrieval`): the list ranks them in their fused order, and the
kit at list rank *d* gains `w × L / (60 + d)`, where *w* is
`QM_DOMAIN_BOOST_WEIGHT` and *L* the number of task rankings (2 with
embeddings, 1 without). No kit is removed and no other kit's score changes.

### Matching the context to a domain

Cosine similarity of each context to each domain text (id words and
description), `bge-small`:

| context | network-operations | software-development | transit-operations |
|---|---:|---:|---:|
| sw-shop | 0.504 | **0.678** | 0.496 |
| sw-bank | 0.541 | **0.661** | 0.545 |
| net-isp | **0.771** | 0.606 | 0.556 |
| net-noc | **0.748** | 0.540 | 0.599 |
| tr-plan | 0.594 | 0.522 | **0.850** |
| tr-control | 0.586 | 0.480 | **0.724** |
| "Python web app." | 0.511 | **0.631** | 0.442 |
| "ISP network team." | **0.719** | 0.556 | 0.572 |
| a family bakery | 0.448 | 0.456 | 0.433 |
| an open-source SNMP library | 0.539 | 0.613 | 0.493 |
| a telecom operator's billing system | **0.635** | **0.633** | 0.558 |
| a national railway's engineering team | 0.595 | 0.559 | **0.677** |

Bold: a match at the threshold `0.62`. Every fixture context matches its
own domain and no other: the lowest right score is 0.631, the highest
wrong one 0.606. The margins are thin, so the value belongs to the
embedding model and the domain descriptions, like `QM_SELECTION_MIN_SCORE`;
the selection reports the matched domains with their scores. The telco
billing team matches both domains it straddles, and the SNMP library none.

Without embeddings, the domain with the best BM25 score against the context
matches; it is the right one for all six fixture contexts.

### Hybrid, boost on and off

Boost off (`QM_DOMAIN_BOOST_WEIGHT=0`) gives the "Before" table, case for
case. With the default boost:

| subset | cases | recall@1 | recall@3 | MRR | forbid@1 | ordered |
|---|---:|---:|---:|---:|---:|---:|
| paired | 30 | 0.500 | 0.850 | 0.704 | 0.367 | 0.533 |
| cross | 5 | 0.300 | 1.000 | 0.700 | – | – |
| no-context | 5 | 0.800 | 1.000 | 0.900 | – | – |
| self-probe | 18 | 1.000 | 1.000 | 1.000 | – | – |

Over all 58 cases recall@1 goes from 0.603 to 0.664 and MRR from 0.768 to
0.812.

### Keywords alone (`bm25`), boost off and on

| subset | cases | recall@1 | recall@3 | MRR | forbid@1 | ordered |
|---|---:|---:|---:|---:|---:|---:|
| paired, off | 30 | 0.283 | 0.500 | 0.479 | 0.567 | 0.333 |
| paired, on | 30 | 0.400 | 0.633 | 0.576 | 0.400 | 0.400 |
| cross, off | 5 | 0.600 | 0.900 | 0.900 | – | – |
| cross, on | 5 | 0.100 | 1.000 | 0.567 | – | – |

No-context cases and self-probes are unchanged (MRR 0.900 and 1.000).

### Choosing the weight

| weight | hybrid: paired ordered | hybrid: cross recall@1 | hybrid: new first kit was | bm25: paired ordered | bm25: cross recall@1 | bm25: new first kit was |
|---:|---:|---:|---|---:|---:|---|
| 0 | 0.400 | 0.700 | – | 0.333 | 0.600 | – |
| 0.015 | 0.433 | 0.700 | #2–#3 | 0.333 | 0.600 | none |
| **0.025** | 0.533 | 0.300 | #2–#3 | 0.400 | 0.100 | #2 |
| 0.05 | 0.800 | 0.300 | #2–#4 | 0.733 | 0.100 | #2–#4 |
| 0.1 | 0.867 | 0.300 | #2–#5 | 0.800 | 0.100 | #2–#6 |

"New first kit was": the task-only ranks of the kits the boost made first
(over the 35 cases with a context). The default `0.025` is the largest
weight that only swaps the first kit with the task's second or third: kits
that fit the task about as well (in the hybrid runs, the new first kit's
cosine is at most 0.09 below the old one's). From `0.05` on, kits that fit
the task barely get ahead of kits that fit it well: in
`tidy-history-for-transit-team`, `disruption-management` (cosine 0.565)
passes `version-control` (0.667); at `0.1`, `database-migrations` (0.501,
fourth) becomes the first kit of `go-live-date-sw` over
`timetable-release` (0.649).

### The public corpus, without context

`description-selection-cases.yaml` over the public catalog (132 cases with
self-probes, pipelines `hybrid` and `hybrid+rerank`) gives the same result
as before the change for every case: the same top 5, first-hit rank, kit
count and token count. The public catalog declares no domains and its
cases carry no context.

### What the boost does not do

- **Half the paired cases still fail at the default** (14 of 30 hybrid,
  18 of 30 keywords alone). Reciprocal rank fusion keeps ranks, not scores:
  near the top, neighbouring fused scores differ by about 0.0005 (hybrid),
  so any weight that moves a paired case's expected kit from second to
  first also moves a tagged runner-up past an untagged or other-domain
  first kit that fits the task better. The `cross` cases show this cost:
  of the four whose first kit was an expected one, two (hybrid) and three
  (keywords alone) lose it to a kit of the context's domain, though every
  expected kit stays in the top 3.
- **A kit without a keyword match stays behind.** Its fused score is about
  half (embedding rank only), which no weight that keeps barely fitting
  kits in place can make up: `net-change-window` in `monday-release-net`
  stays fifth.
- **The LLM rerank is not measured.** It gets the context and each
  candidate's domain tags (`name [domain]: description`; unit-tested), but
  no LLM runs here, and the eval's stub rerank keeps the fused order.
