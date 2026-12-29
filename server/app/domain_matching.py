"""
Which catalog domains a caller's context fits.

The domain descriptions in ``catalog.toml`` are the only thing a catalog
says about what its kits are for, and a cosine similarity between a context
and a description means little by itself: any two texts have some, and a
long or a vague text has more of it with everything. So a context is
compared with each domain *and* with a fixed list of everyday fields
(:data:`EVERYDAY_FIELDS`). It fits a domain when it is about as close to it
as to the closest of those fields, or closer.

* A description is compared phrase by phrase and its best phrase counts.
  Contexts are short, and a phrase such as "web APIs and backend services"
  is close to one of them where the whole list is not.
* The everyday field most like the domain is left out of the comparison: a
  catalog with kits for planning events must not lose against "events".
* Work can belong to two domains, such as a program that makes models for 3D
  printers. The more distant one is then no clear fit, but it is not ruled
  out as long as it beats the everyday fields clearly.

Only the domains of one space are weighed against each other, so what one
space declares never changes which kits of another one fit.

``tests/fixtures/eval/CONTEXT-RESULTS.md`` has the measurements behind this
rule and the defaults of its settings.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.retrieval_index import document_vectors
from app.visibility import Domain

logger = logging.getLogger(__name__)

#: What people ask an assistant about besides any catalog's domains. The list
#: only says what a context may be about instead: it needs to be broad, not
#: complete, and no entry stands for a domain.
EVERYDAY_FIELDS = (
    "Cooking, food and household.",
    "Travel and holidays.",
    "School teaching and education.",
    "Health and medicine.",
    "Law and contracts.",
    "Taxes, accounting and personal finance.",
    "Marketing and advertising.",
    "Human resources and hiring.",
    "Sport and training.",
    "Fiction and creative writing.",
    "Events and celebrations.",
    "Arts, music and design.",
    "Home repair, crafts and gardening.",
    "Science and research.",
    "Customer service and sales.",
    "Politics, administration and charity.",
    "Family, letters and private life.",
    "Manufacturing and real estate.",
)

_PHRASE_END = re.compile(r"[:;,.]\s+")


@dataclass(frozen=True)
class MatchRule:
    """
    When a context fits a domain.

    The score of a domain is the cosine similarity of the context to the
    domain minus that to the closest everyday field.

    :param min_score: The score a matched domain reaches. Slightly negative
        values give a context the benefit of the doubt.
    :param max_gap: How far a matched domain's similarity may lie below that
        of the most similar domain (``0``: the most similar one only). A
        domain further away still matches from *sure_score* on, but is never
        a clear match.
    :param sure_score: The score from which a domain matches clearly. A value
        not above *min_score* makes every match clear, and rules out every
        domain beyond *max_gap*.
    """

    min_score: float
    max_gap: float
    sure_score: float

    def judge(self, score: float, gap: float) -> DomainMatch | None:
        """
        Return the match of a domain, ``None`` when it does not match.

        :param score: Its score.
        :param gap: How far it lies below the most similar domain.
        """
        distant = gap > self.max_gap
        if self.sure_score <= self.min_score:
            matches, sure = not distant and score >= self.min_score, True
        else:
            sure = not distant and score >= self.sure_score
            matches = score >= (self.sure_score if distant else self.min_score)
        return DomainMatch(round(score, 4), sure, distant) if matches else None


@dataclass(frozen=True)
class DomainMatch:
    """
    How a context fits a domain.

    :param score: See :class:`MatchRule`.
    :param sure: Whether it fits clearly. If not, the caller has to judge.
    :param distant: Whether another domain is much closer.
    """

    score: float
    sure: bool
    distant: bool = False


def _phrases(domain: Domain) -> list[str]:
    """Return the phrases of the description, each after the domain's name."""
    name = domain.name.replace("-", " ")
    description = " ".join(domain.description.split()).rstrip(".")
    texts = [f"{name}: {p}" for p in _PHRASE_END.split(description) if p]
    return texts or [name]


def _unit(vectors: Any) -> np.ndarray:
    matrix = np.atleast_2d(np.asarray(vectors, dtype=float))
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return np.asarray(matrix / norms)


def match_domains(
    context: str,
    domains: Sequence[Domain],
    *,
    rule: MatchRule,
    embedder: Any,
    cache_dir: Path,
) -> Mapping[str, DomainMatch] | None:
    """
    Return the domains a caller's *context* fits.

    :param context: What the work is about (not blank).
    :param domains: The domains to compare it with.
    :param rule: When a domain matches.
    :param embedder: An :class:`app.embeddings.Embedder`.
    :param cache_dir: The embeddings cache directory.
    :returns: ``{id: match}``, best first, empty when the context fits none;
        ``None`` when embedding failed, so nothing can be said.
    """
    if not domains:
        return {}
    phrases = [_phrases(domain) for domain in domains]
    try:
        query = _unit(embedder.encode([context]))[0]
        vectors = _unit(
            document_vectors(
                embedder, [*sum(phrases, []), *EVERYDAY_FIELDS], cache_dir
            )
        )
    except Exception as exc:  # noqa: BLE001 - must never break selection
        logger.warning("domain matching failed, nothing is left out: %s", exc)
        return None
    field_vectors = vectors[-len(EVERYDAY_FIELDS) :]
    to_fields = field_vectors @ query
    similarity: dict[str, float] = {}
    score: dict[str, float] = {}
    start = 0
    for domain, own in zip(domains, phrases, strict=True):
        mine = vectors[start : start + len(own)]
        start += len(own)
        similarity[domain.id] = float((mine @ query).max())
        alike = int((mine @ field_vectors.T).max(axis=0).argmax())
        other = float(np.delete(to_fields, alike).max())
        score[domain.id] = similarity[domain.id] - other
    closest: dict[str, float] = {}
    for domain in domains:
        closest[domain.space] = max(
            similarity[domain.id], closest.get(domain.space, -1.0)
        )
    judged = {
        domain.id: rule.judge(
            score[domain.id], closest[domain.space] - similarity[domain.id]
        )
        for domain in sorted(domains, key=lambda d: (-score[d.id], d.id))
    }
    return {i: match for i, match in judged.items() if match is not None}


__all__ = ["EVERYDAY_FIELDS", "DomainMatch", "MatchRule", "match_domains"]
