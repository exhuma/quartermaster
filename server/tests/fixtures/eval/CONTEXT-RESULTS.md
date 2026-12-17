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
  `QM_DOMAIN_MIN_SCORE=0.58`, `QM_DOMAIN_MAX_GAP=0.05` and
  `QM_DOMAIN_BOOST_WEIGHT=0.05` (the defaults)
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

## After: the context boosts the kits that fit it

The context is matched against the domain descriptions
(`app.domains.match_domains`). When it matches a domain, the kits that fit
the context form one more ranked list in the reciprocal rank fusion, before
the candidate cut (`app.retrieval`): the kits tagged with a matched domain,
and the untagged kits, which fit every domain. The list keeps their fused
order, and the kit at list rank *d* gains `w × L / (60 + d)`, where *w* is
`QM_DOMAIN_BOOST_WEIGHT` and *L* the number of task rankings (2 with
embeddings, 1 without). So a kit in the list never passes another kit in
the list: the boost only lets kits that fit the context pass kits made for
other domains only. No kit is removed. Reasons name the matched domain
(`domain:<id>`), or `domain:*` for an untagged kit.

This is the second rule measured. The first one boosted only the tagged
kits; its numbers, and why it was replaced, are at the end.

### Matching the context to a domain

Cosine similarity of each context to each domain text (id words and
description), `bge-small`: the six fixture contexts, then probes written
for this measurement:

| context | network-operations | software-development | transit-operations | should match |
|---|---:|---:|---:|---|
| sw-shop | 0.504 | **0.678** | 0.496 | software |
| sw-bank | 0.541 | **0.661** | 0.545 | software |
| net-isp | **0.771** | 0.606 | 0.556 | network |
| net-noc | **0.748** | 0.540 | 0.599 | network |
| tr-plan | 0.594 | 0.522 | **0.850** | transit |
| tr-control | 0.586 | 0.480 | **0.724** | transit |
| "Python web app." | 0.511 | **0.631** | 0.442 | software |
| "ISP network team." | **0.719** | 0.556 | 0.572 | network |
| "Mobile app developers." | 0.510 | **0.700** | 0.535 | software |
| a city's tram operator | 0.523 | 0.407 | **0.750** | transit (network too) |
| data-centre network engineers | **0.708** | 0.611 | 0.602 | network |
| a national railway's engineering team | 0.595 | 0.559 | **0.677** | transit |
| a telecom operator's billing system | **0.635** | **0.633** | 0.558 | software (network too) |
| an open-source SNMP library | 0.539 | **0.613** | 0.493 | software, network or none |
| a family bakery | 0.448 | 0.456 | 0.433 | none |
| a dental practice | 0.459 | 0.395 | 0.423 | none |
| an organic farm | 0.458 | 0.474 | 0.403 | none |
| a law firm | 0.528 | 0.525 | 0.475 | none |
| a marketing agency | 0.502 | 0.504 | 0.515 | none |

Bold: a match. A domain matches when its cosine reaches
`QM_DOMAIN_MIN_SCORE` (`0.58`) and lies at most `QM_DOMAIN_MAX_GAP`
(`0.05`) below the best domain's (`app.domains.MatchRule`). Every context
matches what it should: the telecom billing team both domains it
straddles (0.002 apart), the contexts outside every domain none. The
margins:

- **Floor:** 0.051 below the lowest right score (0.631, "Python web
  app.") and 0.052 above the best score of a context outside every domain
  (0.528, the law firm).
- **Gap:** 0.033 below the smallest distance from a single-domain
  context's own domain to the next one (0.083, the railway). Every wrong
  domain above the floor is at least that far below the best.

The values belong to the embedding model and the domain descriptions, like
`QM_SELECTION_MIN_SCORE`; the selection reports the matched domains with
their scores. Floors from 0.55 to 0.6 with gaps from 0.03 to 0.05 match
these contexts just as well.

The first rule had one absolute threshold, `0.62`. It matched the same
domains for the six fixture contexts, so the eval results below are the
same under either rule, case for case, and it matched every probe right
(the SNMP library none). But its margins were 0.011 above (the lowest
right score, 0.631) and 0.009 below (the highest wrong one: the
data-centre network engineers to `software-development`, 0.611). In
absolute terms a context often comes close to a domain that is not its
own; measured against its own domain, it stays clearly further away.

Without embeddings, the domain with the best BM25 score against the context
matches; it is the right one for all six fixture contexts.

### Hybrid, boost on and off

Boost off (`QM_DOMAIN_BOOST_WEIGHT=0`) gives the "Before" table, case for
case. With the default boost:

| subset | cases | recall@1 | recall@3 | MRR | forbid@1 | ordered |
|---|---:|---:|---:|---:|---:|---:|
| paired | 30 | 0.717 | 0.883 | 0.847 | 0.100 | 0.833 |
| cross | 5 | 0.500 | 1.000 | 0.800 | – | – |
| no-context | 5 | 0.800 | 1.000 | 0.900 | – | – |
| self-probe | 18 | 1.000 | 1.000 | 1.000 | – | – |

Over all 58 cases recall@1 goes from 0.603 to 0.793 and MRR from 0.768 to
0.895. 25 of the 30 paired cases pass (12 before). One `cross` case loses
its first kit: `rest-endpoint-for-network-team`, where the network team
asks for a REST endpoint and `net-service-provisioning` (cosine 0.590)
passes `web-api-service` (0.678), a kit of another domain; it stays
second. The cases whose needed kit is untagged keep it where it was.

### Keywords alone (`bm25`), boost off and on

| subset | cases | recall@1 | recall@3 | MRR | forbid@1 | ordered |
|---|---:|---:|---:|---:|---:|---:|
| paired, off | 30 | 0.283 | 0.500 | 0.479 | 0.567 | 0.333 |
| paired, on | 30 | 0.617 | 0.750 | 0.744 | 0.033 | 0.800 |
| cross, off | 5 | 0.600 | 0.900 | 0.900 | – | – |
| cross, on | 5 | 0.600 | 1.000 | 0.900 | – | – |

No-context cases and self-probes are unchanged (MRR 0.900 and 1.000). In
`cross`, `rest-endpoint-for-network-team` loses its first kit as above,
and `readme-for-network-team` gains it: the untagged `documentation-writing`
passes `disruption-management`, a transit kit.

### Choosing the weight

| weight | hybrid: paired ordered | hybrid: cross recall@1 | hybrid: new first kit was | bm25: paired ordered | bm25: cross recall@1 | bm25: new first kit was |
|---:|---:|---:|---|---:|---:|---|
| 0 | 0.400 | 0.700 | – | 0.333 | 0.600 | – |
| 0.015 | 0.467 | 0.700 | #2–#3 | 0.333 | 0.600 | none |
| 0.025 | 0.567 | 0.500 | #2–#3 | 0.400 | 0.600 | #2 |
| **0.05** | 0.833 | 0.500 | #2–#3 | 0.800 | 0.600 | #2–#4 |
| 0.1 | 0.900 | 0.500 | #2–#5 | 0.867 | 0.600 | #2–#6 |
| 0.2 | 0.900 | 0.500 | #2–#5 | 0.900 | 0.600 | #2–#6 |

"New first kit was": the task-only ranks of the kits the boost made first
(over the 35 cases with a context). The default `0.05` gets most of the
gain while the new first kit is still the task's second or third (hybrid),
at most 0.09 below the passed kit in cosine. Above it, the last paired
cases pass only by lifting kits from the task's fourth or fifth place: at
`0.1`, `database-migrations` (cosine 0.501) becomes the first kit of
`go-live-date-sw`.

### The public corpus, without context

`description-selection-cases.yaml` over the public catalog (132 cases with
self-probes, pipelines `hybrid` and `hybrid+rerank`) gives the same result
as before the change for every case: the same top 5, first-hit rank, kit
count and token count. The public catalog declares no domains and its
cases carry no context.

### What the boost does not do

- **Five paired cases still fail** (six with keywords alone). In three
  (`monday-release-net`, `go-live-date-sw`, `incident-runbook-tr`), the
  expected kit has no keyword match: its fused score is about half
  (embedding rank only), which no weight that keeps barely fitting kits in
  place makes up (`net-change-window` in `monday-release-net` stays fifth).
  In the other two the expected kit fits the task weakly (cosine 0.497 in
  `roll-back-change-sw`, 0.565 in `new-route-sw`), and the boost lifts it
  to fifth and second only.
- **A kit of another domain that the task needs can lose first place** to
  a kit of the context's domain that fits the task almost as well, as in
  `rest-endpoint-for-network-team`. It stays in the top 3.
- **The LLM rerank is not measured.** It gets the context and each
  candidate's domain tags (`name [domain]: description`; unit-tested), but
  no LLM runs here, and the eval's stub rerank keeps the fused order.

## Record: the first rule, tagged kits only

The first rule put only the kits tagged with a matched domain in the
domain list, so untagged kits got no push. Its default was `0.025`, the
largest weight that only swapped the first kit with the task's second or
third:

| subset | cases | recall@1 | recall@3 | MRR | forbid@1 | ordered |
|---|---:|---:|---:|---:|---:|---:|
| paired | 30 | 0.500 | 0.850 | 0.704 | 0.367 | 0.533 |
| cross | 5 | 0.300 | 1.000 | 0.700 | – | – |
| paired, `bm25` | 30 | 0.400 | 0.633 | 0.576 | 0.400 | 0.400 |
| cross, `bm25` | 5 | 0.100 | 1.000 | 0.567 | – | – |

| weight | hybrid: paired ordered | hybrid: cross recall@1 | hybrid: new first kit was | bm25: paired ordered | bm25: cross recall@1 |
|---:|---:|---:|---|---:|---:|
| 0.015 | 0.433 | 0.700 | #2–#3 | 0.333 | 0.600 |
| 0.025 | 0.533 | 0.300 | #2–#3 | 0.400 | 0.100 |
| 0.05 | 0.800 | 0.300 | #2–#4 | 0.733 | 0.100 |
| 0.1 | 0.867 | 0.300 | #2–#5 | 0.800 | 0.100 |

It could not hold both goals. Reciprocal rank fusion keeps ranks, not
scores: near the top, neighbouring fused scores differ by about 0.0005
(hybrid). Any weight that moved a paired case's expected kit from second
to first also moved a tagged runner-up past an untagged first kit that fit
the task better: `timetable-release` (cosine 0.618) passed `version-control`
(0.667) in `tidy-history-for-transit-team` at the default, and from `0.05`
`disruption-management` (0.565) did too. Untagged kits fit every domain, so
the second rule boosts them as well; then the boost only reorders kits for
the context against kits for other domains.
