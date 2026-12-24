"""Drive the evaluation corpus through the in-process kit selection.

For each case this runs the *real* selection a client hits —
:func:`app.retrieval.select_hybrid` with ``resolve_kits``' default ``limit``
and the configured LLM rerank — over the shared kits the
request's caller may see (without a caller: the company-wide ones), but
deliberately bypasses the ``resolve_kits`` wrapper so metrics attribution
never fires: a batch eval is no agent's use of a kit.

The result is a report (see ``report.build_report``); each case carries the
``engine`` that ran, so a caller can tell when selection silently ran without
embeddings.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app import kits as kits_mod
from app.kits import BrokenKitError, iter_catalog, read_kit_outline
from app.resolver import assemble, slim_response
from app.retrieval import CallerScope, select_hybrid
from app.tokens import count_tokens
from app.visibility import shared_view

from .corpus import Case, build_cases, derive_self_probes, load_cases_file
from .report import build_report
from .selection import (
    CaseResult,
    Ranking,
    SelectionPipeline,
    build_selection_report,
)

# ``resolve_kits``' default candidate limit (mandatory kits come on top).
RESOLVE_LIMIT = 8


def _settings_or_none() -> Any:
    from pydantic import ValidationError

    from app.config import get_settings

    try:
        return get_settings()
    except ValidationError:
        return None


def _resolve_case(case: Case, settings: Any) -> dict[str, Any]:
    """Run one case through kit selection; return a record."""
    engine, selection = select_hybrid(
        case.task,
        limit=RESOLVE_LIMIT,
        subject=shared_view(),
        settings=settings,
        scope=CallerScope(case.context),
    )
    return {
        "id": case.id,
        "task": case.task,
        "source": case.source,
        "engine": engine,
        "kits": [
            {"name": c["name"], "score": c["score"]}
            for c in selection["candidates"]
        ],
        "expect": case.to_meta()["expect"],
    }


def _authored_root() -> Path | None:
    """Return the root holding the authored cases, ``None`` when it is the
    layer of a team the caller is not in."""
    root = kits_mod.get_settings().kits_root
    if root is None or kits_mod.visible_catalog(shared_view()).hides(root):
        return None
    return root


def run_resolution_eval(
    which: str = "all",
    limit: int = 0,
    on_progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Run the corpus in-process and return a scored report.

    :param which: case set — ``catalog`` | ``authored`` | ``all``.
    :param limit: cap the number of cases (0 = all). Useful for smoke runs.
    :param on_progress: optional callback invoked as ``(completed, total)`` —
        once with ``(0, total)`` before the loop and again after each case.
        Lets an interactive caller (the CLI) drive a progress bar while the
        runner itself stays UI-agnostic. Non-interactive callers omit it.
    """
    settings = _settings_or_none()
    cases = build_cases(which, _catalog_majors(), _authored_root())
    if limit:
        cases = cases[:limit]

    total = len(cases)
    if on_progress is not None:
        on_progress(0, total)
    records = []
    for i, case in enumerate(cases):
        records.append(_resolve_case(case, settings))
        if on_progress is not None:
            on_progress(i + 1, total)
    report = build_report(records)
    report["params"] = {"cases": which, "limit": limit}
    report["catalog_size"] = len(iter_catalog(shared_view()))
    return report


# --- Selection-quality eval ("task -> expected kits") ----------------------


class HybridPipeline:
    """
    ``resolve_kits``' selection: hybrid retrieval, no rerank.

    The shared kits the request's caller may see; mandatory kits are
    appended as in the real response.
    """

    name = "hybrid"
    _backend: Any = None

    def __init__(self) -> None:
        self._settings = _settings_or_none()

    def rank(self, task: str, context: str | None = None) -> Ranking:
        """Return the kits hybrid selection would deliver for *task* in
        *context*, and the tokens of the ``resolve_kits`` response that
        delivers them."""
        engine, selection = select_hybrid(
            task,
            limit=RESOLVE_LIMIT,
            subject=shared_view(),
            settings=self._settings,
            backend=self._backend,
            scope=CallerScope(context),
        )
        names = [str(c["name"]) for c in selection["candidates"]]
        return Ranking(
            kits=names,
            engine=engine,
            tokens=response_tokens(task, engine, selection, self._settings),
        )


class _EchoRerankBackend:
    """A stub LLM that keeps the candidates in the order it got them."""

    name = "echo"

    def complete_json(self, *, system: str, user: str, timeout: float) -> dict:
        listing = user.split("Candidate kits:\n", 1)[-1]
        # "<n>. <name>[ [<domains>]]: <summary>"; names have no spaces.
        names = [
            line.split(". ", 1)[1].split(":", 1)[0].split(" ", 1)[0]
            for line in listing.splitlines()
            if ". " in line
        ]
        return {"kits": names}


class HybridRerankPipeline(HybridPipeline):
    """
    Hybrid selection through the rerank step, with a stub LLM.

    Exercises the wiring only: the stub keeps the fused order, so the
    numbers equal ``hybrid`` and say nothing about a real model.
    """

    name = "hybrid+rerank"
    _backend = _EchoRerankBackend()


# Pipeline name -> factory.
PIPELINES: dict[str, Callable[[], SelectionPipeline]] = {
    "hybrid": HybridPipeline,
    "hybrid+rerank": HybridRerankPipeline,
}


def response_tokens(
    task: str, engine: str, selection: dict[str, Any], settings: Any
) -> int:
    """
    Return the tokens of the ``resolve_kits`` response for a selection.

    The response is assembled by the resolver itself (without a session, so
    nothing is deduplicated) and measured as the tool returns it by
    default: diagnostics stripped, ``needs_clarification`` added.
    """
    result = assemble(task, engine, selection, settings=settings)
    payload = {**slim_response(result), "needs_clarification": None}
    return count_tokens(json.dumps(payload))


def _catalog_majors() -> list[tuple[str, str, str]]:
    """Return ``(kit, version, summary)`` for every servable kit major."""
    view = shared_view()
    majors: list[tuple[str, str, str]] = []
    for info, _app in iter_catalog(view):
        if info.broken:
            continue
        for version in info.versions:
            try:
                outline = read_kit_outline(info.name, version, subject=view)
            except BrokenKitError:  # an older major; the kit is served
                continue
            majors.append((info.name, version, str(outline["summary"])))
    return majors


def run_selection_eval(
    cases_file: Path | str | None,
    pipelines: list[str] | None = None,
    self_probes: bool = True,
    on_progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """
    Score selection pipelines over self-probes and a cases file.

    :param cases_file: Cases in the ``eval-cases.yaml`` format (``None`` for
        self-probes only).
    :param pipelines: Names from :data:`PIPELINES` (default: all).
    :param self_probes: Add one probe per kit major of the active catalog.
    :param on_progress: ``(completed, total)`` callback, as for
        :func:`run_resolution_eval`.
    :returns: :func:`~app.eval.selection.build_selection_report` plus
        ``catalog_size`` (kits) and ``params``.
    :raises ValueError: On an unknown pipeline name.
    """
    names = pipelines or list(PIPELINES)
    unknown = sorted(set(names) - set(PIPELINES))
    if unknown:
        raise ValueError(f"unknown pipelines {unknown}; have {list(PIPELINES)}")
    cases: list[Case] = []
    if self_probes:
        cases.extend(derive_self_probes(_catalog_majors()))
    if cases_file:
        cases.extend(load_cases_file(cases_file, source="realistic"))

    total = len(cases) * len(names)
    done = 0
    if on_progress is not None:
        on_progress(done, total)
    results: dict[str, list[CaseResult]] = {}
    for name in names:
        pipeline = PIPELINES[name]()
        rows: list[CaseResult] = []
        for case in cases:
            ranking = pipeline.rank(case.task, case.context)
            rows.append(
                CaseResult(
                    case_id=case.id,
                    source=case.source,
                    expected=case.kits_include,
                    kits=ranking.kits,
                    engine=ranking.engine,
                    tokens=ranking.tokens,
                    forbidden=case.kits_forbid,
                )
            )
            done += 1
            if on_progress is not None:
                on_progress(done, total)
        results[name] = rows
    report = build_selection_report(cases, results)
    report["catalog_size"] = len(iter_catalog(shared_view()))
    report["params"] = {
        "cases_file": str(cases_file) if cases_file else None,
        "pipelines": names,
        "self_probes": self_probes,
    }
    return report
