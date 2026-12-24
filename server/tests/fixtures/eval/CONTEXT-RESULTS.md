# Selection results: leaving kits out by the caller's context

A caller may say in a sentence or two what the work is about. Kits made for
other domains then leave the candidates (`app.context_filter`). A catalog
only says what its domains are in prose, so everything depends on how well a
context can be matched with a domain description (`app.domain_matching`).
This page has the measurements behind that rule and its defaults, and what
the filter does to selection.

- **Date:** 2026-12-24
- **Model:** `BAAI/bge-small-en-v1.5` (fastembed 0.8.0)
- **Settings:** the defaults, `QM_DOMAIN_MIN_SCORE=-0.08`,
  `QM_DOMAIN_MAX_GAP=0.08` and `QM_DOMAIN_SURE_SCORE=0`

The two errors are not equal. A context that loses the kits of its own field
is the worse one: the agent works without the guidance it is meant to have.
A context that keeps kits of another field only gets kits it can ignore, as
it does without the filter.

## Matching contexts with domains

### The contexts

[`context-cases.yaml`](context-cases.yaml) holds 220 contexts. 152 were
written before any of them was scored:

- 48 `coding`: applications, libraries, infrastructure as code, data and
  embedded work, short and vague ones, lay wording, German, French and
  Spanish;
- 44 `other`: household, travel, teaching, law, marketing, health, sport,
  office work and more, some at companies that make software;
- 6 `network` and 4 `transit`, for the domains of the multi-domain fixture;
- 32 of four fields a catalog might also serve: `events`, `graphic-design`,
  `human-resources` and `home-cooking`;
- 18 `ambiguous` ones, reported apart, since people may disagree about them.

All but the ambiguous ones are split in two halves. The `tuning` half chose
the rule and its two settings. The `held-out` half was scored after that,
and nothing was changed afterwards.

40 more, the `later` ones, test the limit for
[unsure contexts](#unsure-contexts), and 28 `neighbours` ones test
[work between two domains](#work-between-two-domains).

### The rule

The score of a domain is the cosine similarity of the context to the closest
phrase of its description, minus that to the closest of 18 fixed everyday
fields, the one most like the domain left out. A domain matches when its
score reaches `QM_DOMAIN_MIN_SCORE` and its similarity lies at most
`QM_DOMAIN_MAX_GAP` below that of the closest domain. One further away still
matches when its score reaches `QM_DOMAIN_SURE_SCORE`, but never clearly.

The simpler rule, the similarity to the whole description with a threshold,
could not tell the two groups apart. With the public catalog's description:

| least similarity | coding lost, tuning | other kept, tuning | coding lost, held-out | other kept, held-out |
|---:|---:|---:|---:|---:|
| 0.58 | 12 of 24 | 0 of 22 | 15 of 24 | 2 of 22 |
| 0.476 | 2 of 24 | 3 of 22 | 3 of 24 | 5 of 22 |

On the tuning half, matching the context together with the task was worse than
matching the context alone.

### Results

Three catalogs have a `software-development` domain:

- **public**: the public kit catalog. Its description ends with what the
  domain is not for ("not for operating networks or infrastructure, running
  a business or a service desk, …").
- [**software-only**](software-only/catalog.toml): the same domain, described
  by short phrases for what it is for only.
- [**multi-domain**](multi-domain/README.md): three domains.

How many contexts keep the software kits:

| contexts | half | public | software-only | multi-domain |
|---|---|---:|---:|---:|
| coding | tuning | 24 of 24 | 24 of 24 | 24 of 24 |
| coding | **held-out** | **23 of 24** | **24 of 24** | **24 of 24** |
| other | tuning | 4 of 22 | 0 of 22 | 0 of 22 |
| other | **held-out** | **11 of 22** | **7 of 22** | **5 of 22** |
| four other fields | tuning | 6 of 16 | 3 of 16 | 3 of 16 |
| four other fields | **held-out** | **6 of 16** | **4 of 16** | **4 of 16** |
| network | both | 6 of 6 | 6 of 6 | 3 of 6 |
| transit | both | 3 of 4 | 3 of 4 | 0 of 4 |
| ambiguous | – | 16 of 18 | 16 of 18 | 14 of 18 |

Scores of the held-out half (minimum, quartiles, maximum):

| catalog | contexts | min | 25 % | 50 % | 75 % | max |
|---|---|---:|---:|---:|---:|---:|
| public | coding | -0.085 | 0.032 | 0.081 | 0.124 | 0.193 |
| public | other | -0.313 | -0.129 | -0.080 | -0.061 | 0.054 |
| software-only | coding | -0.063 | 0.029 | 0.078 | 0.119 | 0.193 |
| software-only | other | -0.316 | -0.172 | -0.098 | -0.080 | -0.027 |
| multi-domain | coding | -0.074 | 0.007 | 0.039 | 0.098 | 0.193 |
| multi-domain | other | -0.312 | -0.177 | -0.116 | -0.081 | -0.050 |

What this shows:

- **Coding contexts keep the coding kits.** One of the 24 held-out ones is
  lost with the public description, an iOS app, 0.005 below the limit; none
  with the other two. Several more are close to it.
- **Household contexts leave them out.** All contexts about cooking do, in
  both halves and with all three catalogs.
- **Contexts from business and technology often keep them**: hiring at a
  software company, marketing of a cloud product, a support desk, accounting,
  electronics, physics. The two groups overlap there, and the settings lean
  to the side that loses no coding kits.
- **A description says what a domain is for, in short phrases.** The one
  that also lists what it is not for attracts those very contexts.
- **A domain of its own settles most of it.** Network and transit contexts
  keep the software kits as long as software is the only domain. Once the
  catalog declares theirs, seven of the ten lose them, and the other three
  get them as unsure.

In [`other-domains`](other-domains/catalog.toml), a catalog for the four other
fields without a software domain, every one of their own 32 contexts keeps
its domain. The rule is weak in the other direction there: 47 of the 48
coding contexts keep the kits of at least one of the four domains.

What it does not show: how a description in another language, another
embedding model, or a catalog with many domains behaves. The contexts were
written for this measurement; they are not calls of real agents. The held-out
numbers rest on 24 and 22 contexts, so one context is about 4 percentage
points.

### Unsure contexts

A context whose best domain scores below `QM_DOMAIN_SURE_SCORE` keeps the kits,
but the agent is told that the fit is unclear and that it should judge. None of
these kits is inlined, and each names its fields.

The limit of `0` was read off the scores above: all seven `other` contexts that
wrongly keep the software kits lie between `-0.08` and `0`. So it needed
contexts of its own. 20 `coding` and 20 `other` ones were written after the
limit was chosen and before they were scored. Many of the `other` ones are close
to software on purpose, such as the sales team of a software company.

With **software-only**:

| contexts | half | left out | unsure | clear |
|---|---|---:|---:|---:|
| coding | tuning | 0 of 24 | 5 of 24 | 19 of 24 |
| coding | held-out | 0 of 24 | 4 of 24 | 20 of 24 |
| coding | **later** | **0 of 20** | **1 of 20** | **19 of 20** |
| other | tuning | 22 of 22 | 0 of 22 | 0 of 22 |
| other | held-out | 15 of 22 | 7 of 22 | 0 of 22 |
| other | **later** | **6 of 20** | **11 of 20** | **3 of 20** |

- **No coding context loses its kits**, and about one in seven gets them
  without the first one inlined.
- **Most wrongly kept kits come with the warning**: 18 of 21. The three others
  are the bookkeeping of a web designer, an office relocation and the design of
  a gearbox. The limit was not moved to catch them.

Whether agents follow the warning is not measured.

### Work between two domains

The first rule left out every domain beyond `QM_DOMAIN_MAX_GAP`. That is wrong
for work that belongs to two domains: a program that makes models for 3D
printers is far closer to making things than to software, and lost the software
kits. So a distant domain now stays, as unsure, when it beats the everyday
fields clearly.

[**neighbouring-domains**](neighbouring-domains/catalog.toml) has three domains
that overlap: software, system administration and making things. 28 contexts
were written for it: 14 `sysadmin`, 5 `making`, 5 `mixed` ones that belong to
two domains, and 4 `neighbour-other`. They were scored while the rule was being
changed, so they are no held-out test.

| contexts | lost a domain they belong to, before | now | got kits of another domain, before | now |
|---|---:|---:|---:|---:|
| coding | 4 of 68 | 1 of 68 | 57 of 68 | 64 of 68 |
| sysadmin | 0 of 14 | 0 of 14 | 2 of 14 | 11 of 14 |
| making | 0 of 5 | 0 of 5 | 0 of 5 | 2 of 5 |
| mixed | 3 of 5 | 0 of 5 | 0 of 5 | 3 of 5 |

- **Fewer contexts lose their own kits.** The one left is a hobby game
  described without any word about programming (`lay-game`).
- **The price is more kits to judge.** Every kit the new rule adds is unsure:
  it comes without its content, names its field and ranks last.
- Other values of the two settings lost more contexts or kept more kits, so the
  defaults stayed.

### Commands

From `server/`, for each catalog:

```bash
uv run python -m app.eval --kits-root tests/fixtures/eval/software-only \
    --contexts tests/fixtures/eval/context-cases.yaml
```

`missed` counts the contexts a domain they belong to did not match, `kept`
those another one matched, `unsure` those that no domain fits clearly.
`--json` has the matched domains and the scores of every context.

## Selection with the filter

The multi-domain fixture, `multi-domain/eval-cases.yaml`: 30 `paired` cases
(13 tasks, each asked with the context of two or three domains), 5 `cross` (a
context, but the needed kit is untagged or from another domain), 5
`no-context` and 18 self-probes (no context). Pipeline `hybrid`, settings as
in [RESULTS.md](RESULTS.md), `limit=8`, no LLM.

Besides recall and MRR, over the cases that name forbidden kits (kits of
another domain that share the task's words): `forbid@1` (the first kit, the
one `resolve_kits` inlines, is forbidden) and `ordered` (every expected kit
ranks ahead of every forbidden one).

| subset | context | recall@1 | recall@3 | MRR | forbid@1 | ordered |
|---|---|---:|---:|---:|---:|---:|
| paired | ignored | 0.317 | 0.783 | 0.585 | 0.533 | 0.400 |
| paired | **filter** | 0.717 | 0.933 | 0.861 | 0.033 | 0.933 |
| cross | ignored | 0.700 | 1.000 | 0.900 | – | – |
| cross | **filter** | 0.500 | 0.800 | 0.700 | – | – |
| no-context | either | 0.800 | 1.000 | 0.900 | – | – |
| self-probe | either | 1.000 | 1.000 | 1.000 | – | – |

- **28 of the 30 paired cases pass**, 12 with the context ignored. The two
  others have the context of an application team (`roll-back-change-sw`,
  `major-incident-sw`), and a network kit is still ahead of the expected one,
  so `network-operations` matched as well.
- **Kits of a distant domain rank last.** Without that, recall@1 of the
  paired cases was 0.583 and `ordered` 0.733. Leaving them out altogether gives 0.750 instead of 0.717, one case.
- **One cross case loses its kit**: in `rest-endpoint-for-network-team`, the
  network team asks for a REST endpoint and the software kits are left out.
  The response names the domain and the number of its kits, so the agent can
  call again with a context that says so.
- **The LLM rerank is not measured.** It gets the context and the kits that
  stayed (unit-tested), but no LLM runs here.

```bash
uv run python -m app.eval --kits-root tests/fixtures/eval/multi-domain \
    --selection tests/fixtures/eval/multi-domain/eval-cases.yaml \
    --pipeline hybrid
```

Without a context, selection is what it was before contexts existed: the same
kits in the same order with the same scores, for the 84 cases of
`description-selection-cases.yaml` over the public catalog and the 40 tasks
of the multi-domain cases.
