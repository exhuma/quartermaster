"""
Cached search representations of texts: embeddings and BM25 indexes.

Kit retrieval (:mod:`app.retrieval`) and domain matching
(:mod:`app.domain_matching`) both match a free text against a small set of
described items. This module holds what they share: the BM25 tokenizer, a
BM25 index per set of texts, and the embedding of each text with the cosine
similarity of a query to a set of texts.

Embeddings are cached per text, keyed by the SHA-256 of the embedding model
id and the text: in memory, and on disk under ``<cache_dir>/documents/``
for public texts (private ones stay in memory only). Editing one text
re-embeds that text and nothing else. A BM25 index is rebuilt when the set
of text digests changes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

import bm25s
import numpy as np

logger = logging.getLogger(__name__)

_MEMO_MAX = 8192
# One index per distinct set of texts. Callers see different kits depending on
# their teams and private kits, so this is about how many such combinations are
# active at once, not about catalogs. An index of 300 documents of 120 words
# takes about a megabyte and is rebuilt in well under a tenth of a second.
_BM25_CACHE_MAX = 32


class EmbeddedText(Protocol):
    """A text to embed: its content and visibility."""

    @property
    def text(self) -> str:
        """The text."""
        ...

    @property
    def private(self) -> bool:
        """Whether the text is private (its embedding never goes to disk)."""
        ...


class IndexedText(EmbeddedText, Protocol):
    """A text of a BM25 index, which is found again by its digest."""

    @property
    def digest(self) -> str:
        """SHA-256 of :attr:`text`."""
        ...


def text_digest(text: str) -> str:
    """Return the SHA-256 hex digest of *text*."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- embeddings, cached per text ---------------------------------------------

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
    embedder: Any, docs: Sequence[EmbeddedText], cache_dir: Path
) -> list[list[float]]:
    """
    Return one embedding per text, encoding only uncached ones.

    :param embedder: An :class:`app.embeddings.Embedder`.
    :param docs: The texts.
    :param cache_dir: The embeddings cache directory; vectors of public
        texts are stored under ``documents/`` there.
    :returns: Vectors in input order.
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


def cosines(
    embedder: Any, text: str, docs: Sequence[EmbeddedText], cache_dir: Path
) -> np.ndarray:
    """
    Return the cosine similarity of *text* to each of *docs*.

    :param embedder: An :class:`app.embeddings.Embedder`.
    :param text: The query text (embedded uncached).
    :param docs: The texts to compare with (:func:`document_vectors`).
    :param cache_dir: As for :func:`document_vectors`.
    :returns: One similarity per text, in input order.
    :raises Exception: Whatever the embedder raises.
    """
    matrix = np.asarray(document_vectors(embedder, docs, cache_dir))
    query = np.asarray(embedder.encode([text])[0])
    norms = np.linalg.norm(matrix, axis=1) * np.linalg.norm(query)
    norms[norms == 0] = 1.0
    return np.asarray(matrix @ query / norms)


# --- BM25, rebuilt when the text set changes ---------------------------------

_bm25_cache: OrderedDict[tuple[str, ...], bm25s.BM25] = OrderedDict()
_bm25_lock = threading.Lock()


def tokenize(texts: list[str]) -> list[list[str]]:
    """Return the BM25 tokens of each text (lowercase, English stopwords
    removed)."""
    tokens = bm25s.tokenize(
        texts, stopwords="en", return_ids=False, show_progress=False
    )
    return [list(t) for t in tokens]  # type: ignore[union-attr]


def bm25_index(docs: Sequence[IndexedText]) -> bm25s.BM25:
    """
    Return the BM25 index of *docs*, built once per set of texts.

    :param docs: The texts, in the order their scores are wanted.
    :returns: The index; ``get_scores`` follows the order of *docs*.
    """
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


__all__ = [
    "EmbeddedText",
    "IndexedText",
    "bm25_index",
    "clear_caches",
    "cosines",
    "document_vectors",
    "text_digest",
    "tokenize",
]
