# Evaluating kits

Quartermaster resolves a task to kits by matching the task text against the
kits' **descriptions** (name, summary, section titles and glosses). *Evaluation* measures how well that works
for your catalog: is each kit reachable for the tasks it should serve, does one
kit block or steal another's resolution, and did a change you just made improve
or regress things?

Evaluation is **domain-agnostic**. It reads whatever kits your catalog contains
and needs no knowledge of your domain — a catalog of baking kits is evaluated
exactly like one of software kits. Nothing domain-specific ships with the
server; the kits (and any cases you author) define the domain.

## Why you evaluate a folder, not a server

Resolution is *relative to the catalog being evaluated*: a task is scored
against the kits that are present. A kit that is not in the catalog cannot be
selected. So you evaluate the **folder that contains the kits** — your
working checkout, including kits you have not deployed yet — not a remote server
that does not have them.

`QM_KITS_ROOT` (or `--kits-root`) points the evaluation at that folder, and the
folder *is* the catalog for the run.

## Running it

From a checkout of the server (or its container image), point the CLI at your
kit folder:

```console
$ QM_KITS_ROOT=/path/to/kit-catalog python -m app.eval
$ python -m app.eval --kits-root /path/to/kit-catalog   # equivalent
```

With the published container image and no local Python:

```console
$ docker run --rm --cpus 2 --memory 2g -v "/path/to/kit-catalog:/data/kits" \
    -e QM_KITS_ROOT=/data/kits \
    ghcr.io/exhuma/quartermaster:alpha python -m app.eval
```

The run is resource-heavy — it loads an embedding model and runs the
selection for every kit. The `--cpus 2 --memory 2g` flags cap that as a safety measure; raise
or drop them if you want to give the run full power. In a terminal the CLI shows
a live progress bar during the run and a summary report at the end; when its
output is piped or redirected it falls back to plain text.

The **first case** pays a one-time cost: loading the embedding model into
memory, which can take tens of seconds before the progress bar starts moving.
That pause is the model warming up, not a hang — later cases are fast.

Useful flags:

- `--cases {catalog,authored,all}` — which probes to run (default `all`).
- `--limit N` — cap the number of cases for a quick smoke run.
- `--json` — emit the machine-readable report instead of the text summary.
- `--baseline before.json` — diff this run against a saved report
  (see [Evaluating a change](#evaluating-a-change)).

The command exits non-zero when any case fails, so it doubles as a CI gate.

You can also let a coding agent drive it: fetch the `catalog_evaluation` prompt
from Quartermaster (a step-by-step runbook) and ask the agent to run the
evaluation against your kit folder and interpret the report.

## The two kinds of probe

- **Catalog-derived** — one self-probe per kit major (ids
  `self-probe::<kit>@<vN>`). The task text is written from the major's
  `index.toml` `summary`, and the case expects that kit back. This gives
  complete per-kit coverage with no authoring.
- **Authored** — natural-language tasks you write in an
  [`eval-cases.yaml`](#eval-cases) at the catalog root, in your own domain's
  words, with the kits you expect. Optional, but the best way to test how real
  user phrasing resolves.

Each case runs through the real selection with the same default `limit` as
`resolve_kits` (8, plus mandatory kits).

## What the report tells you

Each section names a distinct failure mode.

- **Failing cases** — a case that did not meet its expectation. A finding
  fails its case: `missing-kit` (an expected kit was not selected, for a
  self-probe: the kit did not select itself), `forbidden-kit` (a kit the case
  forbids was selected), or `engine-drift` (selection ran on something other
  than `hybrid` or `hybrid+rerank`, for example BM25 only because embeddings
  were unavailable).
- **Cross-kit interference** (`interference_tally`) — one kit out-ranking
  another on the other kit's own self-probe. This is how a new or edited kit
  steals selection from a sibling.
- **Engine drift** — the cases that ran on a weaker engine than expected.

The report also carries `totals` and the per-case results. The interference
table matters even when every case passes: it reveals kits that shadow a
sibling.

(eval-cases)=

## Authoring `eval-cases.yaml`

Drop a file named `eval-cases.yaml` at the **root of your kit catalog** (next to
the kit directories — it does not clash with kit discovery). Each case is a task
plus the kits its selection should and should not contain:

```yaml
cases:
  - id: sourdough-proofing
    task: How do I proof a sourdough loaf overnight?
    kits_include: [kit-sourdough]      # kit that must be recommended
    kits_forbid: [kit-cakes]           # kit that must NOT be (optional)

  - task: What frosting holds up on a layered cake?
    kits_include: [kit-cakes]
```

Every field except `task` is optional (`id` defaults to a generated one).
A case may also set `context`: what the work is about, passed to the
selection with the task, as an agent passes `context` to `resolve_kits`. Run
authored cases alone with `--cases authored`, or together with the per-kit
probes using `--cases all`.

### Cases with a context

A catalog with [domains](authoring-kits.md#domains-kits-for-different-fields)
needs the same task asked from several contexts. Write a **paired case**: one
task, one case per context, each expecting the kit of its own domain and
forbidding the kits of the others:

```yaml
cases:
  - id: deploy-service-app-team
    task: Deploy a new user-service to handle incoming requests
    context: We build and run the web shop of an online bookstore, a FastAPI backend with a PostgreSQL database.
    kits_include: [web-api-service]
    kits_forbid: [service-provisioning]

  - id: deploy-service-network-team
    task: Deploy a new user-service to handle incoming requests
    context: Network team of an internet provider. We provision customer internet access and VPNs.
    kits_include: [service-provisioning]
    kits_forbid: [web-api-service]
```

Add cases where a context is given but the needed kit is untagged (the context
must not remove it), and cases without a
context. The selection comparison (`--selection`, see
[Comparing selection pipelines](#comparing-selection-pipelines)) reports two
more figures over the cases that forbid kits:

- `forbid@1`: the share of cases whose first kit, the one `resolve_kits`
  inlines, is a forbidden kit. Lower is better.
- `ordered`: the share of cases where every expected kit ranks ahead of every
  forbidden kit. Higher is better. A paired case passes when it is ordered.

The default run of `python -m app.eval` is stricter: it fails a case when a
forbidden kit is delivered at all. A context leaves out the kits of other
domains, so paired cases can pass there too, unless the context fits both
domains.

To measure the domains alone, list contexts with the domains they belong to and
run `python -m app.eval --kits-root . --contexts contexts.yaml`:

```yaml
cases:
  - id: shop-api
    kind: coding
    split: tuning
    domains: [software-development]
    context: Building a Python web API for a small shop.
  - id: dinner
    kind: household
    split: tuning
    domains: []
    context: Planning meals and shopping for a private household.
```

`kind` and `split` are labels of your choice; every case needs both. The report
groups by them and counts the contexts that missed their domain and those that
matched another one. A missed domain is the worse error: the agent loses
kits it needs. If it happens, add a phrase to the domain's description that is
close to these contexts. `unsure` counts the contexts that no domain fits
clearly: their agents are told to judge. The run always exits 0.

A fixture catalog
with three domains and these cases is in the repository under
`server/tests/fixtures/eval/multi-domain/`.

## How authors use it

### Authoring a new kit

Add the kit to your folder and run `python -m app.eval --kits-root .`. Check
that its self-probe selects it (no `missing-kit`) and that it did not displace a
sibling. Add an authored case for a realistic task and confirm it recommends the
new kit.

### Reviewing an existing catalog

Run `--cases all` over the whole folder and read the interference section: it
reveals kits that shadow one another, independent of any single kit you are
working on.

### Evaluating a change

An edit's impact is a *comparison*, so capture a baseline, edit, then diff:

```console
$ python -m app.eval --kits-root . --json > before.json
# ...edit a kit summary or its section glosses...
$ python -m app.eval --kits-root . --baseline before.json
```

The diff names cases that started or stopped failing, kits whose own probe
stopped or started selecting them, rank shifts in a kit's own self-probe, and
cases that were added or removed. It exits non-zero on a regression.

### Full-catalog side-effect review

Reviewing "does adding or changing this kit hurt the rest?" is the same run:
`--cases all` plus the interference tally names every kit that a
higher-ranking sibling now displaces.

## Iterating on a kit's descriptions

When a probe fails, the fix is almost always in the kit's descriptions:

- A kit **not selecting itself** needs a `summary` that says what the kit is
  for, in the words of the tasks it should serve, and section `title`/`gloss`
  lines that name its topics.
- **Interference** means two kits read too alike — sharpen each kit's `summary`
  so the tasks each one serves are distinct.

Re-run after each change until the failing cases are gone.

## Comparing selection pipelines

`--selection CASES` compares the pipelines `hybrid` and `hybrid+rerank` on a
cases file (recall@k, precision@k, MRR, miss@5 and response tokens). It is a
measurement, not a gate, and always exits 0. `--pipeline` limits the run to
named pipelines (repeatable) and `--no-self-probes` skips the per-kit-major
self-probes. The maintained corpus and the measurement behind description-based
selection are in the repository under `server/tests/fixtures/eval/`
([results](https://github.com/exhuma/quartermaster/blob/main/server/tests/fixtures/eval/RESULTS.md),
[baseline](https://github.com/exhuma/quartermaster/blob/main/server/tests/fixtures/eval/BASELINE.md)).

## Evaluating a running catalog

A deployed Quartermaster instance can evaluate the catalog it currently serves,
for health monitoring:

- The **`evaluate_catalog` MCP tool** — one call returns the report. This is the
  convenient path for an agent connected to a running instance (including a
  local or staging one pointed at your working folder).
- **`POST /api/eval/resolution`** starts an asynchronous job;
  `GET /api/eval/resolution/{job_id}` polls it for the report. Suited to
  dashboards and CI against a running service.

Every signed-in user can start an evaluation. It covers the kits this user may
see, and only this user can read the result.

Use those for a *deployed* catalog's health. For kits you are still authoring,
use the local run above — only it sees the not-yet-deployed kits.

See also [Authoring kits](authoring-kits.md) for the description fields
(`summary`, section `title` and `gloss`) this guide refers to.
