"""
Section references and their ranking against a task.

``resolve_kits`` inlines a kit's ``always_load`` sections and offers the
others for on-demand fetching. Which of the others it offers, and in what
order, is decided here: each section's title and gloss are matched against
the task, by cosine similarity of embeddings when an embedder is available
and by word overlap otherwise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.embeddings import cosine
from app.kits import read_kit_outline

_WORD_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class SectionRef:
    """
    A kit section plus the text used to rank it against a task.

    :param kit: Owning kit name.
    :param version: Resolved kit version, e.g. ``"v1"``.
    :param section_id: Section id (the file stem), as accepted by
        :func:`app.kits.read_kit`.
    :param title: Human-readable section title.
    :param gloss: One-line section summary.
    :param always_load: Whether the section holds core invariants.
    :param bytes: Section body size in bytes (for budgeting).
    :param text: Ranking text (title + gloss).
    """

    kit: str
    version: str
    section_id: str
    title: str
    gloss: str
    always_load: bool
    bytes: int
    text: str


def refs_from_outline(name: str, outline: dict[str, Any]) -> list[SectionRef]:
    """
    Return the section references of one kit major's outline.

    :param name: Kit name.
    :param outline: The major's :func:`app.kits.read_kit_outline`.
    :returns: One :class:`SectionRef` per section, in document order.
    """
    refs: list[SectionRef] = []
    for section in outline["sections"]:
        title = section["title"]
        gloss = section["gloss"]
        refs.append(
            SectionRef(
                kit=name,
                version=outline["version"],
                section_id=section["id"],
                title=title,
                gloss=gloss,
                always_load=section["always_load"],
                bytes=section["bytes"],
                text=f"{title}. {gloss}".strip(),
            )
        )
    return refs


def build_section_refs(
    kit_names: list[str], version: str | None = None
) -> list[SectionRef]:
    """
    Return section references (with ranking text) for the named kits.

    :param kit_names: Kit names to describe.
    :param version: Optional major version applied to every named kit (the
        resolver passes the major it serves); by default each kit's latest.
    :returns: A flat list of :class:`SectionRef` across all kits, in kit
        then document order.
    """
    refs: list[SectionRef] = []
    for name in kit_names:
        refs += refs_from_outline(name, read_kit_outline(name, version))
    return refs


def _words(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.lower()))


def rank_sections(
    task: str,
    refs: list[SectionRef],
    *,
    embedder: Any = None,
    min_score: float = 0.30,
) -> list[tuple[SectionRef, float]]:
    """
    Rank sections by relevance to *task*, highest first.

    With an embedder, a section scores its cosine similarity to the task,
    or ``0.0`` below *min_score*; without one, the number of words its
    title and gloss share with the task. Ties keep section-id order.

    :param task: The task text.
    :param refs: The sections to rank.
    :param embedder: An :class:`app.embeddings.Embedder`, or ``None``.
    :param min_score: The cosine floor (embedder only).
    :returns: ``(section, score)`` pairs; a score of ``0.0`` means
        unrelated.
    """
    if not refs:
        return []
    scored: list[tuple[SectionRef, float]] = []
    if embedder is not None:
        task_vec = embedder.encode([task])[0]
        vectors = embedder.encode([ref.text for ref in refs])
        for ref, vector in zip(refs, vectors, strict=True):
            score = cosine(task_vec, vector)
            scored.append((ref, score if score >= min_score else 0.0))
    else:
        task_words = _words(task)
        scored = [
            (ref, float(len(task_words & _words(ref.text)))) for ref in refs
        ]
    scored.sort(key=lambda rs: (-rs[1], rs[0].section_id))
    return scored


__all__ = [
    "SectionRef",
    "build_section_refs",
    "rank_sections",
    "refs_from_outline",
]
