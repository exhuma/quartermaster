"""
The optional LLM rerank of the kits :mod:`app.retrieval` fused.

When an LLM backend is configured (:mod:`app.llm`), it gets the task and the
fused candidates (name and description) and answers with the names of the
ones that fit, best first. With a caller context, it also gets the context
and each candidate's domain tags (:mod:`app.domains`). Its answer is
constrained to the candidate names; any failure keeps the fused order.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.retrieval import Hit

logger = logging.getLogger(__name__)

_RERANK_SYSTEM = (
    "You pick the instruction kits a coding agent should load for a task. "
    "You get the task and a numbered list of candidate kits (name: "
    "description). Respond with a single JSON object "
    '{"kits": [...]} listing the names of the kits that help with the task, '
    "most useful first. Use ONLY names from the list, leave out kits that do "
    "not fit, and return an empty list if none fits. Output JSON only."
)
# Appended to the system prompt when the caller described its context, so a
# rerank without context sees exactly the prompt above.
_RERANK_CONTEXT = (
    " You also get the context: what the project or team the task is for "
    "does. A kit may name the domains it is made for in brackets after its "
    "name. Prefer kits made for that context; a kit without domains fits "
    "any context."
)


def rerank(
    backend: Any,
    task: str,
    hits: Sequence[Hit],
    *,
    timeout: float,
    context: str | None = None,
) -> list[Hit] | None:
    """
    Let an LLM reorder and filter the candidates.

    The model sees only the task and each candidate's name and description;
    with a context, also the context and each candidate's domain tags
    (``name [a, b]: description``). Its answer is constrained to the
    candidate names: unknown names and repeats are dropped.

    :param backend: An :class:`app.llm.LLMBackend`.
    :param task: The task text.
    :param hits: The fused candidates.
    :param timeout: The LLM request timeout in seconds.
    :param context: What the project or team does, or ``None``.
    :returns: The chosen hits in the model's order (possibly empty), or
        ``None`` on any failure (the caller keeps the fused order).
    """
    from app.llm import LLMError

    if not hits:
        return []
    listing = "\n".join(
        f"{i}. {_label(h, tagged=bool(context))}: {h.doc.summary}"
        for i, h in enumerate(hits, start=1)
    )
    system, user = _RERANK_SYSTEM, f"Task:\n{task}\n\n"
    if context:
        system += _RERANK_CONTEXT
        user += f"Context:\n{context}\n\n"
    user += f"Candidate kits:\n{listing}"
    try:
        data = backend.complete_json(system=system, user=user, timeout=timeout)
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


def _label(hit: Hit, *, tagged: bool) -> str:
    """Return the kit name, with its domain tags in brackets if *tagged*."""
    if tagged and hit.doc.domains:
        return f"{hit.doc.name} [{', '.join(hit.doc.domains)}]"
    return hit.doc.name


def rerank_outcome(hits: Sequence[Hit], reranked: list[Hit] | None) -> str:
    """Name what the rerank did: ``failed``, ``changed`` or ``unchanged``."""
    if reranked is None:
        return "failed"
    before = [h.doc.name for h in hits]
    after = [h.doc.name for h in reranked]
    return "unchanged" if before == after else "changed"


__all__ = ["rerank", "rerank_outcome"]
