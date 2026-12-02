"""
How ``resolve_kits`` selects kits: hybrid retrieval over kit descriptions.

Every kit major the caller may see becomes one retrieval document: the kit
name, the major's summary (the ``description`` of its generated
``SKILL.md``) and the title and gloss of each section. A task is matched
against those documents twice, by keyword (BM25, :mod:`bm25s`) and by
meaning (cosine over :mod:`app.embeddings` vectors), and the two rankings
are fused with reciprocal rank fusion. When an LLM backend is configured
(:mod:`app.llm`), it reorders the top candidates and may drop the ones that
do not fit; any failure keeps the fused order.

The response scales with the number of kits returned, never with the
catalog: only the fused top candidates reach the reranker, and only the top
*limit* reach the caller.

Visibility follows the kit read path: documents come from
:func:`app.kits._catalog_entries` and :func:`app.kits.read_kit_outline` for
the caller's layers, so a caller only ever retrieves public kits and their
own private ones.

Document embeddings are cached per document, keyed by the SHA-256 of the
embedding model id and the document text: in memory, and on disk under
``<embeddings_cache_dir>/documents/`` for public kits (private kits stay in
memory only). Editing one kit re-embeds that kit's documents and nothing
else. The BM25 index is rebuilt when the set of document digests changes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import bm25s
import numpy as np

from app import kits as kits_mod
from app.catalog.layering import CTX_SUBJECT, PRIVATE_LAYER_NAME
from app.catalog.layering import resolve_subject as _resolve_subject

logger = logging.getLogger(__name__)

ENGINE_HYBRID = "hybrid"
ENGINE_BM25 = "bm25"
RERANK_SUFFIX = "+rerank"
#: The only ``reasons`` entry of an ``always_select`` kit appended after the
#: ``limit`` cut.
ALWAYS_SELECT_REASON = "always-select"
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

_MEMO_MAX = 8192
_BM25_CACHE_MAX = 8


@dataclass(frozen=True)
class KitDocument:
    """
    One kit major as a retrieval document.

    :param name: Kit name.
    :param version: Major version label.
    :param text: The indexed text: name, summary, section titles and glosses.
    :param summary: The major's ``index.toml`` summary (the skill
        description): returned to the caller and shown to the reranker.
    :param latest_version: The kit's latest major.
    :param always_select: The manifest ``always_select`` flag.
    :param requires_tools: The manifest ``requires_tools``.
    :param private: Whether the kit comes from the caller's private overlay
        (its embedding is never written to disk).
    """

    name: str
    version: str
    text: str
    summary: str
    latest_version: str
    always_select: bool
    requires_tools: tuple[str, ...]
    private: bool

    @property
    def digest(self) -> str:
        """SHA-256 of :attr:`text`."""
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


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
    """

    doc: KitDocument
    score: float
    bm25_rank: int | None
    dense_rank: int | None
    cosine: float | None


def document_text(
    name: str,
    summary: str,
    sections: Sequence[dict[str, Any]],
    *,
    glosses: bool,
) -> str:
    """
    Compose the retrieval text of one kit major.

    :param name: Kit name; hyphens become spaces so its words are tokens.
    :param summary: The major's summary.
    :param sections: Outline sections (``title`` and ``gloss`` are used).
    :param glosses: Add one ``title: gloss`` line per section.
    :returns: The document text.
    """
    lines = [name.replace("-", " "), summary]
    if glosses:
        lines += [f"{s['title']}: {s['gloss']}" for s in sections]
    return "\n".join(line for line in lines if line)


def build_documents(
    subject: Any = CTX_SUBJECT, *, glosses: bool = True
) -> tuple[list[KitDocument], list[dict[str, str]]]:
    """
    Return one document per kit major the caller can see.

    :param subject: ``CTX_SUBJECT`` (the request's caller), a subject, or
        ``None`` for public kits only.
    :param glosses: Include section titles and glosses in the text.
    :returns: ``(documents, warnings)``; the warnings are the catalog
        warnings of the kit selector (kits skipped for a bad manifest).
    """
    sub = _resolve_subject(subject)
    entries, warnings = kits_mod._catalog_entries(subject=sub)
    docs: list[KitDocument] = []
    for info, app in entries:
        for version in info.versions:
            try:
                outline = kits_mod.read_kit_outline(
                    info.name, version, subject=sub
                )
            except (
                kits_mod.KitNotFoundError,
                kits_mod.KitVersionNotFoundError,
                ValueError,
                OSError,
            ) as exc:
                logger.warning(
                    "kit %r %s not indexed: %s", info.name, version, exc
                )
                continue
            docs.append(
                KitDocument(
                    name=info.name,
                    version=version,
                    text=document_text(
                        info.name,
                        str(outline["summary"]),
                        outline["sections"],
                        glosses=glosses,
                    ),
                    summary=str(outline["summary"]),
                    latest_version=info.latest_version,
                    always_select=app.always_select,
                    requires_tools=tuple(app.requires_tools),
                    private=info.source_layer == PRIVATE_LAYER_NAME,
                )
            )
    return docs, warnings


# --- embeddings, cached per document ---------------------------------------

_memo: dict[str, list[float]] = {}
_memo_lock = threading.Lock()


def _vector_key(model_id: str, text: str) -> str:
    payload = f"{model_id}\0{text}".encode()
    return hashlib.sha256(payload).hexdigest()


def _read_vector(path: Path) -> list[float] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, list) else None


def _write_vector(path: Path, vector: list[float]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(vector), encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:  # caching is best-effort
        logger.warning("could not write document embedding: %s", exc)


def document_vectors(
    embedder: Any, docs: Sequence[KitDocument], cache_dir: Path
) -> list[list[float]]:
    """
    Return one embedding per document, encoding only uncached ones.

    :param embedder: An :class:`app.embeddings.Embedder`.
    :param docs: The documents.
    :param cache_dir: The embeddings cache directory; vectors of public
        documents are stored under ``documents/`` there.
    :returns: Vectors in document order.
    """
    keys = [_vector_key(embedder.model_id, d.text) for d in docs]
    vectors: dict[str, list[float]] = {}
    missing: list[int] = []
    store = cache_dir / "documents"
    for i, (doc, key) in enumerate(zip(docs, keys, strict=True)):
        cached = _memo.get(key)
        if cached is None and not doc.private:
            cached = _read_vector(store / f"{key}.json")
        if cached is None:
            missing.append(i)
        else:
            vectors[key] = cached
    if missing:
        encoded = embedder.encode([docs[i].text for i in missing])
        for i, vector in zip(missing, encoded, strict=True):
            vectors[keys[i]] = vector
            if not docs[i].private:
                _write_vector(store / f"{keys[i]}.json", vector)
    with _memo_lock:
        if len(_memo) + len(vectors) > _MEMO_MAX:
            _memo.clear()
        _memo.update(vectors)
    return [vectors[k] for k in keys]


# --- BM25, rebuilt when the document set changes ---------------------------

_bm25_cache: OrderedDict[tuple[str, ...], bm25s.BM25] = OrderedDict()
_bm25_lock = threading.Lock()


def tokenize(texts: list[str]) -> list[list[str]]:
    """Return the BM25 tokens of each text (lowercase, English stopwords
    removed)."""
    tokens = bm25s.tokenize(
        texts, stopwords="en", return_ids=False, show_progress=False
    )
    return [list(t) for t in tokens]  # type: ignore[union-attr]


def _bm25_index(docs: Sequence[KitDocument]) -> bm25s.BM25:
    key = tuple(d.digest for d in docs)
    with _bm25_lock:
        index = _bm25_cache.get(key)
        if index is not None:
            _bm25_cache.move_to_end(key)
            return index
    index = bm25s.BM25()
    index.index(tokenize([d.text for d in docs]), show_progress=False)
    with _bm25_lock:
        _bm25_cache[key] = index
        while len(_bm25_cache) > _BM25_CACHE_MAX:
            _bm25_cache.popitem(last=False)
    return index


def clear_caches() -> None:
    """Drop the in-memory vector memo and BM25 indexes (test hook)."""
    with _memo_lock:
        _memo.clear()
    with _bm25_lock:
        _bm25_cache.clear()


# --- retrieval ---------------------------------------------------------------


def _ranks(scores: np.ndarray, keep: np.ndarray) -> dict[int, int]:
    """Return ``{doc index: 1-based rank}`` over the kept documents."""
    order = sorted(np.flatnonzero(keep), key=lambda i: -float(scores[i]))
    return {int(i): rank for rank, i in enumerate(order, start=1)}


def _cosines(
    task: str, docs: Sequence[KitDocument], embedder: Any, cache_dir: Path
) -> np.ndarray | None:
    try:
        matrix = np.asarray(document_vectors(embedder, docs, cache_dir))
        query = np.asarray(embedder.encode([task])[0])
    except Exception as exc:  # noqa: BLE001 - embeddings must never break it
        logger.warning("embedding retrieval failed, BM25 only: %s", exc)
        return None
    norms = np.linalg.norm(matrix, axis=1) * np.linalg.norm(query)
    norms[norms == 0] = 1.0
    return np.asarray(matrix @ query / norms)


def retrieve(
    task: str,
    docs: Sequence[KitDocument],
    *,
    embedder: Any = None,
    cache_dir: Path | None = None,
    top_n: int = 25,
    rrf_k: int = RRF_K,
    min_cosine: float | None = None,
) -> list[Hit]:
    """
    Rank kits for *task* by fused BM25 and embedding ranks.

    A document enters the BM25 ranking only when it shares a keyword with
    the task; with an embedder every document is in the embedding ranking.
    Each kit appears once, with its best major.

    :param task: The task text.
    :param docs: The caller's documents (:func:`build_documents`).
    :param embedder: An embedder, or ``None`` for BM25 alone.
    :param cache_dir: The embeddings cache directory (needed with an
        embedder).
    :param top_n: Number of kits to return.
    :param rrf_k: The reciprocal rank fusion constant.
    :param min_cosine: With an embedder, drop kits whose cosine similarity
        to the task is below this (``None`` keeps all).
    :returns: Up to *top_n* hits, best first.
    """
    if not docs or not task.strip():
        return []
    query = tokenize([task])[0]
    bm25 = (
        np.asarray(_bm25_index(docs).get_scores(query))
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
        if cos is not None and min_cosine is not None and cos[i] < min_cosine:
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
    hits.sort(key=lambda h: (-h.score, h.doc.name, h.doc.version))
    seen: set[str] = set()
    best: list[Hit] = []
    for hit in hits:
        if hit.doc.name not in seen:
            seen.add(hit.doc.name)
            best.append(hit)
    return best[:top_n]


# --- optional LLM rerank -----------------------------------------------------

_RERANK_SYSTEM = (
    "You pick the instruction kits a coding agent should load for a task. "
    "You get the task and a numbered list of candidate kits (name: "
    "description). Respond with a single JSON object "
    '{"kits": [...]} listing the names of the kits that help with the task, '
    "most useful first. Use ONLY names from the list, leave out kits that do "
    "not fit, and return an empty list if none fits. Output JSON only."
)


def rerank(
    backend: Any, task: str, hits: Sequence[Hit], *, timeout: float
) -> list[Hit] | None:
    """
    Let an LLM reorder and filter the candidates.

    The model sees only the task and each candidate's name and description.
    Its answer is constrained to the candidate names: unknown names and
    repeats are dropped.

    :param backend: An :class:`app.llm.LLMBackend`.
    :param task: The task text.
    :param hits: The fused candidates.
    :param timeout: The LLM request timeout in seconds.
    :returns: The chosen hits in the model's order (possibly empty), or
        ``None`` on any failure (the caller keeps the fused order).
    """
    from app.llm import LLMError

    if not hits:
        return []
    listing = "\n".join(
        f"{i}. {h.doc.name}: {h.doc.summary}"
        for i, h in enumerate(hits, start=1)
    )
    user = f"Task:\n{task}\n\nCandidate kits:\n{listing}"
    try:
        data = backend.complete_json(
            system=_RERANK_SYSTEM, user=user, timeout=timeout
        )
    except LLMError as exc:
        logger.warning("LLM rerank failed, keeping fused order: %s", exc)
        return None
    names = data.get("kits") if isinstance(data, dict) else None
    if not isinstance(names, list):
        logger.warning("LLM rerank returned no kit list, keeping fused order")
        return None
    by_name = {h.doc.name: h for h in hits}
    chosen = [
        by_name[n] for n in dict.fromkeys(map(str, names)) if n in by_name
    ]
    if names and not chosen:
        logger.warning("LLM rerank named no candidate, keeping fused order")
        return None
    return chosen


# --- the resolve_kits selection ----------------------------------------------


def _candidate(hit: Hit, rank_reason: str | None) -> dict[str, Any]:
    reasons = []
    if hit.bm25_rank is not None:
        reasons.append(f"bm25:#{hit.bm25_rank}")
    if hit.dense_rank is not None:
        reasons.append(f"embedding:#{hit.dense_rank}")
    if rank_reason:
        reasons.append(rank_reason)
    return _entry(hit.doc, round(hit.score, 4), "medium", reasons)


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


def _rerank_outcome(hits: Sequence[Hit], reranked: list[Hit] | None) -> str:
    """Name what the rerank did: ``failed``, ``changed`` or ``unchanged``."""
    if reranked is None:
        return "failed"
    before = [h.doc.name for h in hits]
    after = [h.doc.name for h in reranked]
    return "unchanged" if before == after else "changed"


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


def select_hybrid(
    task: str,
    *,
    limit: int = 8,
    broaden: bool = False,
    subject: Any = CTX_SUBJECT,
    settings: Any = None,
    backend: Any = CONFIGURED,
) -> tuple[str, dict[str, Any]]:
    """
    Select kits for *task* by hybrid retrieval (and an optional rerank).

    ``always_select`` kits are appended after the *limit* cut.
    ``broadening_recommended`` is set when the ``selection_min_score`` floor
    left no kit: ``broaden`` lifts the floor.

    :param task: The task text.
    :param limit: Maximum number of retrieved kits.
    :param broaden: Ignore ``selection_min_score``.
    :param subject: As for :func:`build_documents`.
    :param settings: Application settings; ``None`` runs BM25 alone with the
        default candidate count.
    :param backend: The LLM backend for the rerank: the configured one by
        default, ``None`` for no rerank.
    :returns: ``(engine, selection)``; *engine* is ``hybrid`` or ``bm25``
        (no embedder), with ``+rerank`` when an LLM reordered the result.
        *selection* is ``{candidates, retrieved, rerank, confidence,
        coverage, broadening_recommended, warnings}``: each candidate
        ``{name, latest_version, score, confidence, reasons, summary}``
        (plus ``always_select`` and ``requires_tools`` when set); an
        appended ``always_select`` kit has the reasons
        ``[ALWAYS_SELECT_REASON]``; *retrieved* is the number of fused
        candidates before the rerank and the *limit* cut; *rerank* is
        ``None`` when no LLM ran, else ``{ms, outcome}`` with *outcome*
        ``changed``, ``unchanged`` or ``failed`` (the fused order was
        kept); *confidence* is ``medium`` when any kit was retrieved, else
        ``low``, and *coverage* ``1.0`` or ``0.0`` to match.
    """
    embedder, cache_dir, backend = _runtime(settings, backend)
    docs, warnings = build_documents(subject)
    min_cosine = (
        None if broaden else getattr(settings, "selection_min_score", None)
    )
    hits = retrieve(
        task,
        docs,
        embedder=embedder,
        cache_dir=cache_dir,
        top_n=max(limit, getattr(settings, "selection_candidates", 25)),
        min_cosine=min_cosine,
    )
    engine = ENGINE_HYBRID if embedder is not None else ENGINE_BM25
    retrieved = len(hits)
    rank_reason: dict[str, str] = {}
    rerank_info: dict[str, Any] | None = None
    if backend is not None and hits:
        timeout = getattr(settings, "llm_timeout_seconds", 8.0)
        started = time.perf_counter()
        reranked = rerank(backend, task, hits, timeout=timeout)
        rerank_info = {
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "outcome": _rerank_outcome(hits, reranked),
        }
        if reranked is not None:
            engine += RERANK_SUFFIX
            hits = reranked
            rank_reason = {
                h.doc.name: f"rerank:#{i}" for i, h in enumerate(hits, 1)
            }
    selected = [
        _candidate(h, rank_reason.get(h.doc.name))
        for h in hits[: max(1, min(limit, 30))]
    ]
    chosen = {c["name"] for c in selected}
    forced: dict[str, dict[str, Any]] = {}
    for doc in docs:
        if doc.always_select and doc.name not in chosen:
            forced.setdefault(
                doc.name, _entry(doc, 0.0, "low", [ALWAYS_SELECT_REASON])
            )
    return engine, {
        "candidates": selected + list(forced.values()),
        "retrieved": retrieved,
        "rerank": rerank_info,
        "confidence": "medium" if selected else "low",
        "coverage": 1.0 if selected else 0.0,
        "broadening_recommended": (
            not selected and embedder is not None and min_cosine is not None
        ),
        "warnings": warnings,
    }


__all__ = [
    "ALWAYS_SELECT_REASON",
    "ENGINE_BM25",
    "ENGINE_HYBRID",
    "RERANK_SUFFIX",
    "RETRIEVAL_ENGINES",
    "Hit",
    "KitDocument",
    "build_documents",
    "clear_caches",
    "document_text",
    "document_vectors",
    "rerank",
    "retrieve",
    "select_hybrid",
    "tokenize",
]
