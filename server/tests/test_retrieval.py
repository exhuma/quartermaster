"""
Tests for hybrid kit retrieval (``app.retrieval``) behind ``resolve_kits``.

All run over small synthetic catalogs with a stub embedder (keyword counts)
and stub LLM backends: no model download, no network. No real LLM is
exercised here.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app import resolver, retrieval, retrieval_index, session_ledger
from app.clarification import needs_clarification
from app.llm import LLMError
from app.private_kits import private_root_for
from app.rerank import rerank
from app.retrieval import retrieve, select_hybrid
from app.retrieval_documents import build_documents

_VOCAB = ("python", "vue", "database", "release", "docker", "oidc")


class _StubEmbedder:
    """Embeds a text as the counts of a few keywords; records each call."""

    model_id = "stub-model"

    def __init__(self) -> None:
        self.encoded: list[str] = []

    def encode(self, texts: list[str]) -> list[list[float]]:
        self.encoded.extend(texts)
        return [
            [float(t.lower().count(word)) for word in _VOCAB] for t in texts
        ]


class _Backend:
    """A stub LLM backend returning a fixed reply (or raising)."""

    name = "stub"

    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def complete_json(self, *, system: str, user: str, timeout: float) -> dict:
        self.prompts.append(user)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def _write_kit(
    base: Path,
    name: str,
    summary: str,
    *,
    gloss: str = "More rules",
    manifest: dict[str, Any] | None = None,
) -> None:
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
        f'gloss = "{gloss}"\nalways_load = false\n'
    )
    if manifest:
        (base / name / "applicability.json").write_text(json.dumps(manifest))
    (base / name / "CHANGELOG.md").write_text("## v1\n\nInitial.\n")


@pytest.fixture()
def catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    public = tmp_path / "kits"
    _write_kit(public, "kit-python", "Python packaging and typing rules.")
    _write_kit(public, "kit-vue", "Vue components and frontend state.")
    _write_kit(
        public,
        "kit-db",
        "Database migrations for services.",
        gloss="Docker compose for the database",
    )
    _write_kit(
        public,
        "kit-style",
        "General code style.",
        manifest={"always_select": True},
    )
    _write_kit(
        public,
        "kit-release",
        "Release tagging and changelogs.",
        manifest={"requires_tools": ["git.tag"]},
    )
    fake = SimpleNamespace(
        kits_root=public, private_kits_root=tmp_path / "private"
    )
    monkeypatch.setattr("app.kits.get_settings", lambda: fake)
    monkeypatch.setattr("app.private_kits.get_settings", lambda: fake)
    retrieval_index.clear_caches()
    session_ledger.reset_for_tests()
    return SimpleNamespace(public=public, cache=tmp_path / "cache")


def _names(hits: list[retrieval.Hit]) -> list[str]:
    return [h.doc.name for h in hits]


def test_documents_hold_name_summary_and_glosses(catalog) -> None:
    """Ensure a document carries the kit name, summary and section glosses."""
    docs, _ = build_documents(None)
    db = next(d for d in docs if d.name == "kit-db")
    assert db.text.splitlines() == [
        "kit db",
        "Database migrations for services.",
        "Invariants: Core rules",
        "Extra: Docker compose for the database",
    ]
    bare, _ = build_documents(None, glosses=False)
    assert "Extra" not in next(d for d in bare if d.name == "kit-db").text


def test_bm25_alone_ranks_keyword_matches(catalog) -> None:
    """Ensure without an embedder only keyword matches are returned."""
    docs, _ = build_documents(None)
    hits = retrieve("write a database migration", docs)
    assert _names(hits) == ["kit-db"]
    assert hits[0].bm25_rank == 1 and hits[0].dense_rank is None


def test_fusion_adds_reciprocal_ranks(catalog) -> None:
    """Ensure a kit first in both rankings scores 2/(k+1) and leads."""
    docs, _ = build_documents(None)
    hits = retrieve(
        "python typing",
        docs,
        embedder=_StubEmbedder(),
        cache_dir=catalog.cache,
        rrf_k=10,
    )
    assert hits[0].doc.name == "kit-python"
    assert hits[0].score == pytest.approx(2 / 11)
    # Every kit is in the embedding ranking, so all are returned.
    assert len(hits) == 5


def test_editing_one_kit_reembeds_only_that_document(catalog) -> None:
    """Ensure the per-document cache re-embeds exactly the edited kit."""
    embedder = _StubEmbedder()
    docs, _ = build_documents(None)
    retrieval_index.document_vectors(embedder, docs, catalog.cache)
    assert len(embedder.encoded) == 5
    assert len(list((catalog.cache / "documents").glob("*.json"))) == 5

    index = catalog.public / "kit-vue" / "v1" / "instructions" / "index.toml"
    index.write_text(index.read_text().replace("frontend", "browser"))
    retrieval_index.clear_caches()  # a new process: only the disk cache is left
    embedder.encoded.clear()
    docs, _ = build_documents(None)
    retrieval_index.document_vectors(embedder, docs, catalog.cache)
    assert len(embedder.encoded) == 1
    assert "browser" in embedder.encoded[0]


def test_private_kits_are_visible_to_their_owner_only(catalog) -> None:
    """Ensure retrieval sees a private kit for its owner, never for others."""
    _write_kit(private_root_for("alice"), "alice-docker", "Docker secrets.")
    embedder = _StubEmbedder()

    def names(subject: str | None) -> list[str]:
        docs, _ = build_documents(subject)
        hits = retrieve(
            "docker", docs, embedder=embedder, cache_dir=catalog.cache
        )
        return _names(hits)

    assert names("alice")[0] == "alice-docker"
    assert "alice-docker" not in names("bob")
    assert "alice-docker" not in names(None)
    # The private document's embedding stays in memory, not on disk.
    stored = {p.stem for p in (catalog.cache / "documents").glob("*.json")}
    docs, _ = build_documents("alice")
    private = next(d for d in docs if d.name == "alice-docker")
    assert private.private
    assert retrieval_index._vector_key("stub-model", private.text) not in stored


def test_rerank_reorders_and_filters_to_candidate_names(catalog) -> None:
    """Ensure the LLM's order wins and unknown or repeated names are dropped."""
    docs, _ = build_documents(None)
    hits = retrieve(
        "python vue", docs, embedder=_StubEmbedder(), cache_dir=catalog.cache
    )
    backend = _Backend({"kits": ["kit-vue", "nope", "kit-vue", "kit-python"]})
    chosen = rerank(backend, "python vue", hits, timeout=1.0)
    assert chosen is not None
    assert _names(chosen) == ["kit-vue", "kit-python"]
    assert "kit-db: Database migrations for services." in backend.prompts[0]


@pytest.mark.parametrize(
    "reply",
    [LLMError("timeout"), {"kits": "kit-vue"}, {"kits": ["made-up"]}, []],
)
def test_rerank_failure_returns_none(catalog, reply: Any) -> None:
    """Ensure any failure or unusable reply keeps the fused order."""
    docs, _ = build_documents(None)
    hits = retrieve("python", docs)
    assert rerank(_Backend(reply), "python", hits, timeout=1.0) is None


def test_rerank_may_reject_every_candidate(catalog) -> None:
    """Ensure an explicit empty list means no candidate fits."""
    docs, _ = build_documents(None)
    hits = retrieve("python", docs)
    assert rerank(_Backend({"kits": []}), "python", hits, timeout=1.0) == []


def _settings(cache: Path, **extra: Any) -> SimpleNamespace:
    return SimpleNamespace(
        selection_candidates=25,
        selection_min_score=0.0,
        embeddings_enabled=True,
        embeddings_cache_dir=cache,
        llm_timeout_seconds=1.0,
        **extra,
    )


@pytest.fixture()
def hybrid_runtime(catalog, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Configure selection with the stub embedder, no LLM."""
    settings = _settings(catalog.cache)
    monkeypatch.setattr(resolver, "get_settings", lambda: settings)
    monkeypatch.setattr("app.embeddings.is_ready", lambda: True)
    monkeypatch.setattr(
        "app.embeddings.get_embedder", lambda _s: _StubEmbedder()
    )
    monkeypatch.setattr("app.llm.get_llm_backend", lambda _s: None)
    return settings


def test_select_hybrid_appends_always_select_after_limit(
    hybrid_runtime,
) -> None:
    """Ensure the limit cuts retrieval and always_select kits come on top."""
    engine, selection = select_hybrid(
        "python", limit=1, subject=None, settings=hybrid_runtime
    )
    assert engine == "hybrid"
    names = [c["name"] for c in selection["candidates"]]
    assert names == ["kit-python", "kit-style"]
    assert selection["candidates"][1]["reasons"] == ["always-select"]


def test_select_hybrid_falls_back_to_fused_order_on_llm_failure(
    hybrid_runtime,
) -> None:
    """Ensure a failing rerank keeps the hybrid engine and order."""
    engine, selection = select_hybrid(
        "python",
        limit=2,
        subject=None,
        settings=hybrid_runtime,
        backend=_Backend(LLMError("down")),
    )
    assert engine == "hybrid"
    assert selection["candidates"][0]["name"] == "kit-python"
    assert selection["rerank"]["outcome"] == "failed"
    assert selection["rerank"]["ms"] >= 0


@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        ({"kits": ["kit-db", "kit-release"]}, "changed"),
        (None, "unchanged"),
    ],
)
def test_select_hybrid_reports_the_rerank_outcome(
    hybrid_runtime, reply: Any, outcome: str
) -> None:
    """
    Ensure the selection says whether the rerank changed the order, and
    gives each kit its place in the reranked order.
    """
    _engine, fused = select_hybrid(
        "tag a release", limit=5, subject=None, settings=hybrid_runtime
    )
    names = [c["name"] for c in fused["candidates"]]
    assert fused["rerank"] is None
    assert fused["retrieved"] >= 2
    backend = _Backend(reply if reply is not None else {"kits": names})
    _engine, selection = select_hybrid(
        "tag a release",
        limit=5,
        subject=None,
        settings=hybrid_runtime,
        backend=backend,
    )
    assert selection["rerank"]["outcome"] == outcome
    ranks = [
        reason
        for candidate in selection["candidates"]
        for reason in candidate["reasons"]
        if reason.startswith("rerank:")
    ]
    assert ranks[:2] == ["rerank:#1", "rerank:#2"]


def test_resolve_kits_hybrid_returns_retrieved_kits(
    hybrid_runtime,
) -> None:
    """Ensure hybrid selection drives resolve_kits end to end."""
    result = resolver.resolve_kits(task="tag a release", limit=2)
    assert result["engine"] == "hybrid"
    names = [k["name"] for k in result["kits"]]
    assert names[0] == "kit-release"
    assert names[-1] == "kit-style"  # always_select, after the limit
    assert len(names) == 3
    release = result["kits"][0]
    assert release["requires_tools"] == ["git.tag"]
    assert result["requires_tools"] == ["git.tag"]
    assert release["skill"] == "skill://v1/kit-release/SKILL.md"
    assert "Rules." in release["always_load_markdown"]
    assert result["confidence"] == "medium"


def test_resolve_kits_inlines_only_the_top_kit(hybrid_runtime) -> None:
    """Ensure the first kit is inlined and every other one is a pointer."""
    result = resolver.slim_response(
        resolver.resolve_kits(task="tag a release", limit=3)
    )
    top, *rest = result["kits"]
    assert "Rules." in top["always_load_markdown"]
    assert "fetch_on_demand" in top
    assert rest
    for kit in rest:
        assert set(kit) <= {
            "name",
            "version",
            "description",
            "skill",
            "always_select",
            "requires_tools",
            "version_note",
        }
        assert kit["skill"] == f"skill://v1/{kit['name']}/SKILL.md"


def test_always_select_kits_are_flagged_pointers(hybrid_runtime) -> None:
    """Ensure an appended always_select kit is named, flagged, not inlined."""
    result = resolver.resolve_kits(task="tag a release", limit=1)
    style = result["kits"][-1]
    assert (style["name"], style["always_select"]) == ("kit-style", True)
    assert "always_load_markdown" not in style
    assert style["description"] == "General code style."


def test_weak_match_lists_the_kits_without_inlining(hybrid_runtime) -> None:
    """Ensure a weak match returns pointers with low confidence, asks nothing
    and reports no gap."""
    strong = resolver.resolve_kits(task="tag a release", limit=2)
    hybrid_runtime.selection_min_score = 1.5
    weak = resolver.resolve_kits(task="tag a release", limit=2)
    assert (strong["confidence"], weak["confidence"]) == ("medium", "low")
    assert [k["name"] for k in weak["kits"]] == [
        k["name"] for k in strong["kits"]
    ]
    assert not any("always_load_markdown" in k for k in weak["kits"])
    assert weak["gap"] is None
    assert needs_clarification(weak, task_given=True) is None


def test_the_best_kit_decides_whether_a_match_is_weak(hybrid_runtime) -> None:
    """Ensure one similar kit is enough, however unrelated the others are."""
    hybrid_runtime.selection_min_score = 0.5
    result = resolver.resolve_kits(task="tag a release", limit=5)
    assert result["confidence"] == "medium"
    assert "always_load_markdown" in result["kits"][0]


@pytest.mark.parametrize(
    ("reply", "confidence"),
    [({"kits": ["kit-release"]}, "medium"), (LLMError("down"), "low")],
)
def test_a_successful_rerank_overrides_the_score(
    hybrid_runtime,
    monkeypatch: pytest.MonkeyPatch,
    reply: Any,
    confidence: str,
) -> None:
    """Ensure the LLM's verdict decides, and the score when the LLM fails."""
    hybrid_runtime.selection_min_score = 1.5
    monkeypatch.setattr("app.llm.get_llm_backend", lambda _s: _Backend(reply))
    result = resolver.resolve_kits(task="tag a release")
    assert result["confidence"] == confidence


def test_no_match_is_weak_without_embeddings(
    hybrid_runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure keyword selection, which has no score, flags nothing."""
    hybrid_runtime.selection_min_score = 1.5
    monkeypatch.setattr("app.embeddings.is_ready", lambda: False)
    result = resolver.resolve_kits(task="tag a release")
    assert result["engine"] == "bm25"
    assert result["confidence"] == "medium"


@pytest.mark.parametrize("inline_kits", [0, 2])
def test_assemble_inlines_the_requested_number_of_kits(
    hybrid_runtime, inline_kits: int
) -> None:
    """Ensure assemble inlines exactly the top *inline_kits* retrieved kits."""
    engine, selection = select_hybrid(
        "tag a release", limit=3, subject=None, settings=hybrid_runtime
    )
    result = resolver.assemble(
        "tag a release",
        engine,
        selection,
        settings=hybrid_runtime,
        inline_kits=inline_kits,
    )
    inlined = [k for k in result["kits"] if "always_load_markdown" in k]
    assert inlined == result["kits"][:inline_kits]


def test_resolve_kits_hybrid_with_rerank(
    hybrid_runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure a configured LLM reorders the kits and marks the engine."""
    backend = _Backend({"kits": ["kit-db", "kit-release"]})
    monkeypatch.setattr("app.llm.get_llm_backend", lambda _s: backend)
    result = resolver.resolve_kits(task="tag a release", limit=5)
    assert result["engine"] == "hybrid+rerank"
    names = [k["name"] for k in result["kits"]]
    assert names == ["kit-db", "kit-release", "kit-style"]


def test_resolve_kits_hybrid_dedups_within_a_session(
    hybrid_runtime,
) -> None:
    """Ensure session dedup applies to hybrid results as before."""
    hybrid_runtime.resolve_dedup_enabled = True
    hybrid_runtime.resolve_dedup_ttl_seconds = 60
    hybrid_runtime.resolve_dedup_max_sessions = 8
    first = resolver.resolve_kits(task="python", limit=1, session_id="s")
    second = resolver.resolve_kits(task="python", limit=1, session_id="s")
    assert first["kits"][0]["always_load_markdown"]
    assert second["kits"][0]["always_load_markdown"] == ""
    assert second["kits"][0]["already_delivered"]


def test_rerank_rejecting_every_kit_is_a_gap(
    hybrid_runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure no kit at all is a gap with an open question, and the
    always_select kit is still listed."""
    backend = _Backend({"kits": []})
    monkeypatch.setattr("app.llm.get_llm_backend", lambda _s: backend)
    result = resolver.resolve_kits(task="bake sourdough bread", limit=3)
    assert [k["name"] for k in result["kits"]] == ["kit-style"]
    assert "always_load_markdown" not in result["kits"][0]
    assert result["confidence"] == "low"
    assert result["gap"]["reason"] == "no-catalog-match"
    question = needs_clarification(result, task_given=True)
    assert question is not None
    assert question["reason"] == "no_match"
