"""Tests for section ranking (``app.sections``)."""

from __future__ import annotations

from app.sections import SectionRef, rank_sections


def _ref(section_id: str, text: str) -> SectionRef:
    return SectionRef(
        kit="k",
        version="v1",
        section_id=section_id,
        title=section_id,
        gloss=text,
        always_load=False,
        bytes=10,
        text=text,
    )


class _KeywordEmbedder:
    """Deterministic keyword-presence embedder."""

    model_id = "fake"
    _words = ("rest", "api", "endpoint", "pytest", "fixtures")

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [
            [1.0 if w in t.lower() else 0.0 for w in self._words] for t in texts
        ]


_REFS = [
    _ref("testing", "Testing. pytest fixtures"),
    _ref("endpoints", "REST endpoints. add a rest api endpoint"),
]


def test_rank_sections_by_word_overlap_without_embedder() -> None:
    """Ensure keyword overlap ranks the related section first."""
    ranked = rank_sections("add a rest api endpoint", _REFS)
    assert ranked[0][0].section_id == "endpoints"
    assert ranked[1][1] == 0.0


def test_rank_sections_by_cosine_with_floor() -> None:
    """Ensure cosine ranks first and sections below the floor score 0."""
    ranked = rank_sections(
        "add a rest api endpoint",
        _REFS,
        embedder=_KeywordEmbedder(),
        min_score=0.3,
    )
    assert ranked[0][0].section_id == "endpoints"
    assert ranked[0][1] > 0.3
    assert ranked[1][1] == 0.0


def test_rank_sections_empty() -> None:
    """Ensure no sections rank to an empty list."""
    assert rank_sections("anything", []) == []
