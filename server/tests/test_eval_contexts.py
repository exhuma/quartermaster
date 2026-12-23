"""Tests for measuring which domains contexts fit (``app.eval.contexts``)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app import retrieval_index
from app.eval.contexts import format_context_text, run_context_eval
from tests.word_embedder import WordEmbedder, match_settings


@pytest.fixture
def settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> SimpleNamespace:
    """Serve a catalog of two domains with a word embedder."""
    kits = tmp_path / "kits"
    kits.mkdir()
    (kits / "catalog.toml").write_text(
        '[domains.transit]\ndescription = "Bus routes."\n\n'
        '[domains.routers]\ndescription = "Networks."\n'
    )
    settings = SimpleNamespace(
        kits_root=kits,
        private_kits_root=tmp_path / "private",
        **match_settings(tmp_path / "cache"),
    )
    monkeypatch.setattr("app.kits.get_settings", lambda: settings)
    WordEmbedder.install(monkeypatch)
    retrieval_index.clear_caches()
    return settings


def test_context_eval_counts_both_errors_by_group(
    tmp_path: Path, settings: SimpleNamespace
) -> None:
    """Ensure a context that misses its domain and one kept for another are
    counted apart, and a domain the catalog does not have is ignored."""
    cases = tmp_path / "contexts.yaml"
    cases.write_text(
        "cases:\n"
        "- {id: ok, kind: a, split: x, domains: [transit], context: Bus.}\n"
        "- {id: lost, kind: a, split: x, domains: [transit], context: Tea.}\n"
        "- {id: extra, kind: a, split: x, domains: [cooking],"
        " context: Bus dinner.}\n"
        "- {id: out, kind: b, split: x, domains: [], context: Dinner.}\n"
    )

    report = run_context_eval(cases, settings)

    counts = {
        name: (g["contexts"], g["belong"], g["missed"], g["kept"])
        for name, g in report["groups"].items()
    }
    assert counts == {"a, x": (3, 2, 1, 1), "b, x": (1, 0, 0, 0)}
    text = format_context_text(report)
    assert text.index("missed:") < text.index("lost") < text.index("kept:")


def test_a_case_without_a_key_is_named(
    tmp_path: Path, settings: SimpleNamespace
) -> None:
    """Ensure an incomplete case is refused with its id and what it lacks."""
    cases = tmp_path / "contexts.yaml"
    cases.write_text("cases:\n- {id: bare, domains: [], context: Bus.}\n")

    with pytest.raises(ValueError, match="'bare' has no kind, split"):
        run_context_eval(cases, settings)
