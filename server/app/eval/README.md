# Catalog evaluation (`app.eval`)

This package measures how well the server selects kits.
It runs a list of tasks through the real selection and scores the result.
It works with each catalog and contains no kits and no cases of its own.

[Evaluating kits](../../../docs/user/evaluating-kits.md) is the guide for kit
authors.
This README is a short reference for the code.

## Cases

`corpus.py` creates the cases from two sources:

- **catalog:** one self-probe for each major of a kit.
  The task comes from the summary of the major (`corpus.self_probe_text`), and
  the expected kit is the kit itself.
- **authored:** the optional files `eval-cases.yaml` in the catalog.
  Its cases have a `task`, `kits_include` and `kits_forbid`, and an optional
  `context`.

```yaml
cases:
  - id: deploy-network
    task: Deploy a new user-service to handle incoming requests.
    context: Network team of a regional internet service provider.
    kits_include: [net-service-provisioning]
    kits_forbid: [web-api-service]
```

The context is one or two sentences: what the work is about, who it is for and
its field.
The runner gives it to the selection with the task.
Self-probes have no context.

## Evaluation of a catalog

`runner.py` runs each case through `app.retrieval.select_hybrid`, with these
rules:

- It uses the default `limit` of `resolve_kits` and the configured rerank.
- On a server, it uses only the kits that the caller can see.
- It does not call `resolve_kits`, so an evaluation does not change the metrics.

`report.py` gives each case a verdict, for example `missing-kit`,
`forbidden-kit` or `engine-drift`.
It also reports the kits that take the place of other kits.
`diff_reports` compares two reports.

## Evaluation of selection pipelines

`--selection` compares selection pipelines ("task -> ranked kits") by the
quality of their result:

- recall@1, recall@3, recall@5, and recall over all kits in the answer
- precision@k and MRR
- the share of cases without an expected kit in the first 5
- `forbid@1`: how often a forbidden kit comes first
- `ordered`: how often all expected kits come before all forbidden kits
- the size of the default `resolve_kits` answer in tokens (`app/tokens.py`)

`forbid@1` and `ordered` count only the cases with `kits_forbid`.

A pipeline implements `selection.SelectionPipeline`
(`name` and `rank(task, context) -> Ranking`).
`runner.PIPELINES` lists all pipelines:

- `hybrid` is the selection of the server without the rerank.
- `hybrid+rerank` adds the rerank step with a stub LLM that keeps the order.
  It tests the connection of the parts, so its numbers are equal to `hybrid`.

The cases are the self-probes and one file in the format of `eval-cases.yaml`.
The corpus of this repository and its results are in
`server/tests/fixtures/eval/`.
Run this in `server/`:

```bash
uv run python -m app.eval --kits-root ./my-kits \
    --selection tests/fixtures/eval/description-selection-cases.yaml
```

- `--pipeline NAME` selects one pipeline.
  You can use it more than once.
- `--no-self-probes` uses only the cases in the file.

## Evaluation of contexts

`--contexts FILE` runs a list of contexts through the domain match of the
context filter (`contexts.py`).
Each context names the domains that it belongs to.
The result counts the contexts that miss their domain, and the contexts that the
filter also keeps for another domain.
The catalog needs domains, but no kits.
The contexts of this repository are in
`server/tests/fixtures/eval/context-cases.yaml`, and the results are in
`CONTEXT-RESULTS.md` beside it.

## Interfaces

- **CLI:** `python -m app.eval` runs without a server.
  Its options are `--kits-root PATH`, `--cases {catalog,authored,all}`,
  `--limit N`, `--json` and `--baseline report.json`.
  If a case fails, the exit status is not 0, so CI can use it.
  With `--baseline`, only a case or kit that became worse changes the status.
  With `--selection` or `--contexts`, a bad result does not change the exit
  status.
  In a terminal, the CLI shows a progress bar on stderr.
- **MCP tool:** `evaluate_catalog(cases, limit)` evaluates the kits of the
  caller's spaces and returns the report.
- **MCP prompt:** `catalog_evaluation` guides the agent of an author through the
  complete work.
- **REST job:** `POST /api/eval/resolution` starts a job, and
  `GET /api/eval/resolution/{id}` returns its state.
  The code is in `app/services/eval_service.py` and `app/routers/eval.py`.

## Files

| File | Content |
| --- | --- |
| `corpus.py` | Cases and their sources |
| `report.py` | Scores and the comparison of reports |
| `selection.py` | Pipeline protocol and its metrics |
| `contexts.py` | Evaluation of contexts |
| `runner.py` | Runs the cases |
| `jobs.py` | Background jobs in memory |
| `render.py` | Text output of the CLI |
| `__main__.py` | The CLI |
