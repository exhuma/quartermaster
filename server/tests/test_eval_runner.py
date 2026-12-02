"""
Tests for the in-process eval runner (``app.eval.runner``).

Drives ``run_resolution_eval`` against a small fake catalog with keyword-only
selection (no embeddings/LLM, deterministic), verifying that selection and
scoring compose end-to-end.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from rich.console import Console

from app.eval import runner
from app.eval.render import render_diff, render_report
from app.eval.report import diff_reports
from app.eval.runner import run_resolution_eval


def _write_kit(base: Path, name: str, summary: str) -> None:
    instr = base / name / "v1" / "instructions"
    instr.mkdir(parents=True)
    (instr / "invariant.md").write_text("## Invariants\n\nRules.\n")
    (instr / "index.toml").write_text(
        f'summary = "{summary}"\n\n'
        "[[sections]]\n"
        'file = "invariant.md"\n'
        'title = "Invariants"\n'
        'gloss = "Core rules"\n'
        "always_load = true\n"
    )
    empty = {k: [] for k in ("languages", "frameworks", "capabilities")}
    empty["contexts"] = []
    (base / name / "applicability.json").write_text(
        json.dumps(
            {
                "kit_type": "module",
                "summary": summary,
                "domains": [],
                "languages": [],
                "frameworks": [],
                "contexts": [],
                "requires": empty,
                "excludes": empty,
                "optional_signals": [],
                "related_kits": [],
                "priority": 50,
            }
        )
    )


@pytest.fixture()
def eval_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    _write_kit(tmp_path, "mod-py", "Python backend service guidance")
    _write_kit(tmp_path, "mod-vue", "Vue frontend component library")
    monkeypatch.setattr(
        "app.kits.get_settings",
        lambda: type("S", (), {"kits_root": tmp_path})(),
    )
    # Keyword selection only: deterministic, no model download.
    monkeypatch.setattr(runner, "_settings_or_none", lambda: None)
    return tmp_path


def _case(report: dict, cid: str) -> dict:
    return next(c for c in report["cases"] if c["id"] == cid)


def test_runner_scores_catalog(eval_catalog: Path) -> None:
    """Ensure one self-probe per kit major runs, flagging engine drift."""
    report = run_resolution_eval(which="catalog")
    assert report["catalog_size"] == 2
    assert report["totals"]["cases"] == 2
    # Without embeddings every case runs on bm25, which is engine drift.
    assert all(c["engine"] == "bm25" for c in report["cases"])
    assert len(report["engine_drift"]) == 2


def test_runner_selects_matching_kit(eval_catalog: Path) -> None:
    """Ensure a kit's own probe selects it first."""
    report = run_resolution_eval(which="catalog")
    py = _case(report, "self-probe::mod-py@v1")
    assert not any(f["kind"] == "missing-kit" for f in py["findings"])
    assert py["self_rank"] == 0


def test_runner_loads_author_cases(eval_catalog: Path) -> None:
    """Ensure the optional eval-cases.yaml supplies the authored set."""
    (eval_catalog / "eval-cases.yaml").write_text(
        "cases:\n"
        "  - id: my-python-task\n"
        "    task: build a python backend service\n"
        "    kits_include: [mod-py]\n"
        "    kits_forbid: [mod-vue]\n"
    )
    report = run_resolution_eval(which="authored")
    assert [c["id"] for c in report["cases"]] == ["authored::my-python-task"]
    kinds = {
        f["kind"] for f in _case(report, "authored::my-python-task")["findings"]
    }
    assert kinds == {"engine-drift"}


def test_runner_reports_progress(eval_catalog: Path) -> None:
    """Ensure progress fires before the loop and after each case."""
    calls: list[tuple[int, int]] = []
    report = run_resolution_eval(
        which="catalog",
        on_progress=lambda done, total: calls.append((done, total)),
    )
    n = report["totals"]["cases"]
    assert calls[0] == (0, n)
    assert calls[-1] == (n, n)
    assert len(calls) == n + 1


def test_render_report_smoke(eval_catalog: Path) -> None:
    """Ensure the rich report renders."""
    report = run_resolution_eval(which="catalog")
    console = Console(file=io.StringIO(), width=100)
    render_report(report, console)
    text = console.file.getvalue()
    assert "passed" in text
    assert "failed" in text


def test_render_diff_smoke(eval_catalog: Path) -> None:
    """Ensure the rich diff renders."""
    report = run_resolution_eval(which="catalog")
    diff = diff_reports(report, report)  # self-diff: no regressions
    console = Console(file=io.StringIO(), width=100)
    render_diff(diff, console)
    assert "candidate" in console.file.getvalue()


def test_cli_announces_model_load_on_stderr(
    eval_catalog: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Ensure the model-load notice goes to stderr, the report to stdout."""
    from app import embeddings
    from app.eval import __main__ as cli

    monkeypatch.setattr(embeddings, "warm_up", lambda _settings: False)
    monkeypatch.setattr("sys.stderr.isatty", lambda: False)
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)

    cli.main(["--cases", "catalog"])

    captured = capsys.readouterr()
    assert "Loading embedding model" in captured.err
    assert "Loading embedding model" not in captured.out
    assert "KIT-SELECTION EVAL" in captured.out
