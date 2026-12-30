"""
Cached search representations of texts: embeddings and BM25 indexes.

Kit retrieval (:mod:`app.retrieval`) and domain matching
(:mod:`app.domain_matching`) both match a free text against a small set of
described items. This module holds what they share: the BM25 tokenizer, a
BM25 index per set of texts, and the embedding of each text with the cosine
similarity of a query to a set of texts.

Embeddings are cached per text, keyed by the SHA-256 of the embedding model
id and the text: in memory, and on disk under
``<cache_dir>/documents/``. Editing one text re-embeds that text and nothing
else. A BM25 index is rebuilt when the set of texts changes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

import bm25s
import numpy as np

logger = logging.getLogger(__name__)

_MEMO_MAX = 8192


# --- embeddings, cached per text ---------------------------------------------

_memo: dict[str, list[float]] = {}
_memo_lock = threading.Lock()


def _vector_key(model_id: str, text: str) -> str:
    payload = f"{model_id}\0{text}".encode()
    return hashlib.sha256(payload).hexdigest()


def _read_vector(path: Path) -> list[float] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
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
    embedder: Any, docs: Sequence[str], cache_dir: Path
) -> list[list[float]]:
    """
    Return one embedding per text, encoding only uncached ones.

    :param embedder: An :class:`app.embeddings.Embedder`.
    :param docs: The texts.
    :param cache_dir: The embeddings cache directory; the vectors are
        stored under ``documents/`` there.
    :returns: Vectors in input order.
    """
    keys = [_vector_key(embedder.model_id, d) for d in docs]
    vectors: dict[str, list[float]] = {}
    missing: list[int] = []
    store = cache_dir / "documents"
    for i, key in enumerate(keys):
        cached = _memo.get(key)
        if cached is None:
            cached = _read_vector(store / f"{key}.json")
        if cached is None:
            missing.append(i)
        else:
            vectors[key] = cached
    if missing:
        encoded = embedder.encode([docs[i] for i in missing])
        for i, vector in zip(missing, encoded, strict=True):
            vectors[keys[i]] = vector
            _write_vector(store / f"{keys[i]}.json", vector)
    with _memo_lock:
        if len(_memo) + len(vectors) > _MEMO_MAX:
            _memo.clear()
        _memo.update(vectors)
    return [vectors[k] for k in keys]


def cosines(
    embedder: Any, text: str, docs: Sequence[str], cache_dir: Path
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


def tokenize(texts: list[str]) -> list[list[str]]:
    """Return the BM25 tokens of each text (lowercase, English stopwords
    removed)."""
    tokens = bm25s.tokenize(
        texts, stopwords="en", return_ids=False, show_progress=False
    )
    return [list(t) for t in tokens]  # type: ignore[union-attr]


# One index per distinct set of texts. Callers see different kits depending on
# their spaces, so this is about how many such combinations are active at once.
# An index of 300 documents of 120 words takes about a megabyte and is rebuilt
# in well under a tenth of a second.
@lru_cache(maxsize=32)
def bm25_index(docs: tuple[str, ...]) -> bm25s.BM25:
    """
    Return the BM25 index of *docs*, built once per set of texts.

    :param docs: The texts, in the order their scores are wanted.
    :returns: The index; ``get_scores`` follows the order of *docs*.
    """
    tokens = tokenize(list(docs))
    if not any(tokens):
        # A word that no task has: an index without words is an error.
        tokens = [[""]] * len(docs)
    index = bm25s.BM25()
    index.index(tokens, show_progress=False)
    return index


def clear_caches() -> None:
    """Drop the in-memory vector memo and BM25 indexes (test hook)."""
    with _memo_lock:
        _memo.clear()
    bm25_index.cache_clear()


__all__ = [
    "bm25_index",
    "clear_caches",
    "cosines",
    "document_vectors",
    "tokenize",
]
