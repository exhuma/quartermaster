"""
Local text embeddings for kit selection and section ranking.

The embedder is deterministic: given a fixed model, the same text always
gives the same vector, and it needs no network. :mod:`app.retrieval` embeds
one document per kit major to select kits for a task, and
:mod:`app.sections` embeds section titles and glosses to rank the sections
offered on demand. The real model is loaded lazily via ``fastembed`` (ONNX,
no torch); when the dependency or model is unavailable :func:`get_embedder`
returns ``None`` and both degrade to keyword matching.

:func:`warm_up` runs from a dedicated background thread
(:mod:`app.spaces.upkeep`), not on the request path: it caps onnxruntime's
thread count (``embeddings_threads``) so a single embed burst can't claim
every core on the host, lowers that thread's OS scheduling priority
(``embeddings_warmup_niceness``), embeds the kit documents, and only
flips :func:`is_ready` once warmed — until then, callers run without
embeddings rather than race the background thread into a second, concurrent
model load.

:func:`warmup_progress` and :func:`warmup_thread_niceness` expose the
in-flight state (documents embedded so far, and the warmup thread's actual OS
niceness read back live) so operators can watch warmup progress and verify
the niceness setting took effect — see ``app.telemetry``'s ``qm.embeddings.*``
gauges, served over ``/metrics`` when Prometheus is enabled.
"""

from __future__ import annotations

import logging
import math
import os
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from app.visibility import VisibleCatalog

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    """A text-embedding backend."""

    model_id: str

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Return one embedding vector per input text."""
        ...


class FastEmbedEmbedder:
    """
    Real embedder backed by ``fastembed`` (ONNX CPU, no torch).

    The model is loaded lazily on first ``encode`` so import stays cheap and
    a missing dependency surfaces only when embeddings are actually used.
    """

    def __init__(
        self,
        model_id: str,
        *,
        cache_dir: str | None = None,
        threads: int | None = None,
    ) -> None:
        self.model_id = model_id
        self._cache_dir = cache_dir
        self._threads = threads
        self._model: Any | None = None

    def _ensure_model(self) -> Any:
        if self._model is None:
            from fastembed import TextEmbedding  # lazy, optional dependency

            kwargs: dict[str, Any] = {"model_name": self.model_id}
            if self._cache_dir:
                # Persist model files alongside our caches (e.g. on the data
                # volume) so they survive restarts and need no re-download.
                kwargs["cache_dir"] = self._cache_dir
            if self._threads is not None:
                # Caps onnxruntime's intra/inter-op thread pools so a
                # single encode burst can't claim every core on the host.
                kwargs["threads"] = self._threads
            self._model = TextEmbedding(**kwargs)
        return self._model

    def encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._ensure_model()
        return [list(map(float, vector)) for vector in model.embed(texts)]


@lru_cache(maxsize=8)
def _cached_embedder(
    model_id: str, model_cache: str | None, threads: int | None
) -> Embedder | None:
    try:
        return FastEmbedEmbedder(
            model_id, cache_dir=model_cache, threads=threads
        )
    except Exception as exc:  # pragma: no cover - depends on environment
        logger.warning("embeddings unavailable, degrading: %s", exc)
        return None


@lru_cache(maxsize=1)
def _fastembed_available() -> bool:
    """
    Return whether ``fastembed`` can be imported, warning once if not.

    Memoized, so a deployment without the ``embeddings`` extra logs a single
    warning instead of one per request.
    """
    try:
        import fastembed  # noqa: F401  # lazy, optional dependency
    except ImportError as exc:
        logger.warning(
            "embeddings unavailable (install the 'embeddings' extra), "
            "degrading: %s",
            exc,
        )
        return False
    return True


def _reset_embedder_cache_for_tests() -> None:
    """Clear the memoized embedder builder. Test-only."""
    _cached_embedder.cache_clear()
    _fastembed_available.cache_clear()


def get_embedder(settings: Any) -> Embedder | None:
    """
    Return a configured embedder, or ``None`` to run without one.

    Returns ``None`` when embeddings are disabled or the dependency/model
    cannot be loaded, so the resolver never fails because of embeddings.

    The underlying :class:`FastEmbedEmbedder` is memoized (by model id,
    cache dir, and thread count), so the model instance the startup warmup
    loads is the same one real requests reuse afterward — a fresh call
    never re-pays the ONNX session construction cost.
    """
    if not getattr(settings, "embeddings_enabled", False):
        return None
    if not _fastembed_available():
        return None
    cache_dir = getattr(settings, "embeddings_cache_dir", None)
    model_cache = str(Path(cache_dir) / "models") if cache_dir else None
    threads = getattr(settings, "embeddings_threads", None)
    return _cached_embedder(settings.embeddings_model, model_cache, threads)


def cosine(a: list[float], b: list[float]) -> float:
    """Return cosine similarity, or 0.0 if either vector is zero-length."""
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


@dataclass
class _WarmupProgress:
    """Documents embedded so far / total for the current or last warmup."""

    done: int = 0
    total: int = 0


_warmup_progress = _WarmupProgress()


def warmup_progress() -> tuple[int, int]:
    """Return ``(docs_done, docs_total)`` for the current/last warmup pass."""
    return (_warmup_progress.done, _warmup_progress.total)


_ready_event = threading.Event()
_warmup_thread_native_id: int | None = None


def is_ready() -> bool:
    """Return whether the background warmup has completed successfully."""
    return _ready_event.is_set()


def warmup_thread_niceness() -> int | None:
    """
    Return the warmup thread's current OS niceness, read back live.

    ``None`` before the warmup thread has started, or when the platform (or
    a sandboxed/seccomp'd container runtime) does not support querying it —
    distinct from a niceness of ``0``, which means the query succeeded and
    the thread is running at normal priority. Lets an operator verify
    ``embeddings_warmup_niceness`` actually took effect independent of
    whether their process viewer (e.g. ``htop``) is configured to show
    individual OS threads rather than just the main process row.
    """
    if _warmup_thread_native_id is None:
        return None
    try:
        return os.getpriority(os.PRIO_PROCESS, _warmup_thread_native_id)
    except AttributeError, OSError:
        return None


def _reset_readiness_for_tests() -> None:
    """Clear readiness, progress, and warmup-thread state. Test-only."""
    global _warmup_thread_native_id
    _ready_event.clear()
    _warmup_progress.done = 0
    _warmup_progress.total = 0
    _warmup_thread_native_id = None


def _apply_warmup_niceness(settings: Any) -> None:
    """
    Best-effort, Linux-only: lower the calling thread's scheduling priority.

    Must only be called from a dedicated, throwaway thread (never a
    pooled/reused one) since ``os.nice`` is per-OS-thread on Linux and
    cumulative — calling it more than once on the same thread would keep
    lowering its priority. Records the thread's native id regardless of
    outcome so :func:`warmup_thread_niceness` can read the applied value
    back live, and logs at WARNING (not DEBUG) on failure so a blocked
    syscall — e.g. under a restrictive container seccomp profile — is
    visible in default-level container logs rather than silently swallowed.
    """
    global _warmup_thread_native_id
    _warmup_thread_native_id = threading.get_native_id()
    niceness = getattr(settings, "embeddings_warmup_niceness", 0)
    if not niceness:
        return
    try:
        applied = os.nice(niceness)
    except (AttributeError, OSError) as exc:
        logger.warning("could not set warmup thread niceness: %s", exc)
        return
    logger.info("embedding warmup thread niceness set to %s", applied)


def _warm_documents(
    embedder: Embedder, cache_dir: Path, catalog: VisibleCatalog
) -> None:
    """Embed the kit documents of *catalog*; best-effort.

    Updates :func:`warmup_progress`: ``(0, n)`` before, ``(n, n)`` after.
    """
    from app.retrieval_documents import build_documents
    from app.retrieval_index import document_vectors

    try:
        docs, _warnings = build_documents(catalog)
        _warmup_progress.total = len(docs)
        _warmup_progress.done = 0
        document_vectors(embedder, [doc.text for doc in docs], cache_dir)
        _warmup_progress.done = len(docs)
    except Exception as exc:  # noqa: BLE001 - warmup must not fail on it
        logger.warning("could not warm kit document embeddings: %s", exc)


def warm_up(settings: Any, catalog: VisibleCatalog) -> bool:
    """
    Eagerly load the embedding model and embed kit documents.

    Called from a dedicated background thread at startup, and again when a
    source brought new files, so that no ``resolve_kits`` request pays the
    lazy model load and the embedding of a whole catalog (the cold start that,
    unmitigated, times out the first request). It then forces one encode so
    the in-memory ONNX session is live even when every document vector came
    from the disk cache. On success, flips the readiness flag :func:`is_ready`
    reports, so the resolver only starts using embeddings once this returns.

    :param settings: Application settings (reads ``embeddings_cache_dir``).
    :param catalog: The kits, e.g. those of all spaces.
    :returns: ``True`` if the embedder was warmed, ``False`` when embeddings
        are disabled or the dependency/model is unavailable.
    """
    _apply_warmup_niceness(settings)
    embedder = get_embedder(settings)
    if embedder is None:
        return False
    cache_dir = Path(getattr(settings, "embeddings_cache_dir", "."))
    _warm_documents(embedder, cache_dir, catalog)
    embedder.encode(["warmup"])
    _ready_event.set()
    return True


__all__ = [
    "Embedder",
    "FastEmbedEmbedder",
    "cosine",
    "get_embedder",
    "is_ready",
    "warm_up",
    "warmup_progress",
    "warmup_thread_niceness",
]
