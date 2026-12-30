"""Tests for the work beside the requests (``app.spaces.upkeep``)."""

from __future__ import annotations

from collections.abc import Iterator
from threading import Event

import pytest

from app import embeddings
from app.config import get_settings
from app.spaces.upkeep import start_upkeep
from tests.catalogs import Spaces, write_kit
from tests.word_embedder import WordEmbedder


@pytest.fixture(autouse=True)
def _not_ready() -> Iterator[None]:
    embeddings._reset_readiness_for_tests()
    yield
    embeddings._reset_readiness_for_tests()


def test_new_kits_are_embedded_beside_the_requests(
    spaces: Spaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure nobody waits for the model, all spaces are covered whoever is
    asking, and a second run embeds only what a sync brought."""
    go = Event()
    seen: list[str] = []

    class Slow(WordEmbedder):
        def encode(self, texts: list[str]) -> list[list[float]]:
            assert go.wait(timeout=10)
            seen.extend(texts)
            return super().encode(texts)

    monkeypatch.setattr(embeddings, "get_embedder", lambda _s: Slow())
    cache = get_settings().database_path.parent / "embeddings"
    monkeypatch.setenv("QM_EMBEDDINGS_CACHE_DIR", str(cache))
    get_settings.cache_clear()
    for space in ("crew", "other"):
        write_kit(spaces.folder(space), f"{space}-kit", space)
        spaces.sync(space)

    thread = start_upkeep()
    assert not embeddings.is_ready()
    go.set()
    thread.join(timeout=10)
    assert embeddings.is_ready()
    assert embeddings.warmup_progress() == (2, 2)
    assert {text.split()[0] for text in seen} == {"crew", "other", "warmup"}

    seen.clear()
    write_kit(spaces.folder(), "new-kit", "new")
    spaces.sync()
    start_upkeep().join(timeout=10)
    assert [text.split()[0] for text in seen] == ["new", "warmup"]


def test_a_failure_is_only_logged(
    spaces: Spaces,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Ensure a model that cannot be loaded does not end the thread with an
    error: kits are served without it."""

    def fail(_settings: object) -> None:
        raise RuntimeError("download hung")

    monkeypatch.setattr(embeddings, "get_embedder", fail)
    start_upkeep().join(timeout=10)
    assert "upkeep of the kits failed" in caplog.text
