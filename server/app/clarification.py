"""
What a ``resolve_kits`` result still needs from the user.

``resolve_kits`` can ask the user directly (MCP elicitation) only when the
call is interactive and the client has a back-channel for it. Every response
also states what is still open as data (``needs_clarification``), so an agent
with no human present can act on it or route it to whoever can answer: the
task was empty or matched no kit, with a suggested question for the user. The
same question texts drive the elicitation prompts, so both paths ask the same
thing.
"""

from typing import Any

#: The ``needs_clarification`` reason that asks the agent to pass a context.
NO_CONTEXT = "no_context"

EMPTY_TASK_QUESTION = (
    "What do you want to build or change? Describe the task in a sentence or "
    "two so I can recommend the right instruction kits (mention the language, "
    "framework, or capability if you know them)."
)
NO_MATCH_QUESTION = (
    "I couldn't confidently match kits to that request. Which language, "
    "framework, or capability does it involve? Add any detail that would "
    "narrow it down."
)
NO_CONTEXT_QUESTION = (
    "Pass `context` with every resolve_kits call: one to three sentences on "
    "what this project or team does, its domain, who uses it and its main "
    "stack. Take it from the `Context:` line in the Quartermaster section of "
    "AGENTS.md (or of your system prompt). If there is no such line, infer "
    "the context from the repository and your instructions and pass it from "
    "now on. If a person can answer, offer to record it: show them the "
    "Quartermaster section from the `integrate_project` prompt with your "
    "Context line, as a replacement for any older Quartermaster paragraph "
    "(keep the lines that are specific to this project), and write it only "
    "after they agree. If no person can answer, pass the inferred context "
    "and change no files. Without a repository, ask the person to add the "
    "context to your system or project instructions."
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
    result: dict[str, Any], *, task_given: bool, context_due: bool = False
) -> dict[str, Any] | None:
    """
    Describe the clarification a resolve result still needs, if any.

    :param result: The final resolve result (after any elicitation round).
    :param task_given: Whether the call ended up with a non-empty task.
    :param context_due: Whether the agent should be told to pass a
        ``context`` now: it passed none and was not told yet this session.
    :returns: ``None`` when nothing is pending, else ``{reason, question}``:
        *reason* is ``"empty_task"``, ``"no_match"`` or ``"no_context"``
        (in that order of precedence), *question* a suggested question for
        the user, or for ``no_context`` an instruction for the agent.
    """
    if not task_given:
        reason, question = "empty_task", EMPTY_TASK_QUESTION
    elif no_kit_matched(result):
        reason, question = "no_match", NO_MATCH_QUESTION
    elif context_due:
        reason, question = NO_CONTEXT, NO_CONTEXT_QUESTION
    else:
        return None
    return {"reason": reason, "question": question}
