Use this runbook to evaluate how well a Quartermaster kit catalog *resolves* —
whether each kit is selected for the tasks it should serve, and whether kits
interfere with one another. It works for any catalog in any domain; the kits
themselves define the domain.

## When to run it

- You authored or edited a kit and want to know if selection improved or broke.
- You are reviewing an existing catalog for coverage and hit rate.
- You suspect one kit is shadowing another (a task selects the wrong kit).

## Why you evaluate the local folder

Selection is *relative to the catalog being evaluated*: a task is matched
against the description of every kit in the catalog (kit name, the summary in
each major's `index.toml`, and every section's title and gloss). A kit that is
not in the catalog cannot be selected. So evaluate against the folder that
actually contains the kits — including not-yet-deployed ones — not a remote
server that lacks them.

## Steps

1. Locate the kit-catalog root: the folder whose subdirectories each hold a
   `v<N>/instructions/` directory.
2. Run the evaluation over that folder **with the published container image**.
   Do NOT assume `python` or a Quartermaster checkout exists in your
   environment — run it via `docker` (or `podman`), which needs neither:
   ```
   docker run --rm --cpus 2 --memory 2g -v "<catalog-root>:/data/kits" -e QM_KITS_ROOT=/data/kits ghcr.io/exhuma/quartermaster:alpha python -m app.eval --cases all
   ```
   Only if you already have a Quartermaster **source checkout** with Python and
   its dependencies installed may you instead run it directly:
   `QM_KITS_ROOT=<catalog-root> python -m app.eval --cases all`.

   The run is resource-heavy; `--cpus 2 --memory 2g` caps it (drop the flags for
   full power). Add `--json` to capture the report, `--limit N` for a quick
   smoke run. The run first loads the embedding model, so expect a pause of
   tens of seconds before results appear — that is the model warming up, not a
   hang.
3. Read the report and interpret it — do not just restate the section titles.
   Every kit major gets a *self-probe*: a task written from its summary, which
   should select that kit.

   **The finding kinds.** Each fails its case:
   - `missing-kit` — a kit the case expects was not among the kits
     `resolve_kits` would deliver (for a self-probe: the kit's own probe did
     not select it).
   - `forbidden-kit` — a kit the case says must *not* be recommended was.
   - `engine-drift` — selection ran without embeddings (engine `bm25`),
     usually a setup problem: the embedding model is unavailable.

   **Cross-kit interference** — one kit out-ranking another on the other kit's
   own probe: how a new or broad kit steals selection from a sibling. A
   "19/21 passed" catalog can still be fragile; this table shows where.

   **Triage order — explain and fix in this order:** (1) `engine-drift`, which
   invalidates everything else, (2) `missing-kit`, (3) `forbidden-kit`,
   (4) interference.

   **Map each finding to a fix** (all edits land in a major's
   `instructions/index.toml`: its `summary` and the sections' `title`/`gloss`):
   - not selected by its own probe or a task it should serve (`missing-kit`)
     → say in the kit's `summary` what it is for, in the words a user would
     use for such a task; give sections purpose-written glosses.
   - selected where it must not be (`forbidden-kit`) → make the `summary`
     say what the kit does *not* cover, or narrow it to its real scope.
   - interference → sharpen both kits' summaries so they describe distinct
     tasks; a broad "reference" or "project" kit should not claim the
     vocabulary of the specific kits next to it.
   - `engine-drift` → not a kit problem; the embedding model is unavailable —
     fix the environment (install the `embeddings` extra / use the container
     image), then re-run.

   Then **explain the findings to the author** in these terms — what failed,
   why, and the concrete description edits you recommend — and offer to apply
   an edit and re-run (capture a baseline first, per step 5, so you can diff
   the effect).
4. To exercise real user phrasing, add an `eval-cases.yaml` at the catalog root
   with natural-language tasks in *your* domain and the kits you expect, then
   re-run. Schema:
   ```
   cases:
     - task: <a natural task in your domain>
       kits_include: [<kit that should be recommended>]
       kits_forbid: [<kit that must not be recommended>]
   ```
5. To evaluate a *change*, capture a baseline first, edit, then diff. Mount the
   current directory too (`-v "$PWD:/work"`) so the baseline file is reachable
   inside the container on the second run:
   ```
   docker run --rm -v "<catalog-root>:/data/kits" -v "$PWD:/work" -e QM_KITS_ROOT=/data/kits ghcr.io/exhuma/quartermaster:alpha python -m app.eval --json > before.json
   # …edit a kit's summary or section glosses…
   docker run --rm -v "<catalog-root>:/data/kits" -v "$PWD:/work" -e QM_KITS_ROOT=/data/kits ghcr.io/exhuma/quartermaster:alpha python -m app.eval --baseline /work/before.json
   ```
   (With a local checkout: `python -m app.eval --kits-root <root> --json >
   before.json`, then `… --baseline before.json`.) The diff names cases that
   started or stopped failing, kits their own probe started or stopped
   selecting, and rank shifts — the side effects of your edit.
6. Iterate: sharpen the summaries and glosses until the failing cases and the
   interference you care about are gone.

A running Quartermaster instance can also evaluate the catalog it currently
serves — via the `evaluate_catalog` tool (one call returns the report) or the
`POST /api/eval/resolution` job. Use those for a deployed catalog's health; use
the local run above for kits you are still authoring.
