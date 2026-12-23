# Catalog evaluation (`app.eval`)

In-process, **domain-agnostic** evaluation of kit *selection quality* for
whatever catalog an instance (or a local folder) serves. It runs a corpus of
tasks through the real selection path and scores the outcome, so kit authors
can judge coverage and hit rate and see one kit displacing another.

> **Author guide:** [`docs/user/evaluating-kits.md`](../../../docs/user/evaluating-kits.md)
> is the authoritative, task-oriented documentation. This README is a
> code-level quick reference.

## Model

The active kit root **is** the catalog, so this evaluates not-yet-deployed kits
in any domain — retrieval runs over whatever kits the folder contains. Nothing
domain-specific ships here; only the code.

Corpus sources (`corpus.py`):
- **catalog-derived** — one self-probe per kit major, a task written from the
  major's summary (`corpus.self_probe_text`), expecting that kit.
- **authored** — an optional `eval-cases.yaml` at the catalog root, written by
  the domain owner: tasks with `kits_include` / `kits_forbid`, and an
  optional `context`. The context says what the work is about, who it is for
  and its field, in one or two sentences; the runner passes it to the
  selection with the task. Self-probes have no context.

```yaml
cases:
  - id: deploy-network
    task: Deploy a new user-service to handle incoming requests.
    context: Network team of a regional internet service provider.
    kits_include: [net-service-provisioning]
    kits_forbid: [web-api-service]
```

The runner (`runner.py`) runs each task through `app.retrieval.select_hybrid`
with `resolve_kits`' default `limit` and the configured rerank, over the
shared kits its caller sees, but bypasses the `resolve_kits` wrapper, so a
batch run never fires metrics attribution. `report.py` (pure) scores records
into per-case verdicts (`missing-kit`, `forbidden-kit`, `engine-drift`) and
cross-kit interference; `diff_reports` compares two reports.

## Selection pipelines

A second mode scores *selection pipelines* ("task -> ranked kits") on
retrieval quality: recall@1/3/5 and over everything delivered, precision@k,
MRR, the share of cases with no expected kit in the top 5, for cases with
`kits_forbid` how often a forbidden kit comes first (`forbid@1`) and how
often every expected kit ranks ahead of every forbidden one (`ordered`),
and the token size of the default `resolve_kits` response for those kits, assembled by
the resolver itself (tiktoken, `app/tokens.py`). A pipeline implements `selection.SelectionPipeline`
(`name` + `rank(task, context) -> Ranking`) and registers in `runner.PIPELINES`;
`hybrid` is the production selection (`app/retrieval.py`, public kits, no
rerank) and `hybrid+rerank` runs the same through the rerank step with a
stub LLM that keeps the order (it checks the wiring; its numbers equal
`hybrid`). Cases are one self-probe per kit major plus a file in the
`eval-cases.yaml` format; the maintained corpus and the measurements that
replaced the trait vocabulary with this selection live in
`server/tests/fixtures/eval/`.

    uv run python -m app.eval --kits-root ./my-kits \
        --selection tests/fixtures/eval/description-selection-cases.yaml


## Contexts

`python -m app.eval --contexts FILE` runs a list of contexts, each with the
domains it belongs to, through the context filter's domain match and counts
the contexts that miss their domain and those kept for another one
(`contexts.py`). It needs the domains of a catalog only, no kits. The
contexts of this repository are in
`server/tests/fixtures/eval/context-cases.yaml`, the results in
`CONTEXT-RESULTS.md` beside it.

## Surfaces

- **CLI** — `python -m app.eval` (local, no server). `--kits-root PATH`,
  `--cases {catalog,authored,all}`, `--limit N`, `--json`, `--baseline
  report.json`. Non-zero exit on failure (CI gate). In a terminal it shows a
  live `rich` progress bar (on stderr) and a summary report; piped/redirected
  output falls back to plain text. Presentation lives in `render.py`.
- **MCP tool** — `evaluate_catalog(cases, limit)` runs over the instance's own
  catalog and returns the report (one call, for agents on a running instance).
- **MCP prompt** — `catalog_evaluation`, a domain-neutral runbook for an
  author's agent to drive the whole lifecycle.
- **REST job** — `POST /api/eval/resolution` + `GET /api/eval/resolution/{id}`
  (async, for humans/dashboards), via `app/services/eval_service.py` and
  `app/routers/eval.py`.

## Layout

| file | role |
|---|---|
| `corpus.py` | case model + generators (pure) |
| `report.py` | scoring, interference, and `diff_reports` (pure) |
| `selection.py` | selection-pipeline protocol and retrieval metrics (pure) |
| `runner.py` | drives cases through the in-process resolver |
| `jobs.py` | in-memory background-job registry |
| `__main__.py` | the local CLI |
