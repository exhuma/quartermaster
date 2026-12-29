"""
Free-text search in the text of kits, for the tool ``search_kit_content``.
"""

from __future__ import annotations

from typing import Any

from app.kit_index import KitSection
from app.kits import section_body, usable_kits
from app.visibility import VisibleCatalog, VisibleKit

# Field weights for kit-level search matches: the name, then the summary.
_SEARCH_FIELD_WEIGHTS = {"name": 30, "summary": 20}
_SEARCH_SECTION_TITLE_WEIGHT = 12
_SEARCH_SECTION_GLOSS_WEIGHT = 6
_SEARCH_SECTION_BODY_WEIGHT = 1
_SEARCH_SNIPPET_RADIUS = 60
_SEARCH_MAX_SECTIONS_PER_KIT = 5


def _search_snippet(body: str, term: str) -> str | None:
    """Return a short excerpt of *body* around the first case-insensitive
    occurrence of *term*, or ``None`` if *term* is not present."""
    idx = body.lower().find(term)
    if idx == -1:
        return None
    start = max(0, idx - _SEARCH_SNIPPET_RADIUS)
    end = min(len(body), idx + len(term) + _SEARCH_SNIPPET_RADIUS)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(body) else ""
    return prefix + body[start:end].strip() + suffix


def search_catalog(
    query: str, catalog: VisibleCatalog, limit: int = 20
) -> dict[str, Any]:
    """
    Free-text search across kit names, summaries and instruction content.

    Complements description-based kit selection
    (:func:`app.retrieval.select_hybrid`) for literal-phrase lookups, e.g.
    finding which kit documents a specific config key,
    error message, or code pattern. Scans every visible kit's name,
    summary, and every section's title/gloss/body (latest version only;
    broken kits are skipped, same as kit selection).

    This reads every candidate kit's full section content on every call:
    there is no index or cache.

    :param query: Free-text search phrase. A blank/whitespace-only query
        returns no results.
    :param catalog: What the caller sees.
    :param limit: Maximum number of matching kits to return.
    :returns: ``{"query": query, "results": [...]}``, each result being
        ``{name, version, score, summary, matched_fields, sections}``.
        ``sections`` is capped to the top-scoring matches per kit and
        ``matched_fields`` lists which kit fields matched (``name``,
        ``summary``).
    """
    terms = query.lower().split()
    found = (_search_kit(kit, terms) for kit in usable_kits(catalog)[0])
    results = [result for result in found if result["score"] > 0]
    results.sort(key=lambda r: r["score"], reverse=True)
    return {"query": query, "results": results[:limit]}


def _search_kit(kit: VisibleKit, terms: list[str]) -> dict[str, Any]:
    """Return how well one kit matches."""
    version = kit.kit.latest
    index = kit.kit.index(version)
    fields = {"name": kit.address, "summary": index.summary}
    matched = [
        field
        for field, value in fields.items()
        if any(term in value.lower() for term in terms)
    ]
    sections: list[dict[str, Any]] = []
    for section in index.sections:
        body = section_body(kit.kit.section_file(version, section))
        score, snippet = _search_section(section, body, terms)
        if score > 0:
            sections.append(
                {
                    "id": section.id,
                    "title": section.title,
                    "snippet": snippet,
                    "score": score,
                }
            )
    sections.sort(key=lambda s: s["score"], reverse=True)
    return {
        "name": kit.address,
        "version": version,
        "score": sum(_SEARCH_FIELD_WEIGHTS[field] for field in matched)
        + sum(s["score"] for s in sections),
        "summary": index.summary,
        "matched_fields": matched,
        "sections": sections[:_SEARCH_MAX_SECTIONS_PER_KIT],
    }


def _search_section(
    section: KitSection, body: str, terms: list[str]
) -> tuple[float, str]:
    """Return the score of one section and an excerpt of its first match."""
    score = 0.0
    snippet = None
    title, gloss, text = (
        section.title.lower(),
        section.gloss.lower(),
        body.lower(),
    )
    for term in terms:
        if term in title:
            score += _SEARCH_SECTION_TITLE_WEIGHT
        if term in gloss:
            score += _SEARCH_SECTION_GLOSS_WEIGHT
        score += _SEARCH_SECTION_BODY_WEIGHT * text.count(term)
        snippet = snippet or _search_snippet(body, term)
    return score, snippet or ""
