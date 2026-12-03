"""In-process catalog evaluation for kit selection.

Runs a corpus of tasks through the *in-process* kit selection (the same
hybrid retrieval a real client hits) and scores the outcome, so kit authors
can judge their catalog's selection quality, coverage, and hit rate.

The corpus is portable: one self-probe is derived per kit major from its
summary, plus an optional author-supplied ``eval-cases.yaml``. Nothing here
mutates the catalog; it is a read-only measurement.

Layers:
    corpus.py    — case model + generators (pure)
    report.py    — scoring/analysis over selection records (pure)
    selection.py — retrieval metrics for comparing pipelines (pure)
    runner.py    — drives cases through the selection, builds a report
    jobs.py      — in-memory background-job registry for async runs
"""
