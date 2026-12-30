"""Business logic for catalog-evaluation runs.

Owns the process-local job store and starts each run on a background worker so
the API can return immediately and the caller can poll. The heavy work lives in
``app.eval.runner``; this layer only orchestrates job lifecycle. A run covers
the kits its caller may see, so only that caller gets the report.
"""

from __future__ import annotations

import contextvars
import threading
from collections.abc import Callable

from app.eval.jobs import EvalJob, EvalJobStore
from app.eval.runner import run_resolution_eval
from app.identity import current_sub
from app.visibility import visible_catalog

VALID_CASE_SETS = ("catalog", "authored", "all")

_store = EvalJobStore()


def _run_in_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, daemon=True).start()


# Indirection so tests can execute the job inline (deterministic, no threads).
_submit: Callable[[Callable[[], None]], None] = _run_in_thread


def start_resolution_eval(cases: str = "all", limit: int = 0) -> EvalJob:
    """Create a job and start the run in the background.

    :raises ValueError: if *cases* is not a known set or *limit* is negative.
    """
    if cases not in VALID_CASE_SETS:
        raise ValueError(
            f"unknown case set {cases!r}; expected one of {VALID_CASE_SETS}"
        )
    if limit < 0:
        raise ValueError("limit must be >= 0")

    job = _store.create({"cases": cases, "limit": limit}, owner=current_sub())

    def _work() -> None:
        _store.mark_running(job.id)
        try:
            report = run_resolution_eval(
                visible_catalog(), which=cases, limit=limit
            )
        except Exception as exc:  # noqa: BLE001 - surface as a failed job
            _store.mark_failed(job.id, str(exc))
        else:
            _store.mark_completed(job.id, report)

    # The worker needs the identity of this request, whose kits it evaluates.
    context = contextvars.copy_context()
    _submit(lambda: context.run(_work))
    return job


def get_resolution_eval(job_id: str) -> EvalJob:
    """Return a job of the request's caller by id.

    :raises EvalJobNotFoundError: if the id is unknown or somebody else's.
    """
    return _store.get(job_id, owner=current_sub())
