"""
Tests for the local-embedding inference engine.

A deterministic fake embedder (keyword bag-of-words) stands in for the real
ONNX model so the pipeline, thresholding, and on-disk cache are exercised
with no model download or network. The real-model path is covered by a
single ``slow`` test that is skipped by default.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app import embeddings
from app.embeddings import cosine, get_embedder
from app.visibility import VisibleCatalog, folder_catalog
from tests.catalogs import write_kit

_KEYWORDS = [
    "python",
    "fastapi",
    "typescript",
    "vue",
    "rest",
    "api",
    "frontend",
    "backend",
    "testing",
]


class FakeEmbedder:
    """Deterministic keyword-presence embedder for tests."""

    model_id = "fake-test-model"

    def __init__(self) -> None:
        self.calls = 0

    def encode(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        out: list[list[float]] = []
        for text in texts:
            lowered = text.lower()
            out.append([1.0 if kw in lowered else 0.0 for kw in _KEYWORDS])
        return out


@pytest.fixture()
def catalog(tmp_path: Path) -> VisibleCatalog:
    """One kit."""
    write_kit(tmp_path / "kits", "kit-alpha", "add endpoints to a rest api")
    return folder_catalog(tmp_path / "kits")


def test_cosine_basic() -> None:
    assert cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine([0.0, 0.0], [1.0, 1.0]) == 0.0  # zero vector guard


def test_get_embedder_disabled_returns_none() -> None:
    settings = type(
        "S",
        (),
        {"embeddings_enabled": False, "embeddings_model": "x"},
    )()
    assert get_embedder(settings) is None


@pytest.fixture(autouse=True)
def _reset_embeddings_module_state():
    # get_embedder memoizes FastEmbedEmbedder instances and warm_up flips a
    # process-wide readiness flag; both are module-level state that must
    # not leak across tests.
    embeddings._reset_embedder_cache_for_tests()
    embeddings._reset_readiness_for_tests()
    yield
    embeddings._reset_embedder_cache_for_tests()
    embeddings._reset_readiness_for_tests()


def test_get_embedder_memoizes_by_model_cache_dir_and_threads(
    tmp_path: Path,
) -> None:
    settings = type(
        "S",
        (),
        {
            "embeddings_enabled": True,
            "embeddings_model": "fake",
            "embeddings_cache_dir": tmp_path,
            "embeddings_threads": 2,
        },
    )()
    first = get_embedder(settings)
    second = get_embedder(settings)
    assert first is second

    other_threads = type(
        "S",
        (),
        {
            "embeddings_enabled": True,
            "embeddings_model": "fake",
            "embeddings_cache_dir": tmp_path,
            "embeddings_threads": 4,
        },
    )()
    assert get_embedder(other_threads) is not first


def test_fastembed_embedder_forwards_threads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class _StubTextEmbedding:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

        def embed(self, texts: list[str]) -> list[list[float]]:
            return [[0.0] for _ in texts]

    # The stub replaces the real class, but the module must still import.
    fastembed = pytest.importorskip("fastembed")

    monkeypatch.setattr(fastembed, "TextEmbedding", _StubTextEmbedding)

    embedder = embeddings.FastEmbedEmbedder("fake-model", threads=3)
    embedder.encode(["hello"])
    assert captured["threads"] == 3


def test_warm_up_sets_readiness_flag(
    catalog: VisibleCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeEmbedder()
    monkeypatch.setattr(embeddings, "get_embedder", lambda _s: fake)
    settings = type(
        "S",
        (),
        {
            "embeddings_enabled": True,
            "embeddings_model": "fake",
            "embeddings_cache_dir": tmp_path,
            "embeddings_warmup_niceness": 0,
        },
    )()

    assert embeddings.is_ready() is False
    assert embeddings.warm_up(settings, catalog) is True
    assert embeddings.is_ready() is True


def test_warm_up_leaves_readiness_flag_unset_on_failure(
    catalog: VisibleCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(embeddings, "get_embedder", lambda _s: None)
    assert embeddings.warm_up(object(), catalog) is False
    assert embeddings.is_ready() is False


def test_warm_up_applies_configured_niceness(
    catalog: VisibleCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeEmbedder()
    monkeypatch.setattr(embeddings, "get_embedder", lambda _s: fake)
    calls: list[int] = []
    monkeypatch.setattr(embeddings.os, "nice", calls.append)
    settings = type(
        "S",
        (),
        {
            "embeddings_enabled": True,
            "embeddings_model": "fake",
            "embeddings_cache_dir": tmp_path,
            "embeddings_warmup_niceness": 15,
        },
    )()

    embeddings.warm_up(settings, catalog)

    assert calls == [15]


def test_warm_up_tolerates_niceness_not_supported(
    catalog: VisibleCatalog,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeEmbedder()
    monkeypatch.setattr(embeddings, "get_embedder", lambda _s: fake)

    def _boom(_n: int) -> None:
        raise OSError("not supported on this platform")

    monkeypatch.setattr(embeddings.os, "nice", _boom)
    settings = type(
        "S",
        (),
        {
            "embeddings_enabled": True,
            "embeddings_model": "fake",
            "embeddings_cache_dir": tmp_path,
            "embeddings_warmup_niceness": 10,
        },
    )()

    # Must not raise, and warmup still completes. The failure logs at
    # WARNING (not DEBUG) so a blocked syscall — e.g. under a restrictive
    # container seccomp profile — is visible in default-level logs.
    with caplog.at_level("WARNING", logger=embeddings.logger.name):
        assert embeddings.warm_up(settings, catalog) is True
    assert embeddings.is_ready() is True
    assert any("niceness" in r.message for r in caplog.records)


def test_warmup_thread_niceness_reads_back_applied_value(
    catalog: VisibleCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeEmbedder()
    monkeypatch.setattr(embeddings, "get_embedder", lambda _s: fake)
    monkeypatch.setattr(embeddings.os, "nice", lambda n: n)
    monkeypatch.setattr(embeddings.os, "getpriority", lambda _which, _who: 15)
    settings = type(
        "S",
        (),
        {
            "embeddings_enabled": True,
            "embeddings_model": "fake",
            "embeddings_cache_dir": tmp_path,
            "embeddings_warmup_niceness": 15,
        },
    )()

    assert embeddings.warmup_thread_niceness() is None
    embeddings.warm_up(settings, catalog)
    assert embeddings.warmup_thread_niceness() == 15


def test_warmup_thread_niceness_none_when_query_unsupported(
    catalog: VisibleCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeEmbedder()
    monkeypatch.setattr(embeddings, "get_embedder", lambda _s: fake)
    monkeypatch.setattr(embeddings.os, "nice", lambda n: n)

    def _boom(_which: int, _who: int) -> int:
        raise OSError("not supported")

    monkeypatch.setattr(embeddings.os, "getpriority", _boom)
    settings = type(
        "S",
        (),
        {
            "embeddings_enabled": True,
            "embeddings_model": "fake",
            "embeddings_cache_dir": tmp_path,
            "embeddings_warmup_niceness": 10,
        },
    )()

    embeddings.warm_up(settings, catalog)
    assert embeddings.warmup_thread_niceness() is None


def test_warm_up_loads_model_and_caches_documents(
    catalog: VisibleCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure warmup embeds the kit documents and caches them on disk."""
    from app import retrieval_index

    retrieval_index.clear_caches()
    fake = FakeEmbedder()
    monkeypatch.setattr(embeddings, "get_embedder", lambda _s: fake)
    settings = type(
        "S",
        (),
        {
            "embeddings_enabled": True,
            "embeddings_model": "fake",
            "embeddings_cache_dir": tmp_path / "emb",
        },
    )()

    assert embeddings.warm_up(settings, catalog) is True
    assert fake.calls > 0
    assert list((tmp_path / "emb" / "documents").glob("*.json"))
    assert embeddings.warmup_progress() == (1, 1)


def test_get_embedder_returns_none_without_fastembed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Ensure a missing ``fastembed`` degrades with one warning."""
    # A None entry makes ``import fastembed`` raise ImportError.
    monkeypatch.setitem(sys.modules, "fastembed", None)
    settings = type(
        "S",
        (),
        {
            "embeddings_enabled": True,
            "embeddings_model": "fake",
            "embeddings_cache_dir": tmp_path,
            "embeddings_threads": 2,
        },
    )()
    with caplog.at_level("WARNING", logger="app.embeddings"):
        assert get_embedder(settings) is None
        assert get_embedder(settings) is None
    warnings = [r for r in caplog.records if "embeddings unavailable" in r.msg]
    assert len(warnings) == 1
