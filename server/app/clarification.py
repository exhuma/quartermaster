"""
What a ``resolve_kits`` result still needs from the user.

``resolve_kits`` can ask the user directly (MCP elicitation) only when the
call is interactive and the client has a back-channel for it. Every response
also states what is still open as data, so an agent with no human present can
act on it or route it to whoever can answer:

- ``needs_clarification``: the task was empty or matched no kit, with a
  suggested question for the user. The same question texts drive the
  elicitation prompts, so both paths ask the same thing.
- ``pending_decisions``: kits whose ``version_advisory`` asks for a decision
  (built by :mod:`app.resolver` next to the advisories themselves).
"""

from typing import Any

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


def no_kit_matched(result: dict[str, Any]) -> bool:
    """
    Return whether selection found no kit, so the user should be asked.

    A weak match (``confidence`` ``low`` with kits listed) does not count:
    the agent judges those kits itself.

    :param result: A resolve result.
    :returns: ``True`` when the result reports a gap.
    """
    return result.get("gap") is not None


def needs_clarification(
    result: dict[str, Any], *, task_given: bool
) -> dict[str, Any] | None:
    """
    Describe the clarification a resolve result still needs, if any.

    :param result: The final resolve result (after any elicitation round).
    :param task_given: Whether the call ended up with a non-empty task.
    :returns: ``None`` when nothing is pending, else ``{reason, question}``:
        *reason* is ``"empty_task"`` or ``"low_confidence"``, *question* a
        suggested question for the user.
    """
    if not task_given:
        reason, question = "empty_task", EMPTY_TASK_QUESTION
    elif no_kit_matched(result):
        reason, question = "low_confidence", LOW_CONFIDENCE_QUESTION
    else:
        return None
    return {"reason": reason, "question": question}
