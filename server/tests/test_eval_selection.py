"""
Tests for the selection-quality eval (``app.eval.selection`` and friends).

The metrics are checked on hand-made rankings; the runner and the CLI run
over a tiny synthetic catalog with the lexical floor forced (deterministic,
no model download).
"""

import json
from pathlib import Path

import pytest

from app import resolver
from app.eval.corpus import (
    derive_self_probes,
    load_cases_file,
    self_probe_text,
)
from app.eval.runner import PIPELINES, run_selection_eval
from app.eval.selection import (
    CaseResult,
    format_selection_text,
    precision_at,
    recall_at,
    summarize,
)


def _result(expected: list[str], kits: list[str], src: str = "x") -> CaseResult:
    return CaseResult(
        case_id="c",
        source=src,
        expected=expected,
        kits=kits,
        engine="lexical",
        tokens=10 * len(kits),
    )


def test_recall_at_counts_expected_kits_in_top_k() -> None:
    """Ensure recall@k is the share of expected kits within the top k."""
    assert recall_at(["a", "b"], ["a", "x", "b"], 1) == 0.5
    assert recall_at(["a", "b"], ["a", "x", "b"], 3) == 1.0


def test_precision_at_ignores_missing_slots() -> None:
    """Ensure a list shorter than k is judged on what it returned."""
    assert precision_at(["a"], ["a"], 5) == 1.0
    assert precision_at(["a"], ["x", "a", "y"], 3) == pytest.approx(1 / 3)
    assert precision_at(["a"], [], 3) == 0.0


def test_summarize_scores_positives_and_negatives_apart() -> None:
    """Ensure ranking metrics use positives and negatives only count size."""
    results = [
        _result(["a"], ["a", "b"]),  # hit at rank 1
        _result(["a"], ["b", "c", "d", "e", "f", "a"]),  # hit at rank 6
        _result([], []),  # negative, nothing returned
        _result([], ["z"]),  # negative, one kit returned
    ]
    m = summarize(results)
    assert (m["positives"], m["negatives"]) == (2, 2)
    assert m["recall@1"] == 0.5
    assert m["recall@5"] == 0.5
    assert m["recall@all"] == 1.0
    assert m["mrr"] == round((1 + 1 / 6) / 2, 4)
    assert m["miss@5"] == 0.5
    assert m["negatives_empty_rate"] == 0.5
    assert m["mean_tokens"] == round((20 + 60 + 0 + 10) / 4)
    assert m["engines"] == {"lexical": 4}


def test_self_probe_text_is_not_the_summary() -> None:
    """Ensure a probe keeps the first clause, minus boilerplate and links."""
    summary = "Rules for [Taskfile](https://x.test) as a task runner: details."
    probe = self_probe_text(summary)
    assert (
        probe == "I need help with Taskfile as a task runner in this project."
    )


def test_derive_self_probes_one_per_distinct_major() -> None:
    """Ensure majors sharing a summary yield one probe for the kit."""
    cases = derive_self_probes(
        [
            ("kit-a", "v1", "Alpha things."),
            ("kit-a", "v2", "Alpha things."),
            ("kit-b", "v1", "Beta things."),
            ("test", "v1", "Placeholder."),
        ]
    )
    assert [c.id for c in cases] == [
        "self-probe::kit-a@v1",
        "self-probe::kit-b@v1",
    ]
    assert cases[1].kits_include == ["kit-b"]


def test_load_cases_file_tags_sources(tmp_path: Path) -> None:
    """Ensure a case's own source wins over the file default."""
    path = tmp_path / "cases.yaml"
    path.write_text(
        "cases:\n"
        "  - {id: p, task: do it, kits_include: [kit-a]}\n"
        "  - {id: n, source: negative, task: other, kits_include: []}\n"
    )
    cases = load_cases_file(path, source="realistic")
    assert [(c.id, c.source) for c in cases] == [
        ("realistic::p", "realistic"),
        ("negative::n", "negative"),
    ]


def _write_kit(base: Path, name: str, summary: str, requires: dict) -> None:
    instr = base / name / "v1" / "instructions"
    instr.mkdir(parents=True)
    (instr / "invariant.md").write_text("## Invariants\n\nRules.\n")
    (instr / "extra.md").write_text("## Extra\n\nMore.\n")
    (instr / "index.toml").write_text(
        f'summary = "{summary}"\n\n'
        "[[sections]]\n"
        'file = "invariant.md"\ntitle = "Invariants"\n'
        'gloss = "Core rules"\nalways_load = true\n\n'
        "[[sections]]\n"
        'file = "extra.md"\ntitle = "Extra"\n'
        'gloss = "More rules"\nalways_load = false\n'
    )
    empty = {"languages": [], "frameworks": [], "capabilities": []}
    manifest = {
        "kit_type": "module",
        "summary": summary,
        "domains": ["backend"],
        "languages": requires.get("languages", []),
        "frameworks": requires.get("frameworks", []),
        "contexts": [],
        "requires": {**empty, "contexts": [], **requires},
        "excludes": {**empty, "contexts": []},
        "optional_signals": [],
        "related_kits": [],
        "priority": 70,
    }
    (base / name / "applicability.json").write_text(json.dumps(manifest))


@pytest.fixture()
def selection_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    kits = tmp_path / "kits"
    _write_kit(
        kits, "mod-py", "Python backend guidance.", {"languages": ["python"]}
    )
    _write_kit(
        kits, "mod-vue", "Vue frontend guidance.", {"frameworks": ["vue"]}
    )
    monkeypatch.setattr(
        "app.kits.get_settings",
        lambda: type("S", (), {"kits_root": kits})(),
    )
    monkeypatch.setattr(resolver, "_build_trait_engines", lambda: [])
    cases = tmp_path / "cases.yaml"
    cases.write_text(
        "cases:\n"
        "  - {id: py, task: fix the python service, kits_include: [mod-py]}\n"
        "  - {id: vue, task: style the vue page, kits_include: [mod-vue]}\n"
        "  - {id: none, source: negative, task: bake bread, kits_include: []}\n"
    )
    return cases


def test_run_selection_eval_scores_traits_pipeline(
    selection_catalog: Path,
) -> None:
    """Ensure the traits pipeline runs over probes and file cases."""
    report = run_selection_eval(selection_catalog)
    assert report["corpus"]["by_source"] == {
        "negative": 1,
        "realistic": 2,
        "self-probe": 2,
    }
    traits = report["pipelines"]["traits"]["overall"]
    assert traits["engines"] == {"lexical": 5}
    realistic = report["pipelines"]["traits"]["by_source"]["realistic"]
    assert realistic["recall@1"] == 1.0
    assert traits["mean_tokens"] > 0
    assert "traits" in format_selection_text(report)


def test_run_selection_eval_rejects_unknown_pipeline(
    selection_catalog: Path,
) -> None:
    """Ensure a typo in a pipeline name fails loudly."""
    with pytest.raises(ValueError, match="unknown pipelines"):
        run_selection_eval(selection_catalog, pipelines=["nope"])


def test_pipeline_registry_holds_traits(selection_catalog: Path) -> None:
    """Ensure the production selection is registered as ``traits``."""
    assert PIPELINES["traits"]().name == "traits"


def test_cli_selection_prints_json(
    selection_catalog: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Ensure ``--selection --json`` prints the report and exits 0."""
    from app.eval import __main__ as cli

    monkeypatch.setattr("app.embeddings.warm_up", lambda _settings: False)
    code = cli.main(
        ["--selection", str(selection_catalog), "--json", "--no-self-probes"]
    )
    report = json.loads(capsys.readouterr().out)
    assert code == 0
    assert report["corpus"]["cases"] == 3


def test_hybrid_pipelines_rank_by_description(
    selection_catalog: Path,
) -> None:
    """Ensure the hybrid pipelines run; the stub rerank keeps the order."""
    from app import retrieval

    retrieval.clear_caches()
    report = run_selection_eval(
        selection_catalog, pipelines=["hybrid", "hybrid+rerank"]
    )
    hybrid = report["pipelines"]["hybrid"]["overall"]
    rerank = report["pipelines"]["hybrid+rerank"]["overall"]
    # No warmed embedder in tests: BM25 alone.
    assert hybrid["engines"] == {"bm25": 5}
    # The negative case retrieves nothing, so there is nothing to rerank.
    assert rerank["engines"] == {"bm25": 1, "bm25+rerank": 4}
    assert hybrid["recall@1"] == rerank["recall@1"] == 1.0
