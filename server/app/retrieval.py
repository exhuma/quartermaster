"""
How ``resolve_kits`` selects kits: hybrid retrieval over kit descriptions.

Every kit major the caller may see is one retrieval document
(:mod:`app.retrieval_documents`). A task is matched against those documents
twice, by keyword (BM25, :mod:`bm25s`) and by meaning (cosine over
:mod:`app.embeddings` vectors), and the two rankings are fused with
reciprocal rank fusion. When an LLM backend is configured (:mod:`app.llm`),
it reorders the top candidates and may drop the ones that do not fit; any
failure keeps the fused order.

A caller may describe its context: what the project or team the task is for
does. The context never selects kits by itself. When it matches a catalog
domain (:mod:`app.domains`), the kits that fit the context form one more
ranked list in the fusion, weighted by ``QM_DOMAIN_BOOST_WEIGHT``: the kits
tagged with a matched domain, and the untagged kits, which fit every
domain, each by the tags of the major the caller is served. Only the kits
made for other domains get no push, and no kit is removed. The rerank sees
the context and each candidate's domain tags.

The response scales with the number of kits returned, never with the
catalog: only the fused top candidates reach the reranker, and only the top
*limit* reach the caller.

Document embeddings and BM25 indexes are cached by
:mod:`app.retrieval_index`: editing one kit re-embeds that kit's documents
and nothing else.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from app import domains as domains_mod
from app.catalog.layering import CTX_SUBJECT
from app.catalog.layering import resolve_subject as _resolve_subject
from app.rerank import rerank, rerank_outcome
from app.retrieval_documents import (
    KitDocument,
    build_documents,
    served_domains,
)
from app.retrieval_index import bm25_index, cosines, tokenize

logger = logging.getLogger(__name__)

ENGINE_HYBRID = "hybrid"
ENGINE_BM25 = "bm25"
RERANK_SUFFIX = "+rerank"
#: The only ``reasons`` entry of an ``always_select`` kit appended after the
#: ``limit`` cut.
ALWAYS_SELECT_REASON = "always-select"
#: Stands for the domain of an untagged kit the caller's context boosted: it
#: fits any domain. Its reason reads ``domain:*``; domain ids never contain
#: ``*``.
ANY_DOMAIN = "*"
RETRIEVAL_ENGINES = frozenset(
    {
        ENGINE_HYBRID,
        ENGINE_BM25,
        ENGINE_HYBRID + RERANK_SUFFIX,
        ENGINE_BM25 + RERANK_SUFFIX,
    }
)

# Reciprocal rank fusion constant. 60 is the value of the original RRF paper
# and the common default; the eval showed no gain from tuning it.
RRF_K = 60


@dataclass(frozen=True)
class Hit:
    """
    One retrieved kit.

    :param doc: The best-scoring document of the kit.
    :param score: Fused reciprocal-rank score.
    :param bm25_rank: 1-based BM25 rank, ``None`` if no keyword matched.
    :param dense_rank: 1-based embedding rank, ``None`` without embeddings.
    :param cosine: Cosine similarity to the task, ``None`` without
        embeddings.
    :param domains: Why the context boosted the kit: the matched domains it
        is tagged with, or ``(ANY_DOMAIN,)`` for an untagged kit.
    """

    doc: KitDocument
    score: float
    bm25_rank: int | None
    dense_rank: int | None
    cosine: float | None
    domains: tuple[str, ...] = ()


@dataclass(frozen=True)
class CallerScope:
    """
    What selection knows about the caller's project besides the task.

    :param context: What the project or team the task is for does (free
        text): it boosts the kits of the domains it matches, and the rerank
        sees it. ``None`` or blank for no context.
    :param pins: The caller's per-kit major-version pins: a kit fits the
        domains of the major it is served at (see
        :func:`app.retrieval_documents.served_domains`).
    """

    context: str | None = None
    pins: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class DomainBoost:
    """
    The push a caller's context gives the kits that fit it.

    :param matched: The domains the context matched, ``{id: score}``, best
        first (:func:`app.domains.match_domains`); empty for no push.
    :param weight: The weight of the domain list relative to the task's
        rankings together (one or two), so that it means the same with and
        without embeddings; ``0`` for no push.
    :param fit: The domain tags of the major each kit is served at
        (:func:`app.retrieval_documents.served_domains`); a kit missing
        from it fits by the tags of its own document.
    """

    matched: Mapping[str, float]
    weight: float
    fit: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


# --- retrieval ---------------------------------------------------------------


def _ranks(scores: np.ndarray, keep: np.ndarray) -> dict[int, int]:
    """Return ``{doc index: 1-based rank}`` over the kept documents."""
    order = sorted(np.flatnonzero(keep), key=lambda i: -float(scores[i]))
    return {int(i): rank for rank, i in enumerate(order, start=1)}


def _cosines(
    task: str, docs: Sequence[KitDocument], embedder: Any, cache_dir: Path
) -> np.ndarray | None:
    try:
        return cosines(embedder, task, docs, cache_dir)
    except Exception as exc:  # noqa: BLE001 - embeddings must never break it
        logger.warning("embedding retrieval failed, BM25 only: %s", exc)
        return None


def retrieve(
    task: str,
    docs: Sequence[KitDocument],
    *,
    embedder: Any = None,
    cache_dir: Path | None = None,
    top_n: int = 25,
    rrf_k: int = RRF_K,
    boost: DomainBoost | None = None,
) -> list[Hit]:
    """
    Rank kits for *task* by fused BM25 and embedding ranks.

    A document enters the BM25 ranking only when it shares a keyword with
    the task; with an embedder every document is in the embedding ranking.
    Each kit appears once, with its best major. With a *boost*, the domain
    list is fused in before the *top_n* cut (:func:`_boost`).

    :param task: The task text.
    :param docs: The caller's documents
        (:func:`app.retrieval_documents.build_documents`).
    :param embedder: An embedder, or ``None`` for BM25 alone.
    :param cache_dir: The embeddings cache directory (needed with an
        embedder).
    :param top_n: Number of kits to return.
    :param rrf_k: The reciprocal rank fusion constant.
    :param boost: The push of the caller's context, ``None`` for none.
    :returns: Up to *top_n* hits, best first.
    """
    if not docs or not task.strip():
        return []
    query = tokenize([task])[0]
    bm25 = (
        np.asarray(bm25_index(docs).get_scores(query))
        if query
        else np.zeros(len(docs))
    )
    bm25_ranks = _ranks(bm25, bm25 > 0)
    cos = None
    if embedder is not None and cache_dir is not None:
        cos = _cosines(task, docs, embedder, cache_dir)
    dense_ranks = (
        _ranks(cos, np.ones(len(docs), dtype=bool)) if cos is not None else {}
    )

    hits: list[Hit] = []
    for i, doc in enumerate(docs):
        b, d = bm25_ranks.get(i), dense_ranks.get(i)
        if b is None and d is None:
            continue
        score = sum(1.0 / (rrf_k + r) for r in (b, d) if r is not None)
        hits.append(
            Hit(
                doc=doc,
                score=score,
                bm25_rank=b,
                dense_rank=d,
                cosine=None if cos is None else float(cos[i]),
            )
        )
    hits.sort(key=_by_score)
    if boost is not None and boost.matched and boost.weight > 0:
        weight = boost.weight * (1 if cos is None else 2)
        hits = sorted(_boost(hits, boost, weight, rrf_k), key=_by_score)
    seen: set[str] = set()
    best: list[Hit] = []
    for hit in hits:
        if hit.doc.name not in seen:
            seen.add(hit.doc.name)
            best.append(hit)
    return best[:top_n]


def _by_score(hit: Hit) -> tuple[float, str, str]:
    return -hit.score, hit.doc.name, hit.doc.version


def _boost(
    hits: Sequence[Hit],
    boost: DomainBoost,
    weight: float,
    rrf_k: int,
) -> list[Hit]:
    """
    Fuse the domain list into *hits* (fused, best first).

    The list holds the kits that fit the context, in their fused order: a
    kit served at a major tagged with a matched domain, or with no domain
    at all (it fits every domain). The majors of one kit share its rank and
    its fit. Each adds ``weight / (rrf_k + rank)`` to its score. A kit made
    only for other domains keeps its score: the boost reorders, it never
    removes.
    """
    ranks: dict[str, int] = {}
    boosted = []
    for hit in hits:
        kit_tags = boost.fit.get(hit.doc.name, hit.doc.domains)
        tags = tuple(t for t in kit_tags if t in boost.matched)
        if tags or not kit_tags:
            rank = ranks.setdefault(hit.doc.name, len(ranks) + 1)
            score = hit.score + weight / (rrf_k + rank)
            hit = replace(hit, score=score, domains=tags or (ANY_DOMAIN,))
        boosted.append(hit)
    return boosted


# --- the resolve_kits selection ----------------------------------------------


def _is_weak(hits: Sequence[Hit], min_score: float) -> bool:
    """Return whether no hit is as similar to the task as *min_score*.

    Never without embeddings, or when *min_score* is 0.
    """
    cosines = [h.cosine for h in hits if h.cosine is not None]
    return bool(cosines) and min_score > 0 and max(cosines) < min_score


def _candidate(
    hit: Hit, rerank_rank: int | None, confidence: str
) -> dict[str, Any]:
    reasons = []
    if hit.bm25_rank is not None:
        reasons.append(f"bm25:#{hit.bm25_rank}")
    if hit.dense_rank is not None:
        reasons.append(f"embedding:#{hit.dense_rank}")
    reasons += [f"domain:{d}" for d in hit.domains]
    if rerank_rank is not None:
        reasons.append(f"rerank:#{rerank_rank}")
    return _entry(hit.doc, round(hit.score, 4), confidence, reasons)


def _entry(
    doc: KitDocument, score: float, confidence: str, reasons: list[str]
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": doc.name,
        "latest_version": doc.latest_version,
        "score": score,
        "confidence": confidence,
        "reasons": reasons,
        "summary": doc.summary,
    }
    if doc.always_select:
        entry["always_select"] = True
    if doc.requires_tools:
        entry["requires_tools"] = list(doc.requires_tools)
    return entry


#: Default for :func:`select_hybrid`'s *backend*: the configured LLM.
CONFIGURED = object()


def _runtime(settings: Any, backend: Any) -> tuple[Any, Path | None, Any]:
    """Return ``(embedder, cache_dir, llm_backend)`` from *settings*."""
    from app.embeddings import get_embedder, is_ready
    from app.llm import get_llm_backend

    if settings is None:
        return None, None, None if backend is CONFIGURED else backend
    # No embedder until the startup warmup is done, so a request never races
    # it into a second model load.
    embedder = get_embedder(settings) if is_ready() else None
    if backend is CONFIGURED:
        backend = get_llm_backend(settings)
    return embedder, Path(settings.embeddings_cache_dir), backend


def _match_context(
    scope: CallerScope,
    docs: Sequence[KitDocument],
    subject: Any,
    settings: Any,
    embedder: Any,
) -> DomainBoost:
    """
    Return the push the context of *scope* gives the kits that fit it.

    The context is matched against the declared domains of the majors the
    caller is served at. Nothing matches without a context, a boost weight
    in *settings* or a served major with a tag.
    """
    weight = getattr(settings, "domain_boost_weight", 0.0)
    if not scope.context or weight <= 0 or not any(d.domains for d in docs):
        return DomainBoost({}, weight)
    caller = _resolve_subject(subject)
    fit = served_domains(docs, scope.pins, caller)
    tags = {tag for kit_tags in fit.values() for tag in kit_tags}
    if not tags:
        return DomainBoost({}, weight)
    registry, _problems = domains_mod.load_registry(caller)
    matched = domains_mod.match_domains(
        scope.context,
        [registry[tag] for tag in sorted(tags) if tag in registry],
        rule=domains_mod.MatchRule(
            settings.domain_min_score, settings.domain_max_gap
        ),
        embedder=embedder,
        cache_dir=Path(settings.embeddings_cache_dir),
    )
    return DomainBoost(matched, weight, fit)


def _run_rerank(
    backend: Any,
    task: str,
    hits: list[Hit],
    settings: Any,
    context: str | None,
) -> tuple[list[Hit] | None, dict[str, Any]]:
    """Return the reranked hits (``None`` on failure) and ``{ms, outcome}``."""
    timeout = getattr(settings, "llm_timeout_seconds", 8.0)
    started = time.perf_counter()
    reranked = rerank(backend, task, hits, timeout=timeout, context=context)
    return reranked, {
        "ms": round((time.perf_counter() - started) * 1000, 1),
        "outcome": rerank_outcome(hits, reranked),
    }


def _always_selected(
    docs: Sequence[KitDocument], chosen: set[str]
) -> list[dict[str, Any]]:
    """Return the entries of the ``always_select`` kits not *chosen*."""
    forced: dict[str, dict[str, Any]] = {}
    for doc in docs:
        if doc.always_select and doc.name not in chosen:
            forced.setdefault(
                doc.name, _entry(doc, 0.0, "low", [ALWAYS_SELECT_REASON])
            )
    return list(forced.values())


def select_hybrid(
    task: str,
    *,
    limit: int = 8,
    subject: Any = CTX_SUBJECT,
    settings: Any = None,
    backend: Any = CONFIGURED,
    scope: CallerScope | None = None,
) -> tuple[str, dict[str, Any]]:
    """
    Select kits for *task* by hybrid retrieval (and an optional rerank).

    ``always_select`` kits are appended after the *limit* cut.
    The match is weak when no retrieved kit reaches the
    ``selection_min_score`` cosine similarity; the kits are still returned.
    A successful rerank decides instead of the score.

    :param task: The task text.
    :param limit: Maximum number of retrieved kits.
    :param subject: As for
        :func:`app.retrieval_documents.build_documents`.
    :param settings: Application settings; ``None`` runs BM25 alone with the
        default candidate count and no domain boost.
    :param backend: The LLM backend for the rerank: the configured one by
        default, ``None`` for no rerank.
    :param scope: The caller's context and pins (:class:`CallerScope`);
        ``None`` for neither.
    :returns: ``(engine, selection)``; *engine* is ``hybrid`` or ``bm25``
        (no embedder), with ``+rerank`` when an LLM reordered the result.
        *selection* is ``{candidates, retrieved, rerank, confidence,
        coverage, domains, warnings}``: each candidate
        ``{name, latest_version, score, confidence, reasons, summary}``
        (plus ``always_select`` and ``requires_tools`` when set), with a
        ``domain:<id>`` reason per matched domain that boosted it
        (``domain:*`` for an untagged kit, see :data:`ANY_DOMAIN`); an
        appended ``always_select`` kit has the reasons
        ``[ALWAYS_SELECT_REASON]``; *retrieved* is the number of fused
        candidates before the rerank and the *limit* cut; *rerank* is
        ``None`` when no LLM ran, else ``{ms, outcome}`` with *outcome*
        ``changed``, ``unchanged`` or ``failed`` (the fused order was
        kept); *confidence* is ``low`` when no kit was retrieved or the match
        is weak, else ``medium``; *coverage* is ``1.0`` when any kit was
        retrieved, else ``0.0``; *domains* lists the domains the context
        matched, ``{id, score}`` each, best first (empty without a context,
        matched domain or boost).
    """
    embedder, cache_dir, backend = _runtime(settings, backend)
    scope = scope or CallerScope()
    context = (scope.context or "").strip() or None
    docs, warnings = build_documents(subject)
    boost = _match_context(
        replace(scope, context=context), docs, subject, settings, embedder
    )
    hits = retrieve(
        task,
        docs,
        embedder=embedder,
        cache_dir=cache_dir,
        top_n=max(limit, getattr(settings, "selection_candidates", 25)),
        boost=boost,
    )
    engine = ENGINE_HYBRID if embedder is not None else ENGINE_BM25
    retrieved = len(hits)
    rerank_info: dict[str, Any] | None = None
    weak = _is_weak(hits, getattr(settings, "selection_min_score", 0.0))
    if backend is not None and hits:
        reranked, rerank_info = _run_rerank(
            backend, task, hits, settings, context
        )
        if reranked is not None:
            engine += RERANK_SUFFIX
            hits, weak = reranked, False
    confidence = "low" if weak or not hits else "medium"
    selected = [
        _candidate(h, i if engine.endswith(RERANK_SUFFIX) else None, confidence)
        for i, h in enumerate(hits[: max(1, min(limit, 30))], 1)
    ]
    return engine, {
        "candidates": selected
        + _always_selected(docs, {c["name"] for c in selected}),
        "retrieved": retrieved,
        "rerank": rerank_info,
        "confidence": confidence,
        "coverage": 1.0 if selected else 0.0,
        "domains": [{"id": i, "score": s} for i, s in boost.matched.items()],
        "warnings": warnings,
    }


__all__ = [
    "ALWAYS_SELECT_REASON",
    "ANY_DOMAIN",
    "ENGINE_BM25",
    "ENGINE_HYBRID",
    "RERANK_SUFFIX",
    "RETRIEVAL_ENGINES",
    "CallerScope",
    "DomainBoost",
    "Hit",
    "retrieve",
    "select_hybrid",
]
