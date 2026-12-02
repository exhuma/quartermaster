"""Drive the evaluation corpus through the in-process kit selection.

For each case this runs the *real* selection a client hits —
:func:`app.retrieval.select_hybrid` with ``resolve_kits``' default ``limit``
and the configured LLM rerank — over the public catalog, but deliberately
bypasses the ``resolve_kits`` wrapper so metrics attribution never fires: a
batch eval has no caller.

The result is a report (see ``report.build_report``); each case carries the
``engine`` that ran, so a caller can tell when selection silently ran without
embeddings.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from app import kits as kits_mod
from app.kits import (
    iter_catalog,
    read_kit,
    read_kit_outline,
    resolve_effective_version,
)
from app.resolver import _section_descriptor
from app.retrieval import select_hybrid
from app.sections import build_section_refs
from app.skills.catalog import kit_skill_reference
from app.tokens import count_tokens

from .corpus import Case, build_cases, derive_self_probes, load_cases_file
from .report import build_report
from .selection import (
    CaseResult,
    Ranking,
    SelectionPipeline,
    build_selection_report,
)

# ``resolve_kits``' default candidate limit (always_select kits come on top).
RESOLVE_LIMIT = 8
# ``resolve_kits``' default cap on offered on-demand sections per kit.
_MAX_OFFERED_SECTIONS = 8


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
        case.task, limit=RESOLVE_LIMIT, subject=None, settings=settings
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
    kits_root = kits_mod.get_settings().kits_root
    cases = build_cases(which, _catalog_majors(), kits_root)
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
    report["catalog_size"] = len(iter_catalog())
    return report


# --- Selection-quality eval ("task -> expected kits") ----------------------


class HybridPipeline:
    """
    ``resolve_kits``' selection: hybrid retrieval, no rerank.

    Public kits only (no caller); ``always_select`` kits are appended as in
    the real response.
    """

    name = "hybrid"
    _backend: Any = None

    def __init__(self) -> None:
        self._settings = _settings_or_none()

    def rank(self, task: str) -> Ranking:
        """Return the kits hybrid selection would deliver for *task*."""
        engine, selection = select_hybrid(
            task,
            limit=RESOLVE_LIMIT,
            subject=None,
            settings=self._settings,
            backend=self._backend,
        )
        names = [str(c["name"]) for c in selection["candidates"]]
        return Ranking(kits=names, engine=engine)


class _EchoRerankBackend:
    """A stub LLM that keeps the candidates in the order it got them."""

    name = "echo"

    def complete_json(self, *, system: str, user: str, timeout: float) -> dict:
        listing = user.split("Candidate kits:\n", 1)[-1]
        names = [
            line.split(". ", 1)[1].split(":", 1)[0]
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


@lru_cache(maxsize=512)
def _kit_payload(name: str) -> str:
    """Return one kit's ``resolve_kits``-style entry as JSON.

    Same fields as the real response (served version, summary, inlined
    ``always_load`` sections, on-demand descriptors, skill pointer). The
    on-demand sections are the first eight in kit order rather than ranked
    against the task, so their count, not their choice, is approximated.
    """
    version, advisory, _pinned = resolve_effective_version(name)
    refs = build_section_refs([name], version)
    always = [r.section_id for r in refs if r.always_load]
    rest = [r for r in refs if not r.always_load][:_MAX_OFFERED_SECTIONS]
    entry: dict[str, Any] = {
        "name": name,
        "version": version,
        "summary": read_kit_outline(name, version)["summary"],
        "always_load_markdown": (
            read_kit(name, version, sections=always) if always else ""
        ),
        "fetch_on_demand": [_section_descriptor(r) for r in rest],
        "skill": kit_skill_reference(name, version),
    }
    if advisory is not None:
        entry["version_advisory"] = advisory
    return json.dumps(entry)


def response_tokens(kits: list[str]) -> int:
    """Approximate tokens of a ``resolve_kits`` response delivering *kits*."""
    return sum(count_tokens(_kit_payload(k)) for k in kits)


def _catalog_majors() -> list[tuple[str, str, str]]:
    """Return ``(kit, version, summary)`` for every servable kit major."""
    majors: list[tuple[str, str, str]] = []
    for info, _app in iter_catalog():
        if info.broken:
            continue
        for version in info.versions:
            outline = read_kit_outline(info.name, version)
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
    _kit_payload.cache_clear()

    total = len(cases) * len(names)
    done = 0
    if on_progress is not None:
        on_progress(done, total)
    results: dict[str, list[CaseResult]] = {}
    for name in names:
        pipeline = PIPELINES[name]()
        rows: list[CaseResult] = []
        for case in cases:
            ranking = pipeline.rank(case.task)
            rows.append(
                CaseResult(
                    case_id=case.id,
                    source=case.source,
                    expected=case.kits_include,
                    kits=ranking.kits,
                    engine=ranking.engine,
                    tokens=response_tokens(ranking.kits),
                )
            )
            done += 1
            if on_progress is not None:
                on_progress(done, total)
        results[name] = rows
    report = build_selection_report(cases, results)
    report["catalog_size"] = len(iter_catalog())
    report["params"] = {
        "cases_file": str(cases_file) if cases_file else None,
        "pipelines": names,
        "self_probes": self_probes,
    }
    return report
