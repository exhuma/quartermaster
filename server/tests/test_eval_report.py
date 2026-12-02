"""
Tests for the pure eval scoring layer (``app.eval.report``).

These use synthetic selection records — no catalog, retrieval, or model — so
they pin the verdict logic and the aggregate report shape deterministically.
"""

from __future__ import annotations

from typing import Any

from app.eval.report import (
    build_report,
    diff_reports,
    format_diff_text,
    format_text,
    verdict_for,
)


def _record(**over: Any) -> dict[str, Any]:
    base = {
        "id": "authored::case",
        "source": "authored",
        "engine": "hybrid",
        "task": "do a python thing",
        "kits": [{"name": "mod-py", "score": 0.03}],
        "expect": {"kits_include": ["mod-py"], "kits_forbid": []},
    }
    base.update(over)
    return base


def _probe(own: str, ranked: list[str]) -> dict[str, Any]:
    return _record(
        id=f"self-probe::{own}@v1",
        source="self-probe",
        kits=[{"name": k, "score": 0.0} for k in ranked],
        expect={"kits_include": [own], "kits_forbid": []},
    )


def test_clean_record_passes() -> None:
    """Ensure a record that selects what it expects has no findings."""
    assert verdict_for(_record()) == []


def test_missing_forbidden_and_engine_drift() -> None:
    """Ensure each failing kind is reported."""
    rec = _record(
        engine="bm25",
        kits=[{"name": "mod-js", "score": 0.03}],
        expect={"kits_include": ["mod-py"], "kits_forbid": ["mod-js"]},
    )
    kinds = {f["kind"] for f in verdict_for(rec)}
    assert kinds == {"missing-kit", "forbidden-kit", "engine-drift"}


def test_rerank_engine_is_not_drift() -> None:
    """Ensure the reranked hybrid engine counts as expected."""
    assert verdict_for(_record(engine="hybrid+rerank")) == []


def test_build_report_aggregates() -> None:
    """Ensure totals, interference and engine drift are tallied."""
    records = [
        _record(),
        _probe("mod-a", ["mod-b", "mod-a"]),
        _probe("mod-c", ["mod-b", "mod-d"]),
        _record(id="authored::slow", engine="bm25"),
    ]
    report = build_report(records)
    assert report["totals"] == {"cases": 4, "passed": 2, "failed": 2}
    assert report["interference_tally"]["mod-b"] == {
        "count": 2,
        "displaces": {"mod-a": 1, "mod-c": 1},
    }
    assert report["engine_drift"] == ["authored::slow"]
    by_id = {c["id"]: c for c in report["cases"]}
    assert by_id["self-probe::mod-a@v1"]["self_rank"] == 1
    assert by_id["self-probe::mod-c@v1"]["self_rank"] is None
    assert "KIT-SELECTION EVAL" in format_text(report)


def test_diff_reports_surfaces_regression() -> None:
    """Ensure a kit its own probe stops selecting shows as a regression."""
    before = build_report([_probe("mod-a", ["mod-a"])])
    after = build_report([_probe("mod-a", ["mod-b"])])
    diff = diff_reports(before, after)
    assert diff["newly_failing"] == ["self-probe::mod-a@v1"]
    assert diff["kits"]["newly_missing"] == ["mod-a"]
    assert diff["rank_shifts"] == [
        {"kit": "mod-a", "baseline_rank": 0, "candidate_rank": None}
    ]
    assert "STOPPED" in format_diff_text(diff)
