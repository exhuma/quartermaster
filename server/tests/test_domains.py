"""
Tests for matching a caller's context against domains, with stub embedders.
"""

from collections.abc import Mapping
from pathlib import Path

import pytest

from app import retrieval_index
from app.domain_matching import DomainMatch, MatchRule, match_domains
from app.visibility import Domain
from tests.word_embedder import WordEmbedder


def _domain(name: str, description: str, space: str = "crew") -> Domain:
    return Domain(name, name, space, description)


_DOMAINS = [
    _domain("network-operations", "Customer VPNs, and internet access."),
    _domain("software-development", "Apps: web APIs, front ends."),
    _domain("transit-operations", "Bus routes and timetables."),
    _domain("home-cooking", "Dinner recipes and shopping."),
]


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        ("We run routers.", ["network-operations"]),
        ("A web API.", ["software-development"]),
        ("Bus routers.", ["network-operations", "transit-operations"]),
        # As close to its own domain as to the everyday field about cooking.
        ("Plan dinner.", ["home-cooking"]),
        ("We bake bread.", []),
    ],
    ids=["one", "another", "two", "everyday-domain", "none"],
)
def test_a_context_fits_the_domains_it_is_closest_to(
    tmp_path: Path, context: str, expected: list[str]
) -> None:
    """Ensure a context fits every domain it is about, and none when it is
    about something else."""
    retrieval_index.clear_caches()
    matched = match_domains(
        context,
        _DOMAINS,
        rule=MatchRule(0.1, 0.05, 0.1),
        embedder=WordEmbedder(),
        cache_dir=tmp_path,
    )
    assert matched is not None
    assert list(matched) == expected


def test_the_best_phrase_of_a_description_counts(tmp_path: Path) -> None:
    """Ensure a context about one thing of a long list is as close to the
    domain as if the list had nothing else."""
    retrieval_index.clear_caches()

    def score(description: str) -> float:
        matched = match_domains(
            "A web API.",
            [_domain("shop", description)],
            rule=MatchRule(0.1, 0.0, 0.1),
            embedder=WordEmbedder(),
            cache_dir=tmp_path,
        )
        assert matched is not None
        return matched["shop"].score

    assert score("Web APIs.") == score("Bus lines: web APIs, dinner, routers.")


def _names(matched: Mapping[str, DomainMatch], *, sure: bool) -> list[str]:
    """Return the names of the matches that are clear, or not."""
    return [k for k, m in matched.items() if m.sure is sure]


class _Angles:
    """A stub embedder with chosen similarities to the context."""

    model_id = "angles-stub"
    _cosines = {"near": 0.9, "far": 0.7}

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            word = text.partition(":")[0]
            cosine = {"context": 1.0, **self._cosines}.get(word, 0.6)
            vectors.append([cosine, (1 - cosine**2) ** 0.5])
        return vectors


@pytest.mark.parametrize(
    ("rule", "sure", "unsure"),
    [
        (MatchRule(0.0, 0.25, 0.05), ["near", "far"], []),
        (MatchRule(0.0, 0.25, 0.15), ["near"], ["far"]),
        (MatchRule(0.0, 0.15, 0.05), ["near"], ["far"]),
        (MatchRule(0.0, 0.15, 0.15), ["near"], []),
        (MatchRule(0.15, 0.25, 0.2), ["near"], []),
        (MatchRule(0.35, 0.25, 0.4), [], []),
        (MatchRule(0.05, 0.15, 0.05), ["near"], []),
    ],
    ids=[
        "both-clear",
        "low-score",
        "distant",
        "distant-and-low-score",
        "below-the-least-score",
        "none",
        "no-unsure-step",
    ],
)
def test_the_settings_say_how_close_a_domain_must_be(
    tmp_path: Path, rule: MatchRule, sure: list[str], unsure: list[str]
) -> None:
    """Ensure the lead over the everyday fields (here 0.3 and 0.1) and the
    distance to the closest domain (0.2) decide between a clear match, one
    the agent has to judge, and none."""
    retrieval_index.clear_caches()
    matched = match_domains(
        "context",
        [_domain("near", "Near."), _domain("far", "Far.")],
        rule=rule,
        embedder=_Angles(),
        cache_dir=tmp_path,
    )
    assert matched is not None
    assert _names(matched, sure=True) == sure
    assert _names(matched, sure=False) == unsure


def test_a_space_does_not_change_what_fits_another(tmp_path: Path) -> None:
    """Ensure only the domains of one space are weighed against each other:
    the closer domain of another space pushes nothing out."""
    retrieval_index.clear_caches()

    def matched(near_in: str) -> list[str]:
        found = match_domains(
            "context",
            [_domain("near", "Near.", near_in), _domain("far", "Far.")],
            rule=MatchRule(0.0, 0.15, 0.15),
            embedder=_Angles(),
            cache_dir=tmp_path,
        )
        return sorted(found or {})

    assert matched("crew") == ["near"]
    assert matched("other") == ["far", "near"]
