"""
Tests for the selection-quality eval (``app.eval.selection`` and friends).

The metrics are checked on hand-made rankings; the runner and the CLI run
over a tiny synthetic catalog with keyword-only selection (deterministic,
no model download).
"""

import json
from pathlib import Path

import pytest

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
from tests.word_embedder import WordEmbedder


def _result(
    expected: list[str],
    kits: list[str],
    src: str = "x",
    forbidden: list[str] | None = None,
) -> CaseResult:
    return CaseResult(
        case_id="c",
        source=src,
        expected=expected,
        kits=kits,
        engine="lexical",
        tokens=10 * len(kits),
        forbidden=forbidden or [],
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


def test_summarize_scores_forbidden_kits_by_their_rank() -> None:
    """Ensure a forbidden kit fails a case only ahead of an expected kit,
    and cases that forbid nothing are not counted."""
    results = [
        _result(["a"], ["a", "f"], forbidden=["f"]),  # behind: ordered
        _result(["a"], ["f", "a"], forbidden=["f"]),  # first: inlined
        _result(["a", "b"], ["a", "f", "b"], forbidden=["f"]),  # ahead of b
        _result(["a"], ["x"], forbidden=["f"]),  # expected kit missing
        _result(["a"], ["f", "a"]),  # forbids nothing: not counted
    ]
    m = summarize(results)
    assert m["forbid@1"] == 0.25
    assert m["ordered"] == 0.25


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


def test_load_cases_file_reads_context(tmp_path: Path) -> None:
    """Ensure a case carries its context into the report, and a missing or
    blank context is none."""
    path = tmp_path / "cases.yaml"
    path.write_text(
        "cases:\n"
        "  - {id: a, task: deploy it, context: ' The ISP network team. '}\n"
        "  - {id: b, task: deploy it, context: '  '}\n"
        "  - {id: c, task: deploy it}\n"
    )
    cases = load_cases_file(path)
    assert [c.context for c in cases] == ["The ISP network team.", None, None]
    assert cases[0].to_meta()["context"] == "The ISP network team."


def _write_kit(base: Path, name: str, summary: str) -> None:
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


@pytest.fixture()
def selection_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    kits = tmp_path / "kits"
    _write_kit(kits, "mod-py", "Python backend guidance.")
    _write_kit(kits, "mod-vue", "Vue frontend guidance.")
    monkeypatch.setattr(
        "app.kits.get_settings",
        lambda: type("S", (), {"kits_root": kits})(),
    )
    cases = tmp_path / "cases.yaml"
    cases.write_text(
        "cases:\n"
        "  - {id: py, task: fix the python service, kits_include: [mod-py]}\n"
        "  - {id: vue, task: style the vue page, kits_include: [mod-vue]}\n"
        "  - {id: none, source: negative, task: bake bread, kits_include: []}\n"
    )
    return cases


def test_run_selection_eval_rejects_unknown_pipeline(
    selection_catalog: Path,
) -> None:
    """Ensure a typo in a pipeline name fails loudly."""
    with pytest.raises(ValueError, match="unknown pipelines"):
        run_selection_eval(selection_catalog, pipelines=["nope"])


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
    from app import retrieval_index

    retrieval_index.clear_caches()
    report = run_selection_eval(
        selection_catalog, pipelines=["hybrid", "hybrid+rerank"]
    )
    hybrid = report["pipelines"]["hybrid"]["overall"]
    rerank = report["pipelines"]["hybrid+rerank"]["overall"]
    # No warmed embedder in tests: BM25 alone.
    assert hybrid["engines"] == {"bm25": 5}
    assert report["corpus"]["by_source"] == {
        "negative": 1,
        "realistic": 2,
        "self-probe": 2,
    }
    assert hybrid["mean_tokens"] > 0
    assert "hybrid+rerank" in format_selection_text(report)
    # The negative case retrieves nothing, so there is nothing to rerank.
    assert rerank["engines"] == {"bm25": 1, "bm25+rerank": 4}
    assert hybrid["recall@1"] == rerank["recall@1"] == 1.0


@pytest.fixture()
def context_cases(selection_catalog: Path) -> Path:
    """Two kits for one task, tagged with different domains, and the task
    asked by a team of each domain."""
    kits = selection_catalog.parent / "kits"
    for kit, domain in (("mod-py", "software"), ("mod-vue", "transit")):
        index = kits / kit / "v1" / "instructions" / "index.toml"
        index.write_text(
            index.read_text().replace(
                "\n\n[[sections]]",
                f'\ndomains = ["{domain}"]\n\n[[sections]]',
                1,
            )
        )
    (kits / "catalog.toml").write_text(
        '[domains.software]\ndescription = "Python backend services."\n\n'
        '[domains.transit]\ndescription = "Bus routes."\n'
    )
    cases = selection_catalog.parent / "context-cases.yaml"
    cases.write_text(
        "cases:\n"
        "  - {id: app, task: write the guidance, context: our software,"
        " kits_include: [mod-py], kits_forbid: [mod-vue]}\n"
        "  - {id: net, task: write the guidance, context: our bus lines,"
        " kits_include: [mod-vue], kits_forbid: [mod-py]}\n"
    )
    return cases


def test_pipelines_select_by_the_case_context(
    context_cases: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Ensure the eval selects each case in its context: the same task gets
    each team's kit first (one ranking for both could not), through the
    stub rerank too.
    """
    from app import retrieval_index

    retrieval_index.clear_caches()
    WordEmbedder.install(monkeypatch)
    report = run_selection_eval(
        context_cases,
        pipelines=["hybrid", "hybrid+rerank"],
        self_probes=False,
    )
    for name in ("hybrid", "hybrid+rerank"):
        overall = report["pipelines"][name]["overall"]
        assert (overall["recall@1"], overall["ordered"]) == (1.0, 1.0)
    assert report["pipelines"]["hybrid+rerank"]["overall"]["engines"] == {
        "hybrid+rerank": 2
    }


def test_pipeline_registry_holds_the_production_selection() -> None:
    """Ensure the registry offers hybrid selection with and without rerank."""
    assert set(PIPELINES) == {"hybrid", "hybrid+rerank"}
