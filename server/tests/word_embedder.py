"""An embedding model for tests: one axis per field, set by its words."""

from __future__ import annotations

from pathlib import Path

import pytest


class WordEmbedder:
    """
    Text naming a word of a field points along the axis of that field.

    A small constant keeps every text comparable, so text about no field here
    is most like the everyday fields that are about none either.
    """

    model_id = "word-stub"
    _fields = (
        ("network", "router"),
        ("software", "web api"),
        ("transit", "bus"),
        ("cooking", "dinner"),
    )

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Return the vector of each text."""
        return [
            [
                float(any(word in text.lower() for word in words))
                for words in self._fields
            ]
            + [0.2]
            for text in texts
        ]

    @classmethod
    def install(cls, monkeypatch: pytest.MonkeyPatch) -> None:
        """Use it as the configured model, loaded and ready."""
        monkeypatch.setattr("app.embeddings.is_ready", lambda: True)
        monkeypatch.setattr(
            "app.embeddings.get_embedder", lambda _settings: cls()
        )


def match_settings(cache: Path) -> dict[str, object]:
    """Return the settings the match with a context reads."""
    return {
        "embeddings_cache_dir": cache,
        "domain_min_score": -0.08,
        "domain_max_gap": 0.08,
        "domain_sure_score": 0.0,
    }
