"""
What a ``resolve_kits`` result still needs from the user.

``resolve_kits`` can ask the user directly (MCP elicitation) only when the
call is interactive and the client has a back-channel for it. Every response
also states what is still open as data, so an agent with no human present can
act on it or route it to whoever can answer:

- ``needs_clarification``: the task was empty or matched too weakly, with a
  suggested question for the user. The same question texts drive the
  elicitation prompts, so both paths ask the same thing.
- ``pending_decisions``: kits whose ``version_advisory`` asks for a decision
  (built by :mod:`app.resolver` next to the advisories themselves).
"""

from typing import Any

from app.retrieval import RETRIEVAL_ENGINES

TRAIT_CATEGORIES = ("languages", "frameworks", "capabilities", "contexts")

EMPTY_TASK_QUESTION = (
    "What do you want to build or change? Describe the task in a sentence or "
    "two so I can recommend the right instruction kits (mention the language, "
    "framework, or capability if you know them)."
)
LOW_CONFIDENCE_QUESTION = (
    "I couldn't confidently match kits to that request. Which language, "
    "framework, or capability does it involve? Add any detail that would "
    "narrow it down."
)


def _uninferred_categories(result: dict[str, Any]) -> list[str]:
    """
    Return the trait categories for which *result* inferred nothing.

    :param result: A resolve result carrying ``inferred_traits``.
    :returns: Category names in canonical order.
    """
    traits = result.get("inferred_traits") or {}
    return [key for key in TRAIT_CATEGORIES if not traits.get(key)]


def is_low_confidence(result: dict[str, Any]) -> bool:
    """
    Return whether a resolve result is too weak to act on without asking.

    Low confidence means either nothing was inferred at all, or the scorer
    recommended broadening *and* rated the selection ``"low"`` (the selector
    reports confidence as ``"high"``/``"medium"``/``"low"``). Under hybrid
    selection (no traits), it means retrieval found no kit.

    :param result: A resolve result.
    :returns: ``True`` when the user should be asked for more detail.
    """
    if result.get("engine") in RETRIEVAL_ENGINES:
        # Hybrid selection infers no traits: only an empty retrieval is weak.
        return result.get("confidence") == "low"
    if len(_uninferred_categories(result)) == len(TRAIT_CATEGORIES):
        return True
    return bool(result.get("broadening_recommended")) and (
        result.get("confidence") == "low"
    )


def needs_clarification(
    result: dict[str, Any], *, task_given: bool
) -> dict[str, Any] | None:
    """
    Describe the clarification a resolve result still needs, if any.

    :param result: The final resolve result (after any elicitation round).
    :param task_given: Whether the call ended up with a non-empty task.
    :returns: ``None`` when nothing is pending, else ``{reason, question,
        missing}``: *reason* is ``"empty_task"`` or ``"low_confidence"``,
        *question* a suggested question for the user, and *missing* the trait
        categories for which nothing was inferred.
    """
    if not task_given:
        reason, question = "empty_task", EMPTY_TASK_QUESTION
    elif is_low_confidence(result):
        reason, question = "low_confidence", LOW_CONFIDENCE_QUESTION
    else:
        return None
    return {
        "reason": reason,
        "question": question,
        "missing": _uninferred_categories(result),
    }
