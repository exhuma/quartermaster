"""
The conversation an agent's calls belong to, and what it should load next.

No protocol tells the server which conversation a call comes from: a request on
the sessionless MCP protocol names none, and on a session-based connection
subagents share the session of the agent that started them although each has a
context window of its own. So the server hands out an id instead.
``resolve_kits`` returns a ``session_id``; the agent passes it to its later
``resolve_kits`` and ``get_kit`` calls. An id is continued only when this
process gave it to the same caller. Any other one, also one from before a
restart, starts a new conversation, which at worst sends a section twice.

What a conversation was sent is kept in :mod:`app.session_ledger`. Skill files
are read without an id, so a kit opened that way stays listed as not loaded:
``next_step`` therefore says to skip a kit whose text the agent already has.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app import session_ledger
from app.config import get_settings


def _ledger() -> session_ledger.SessionDeliveryLedger | None:
    try:
        return session_ledger.get_ledger(get_settings())
    except ValidationError:
        return None


def continue_or_start(session_id: str | None) -> str | None:
    """
    Return the id of the conversation a ``resolve_kits`` call belongs to.

    :param session_id: The id the agent passed, if any.
    :returns: *session_id* when it is known for this caller, else a new id.
        ``None`` when the deployment keeps no record of conversations.
    """
    ledger = _ledger()
    if ledger is None:
        return None
    return known(session_id) or ledger.start()


def known(session_id: str | None) -> str | None:
    """Return *session_id* if this caller was given it, else ``None``."""
    ledger = _ledger()
    if ledger is None or not ledger.knows(session_id):
        return None
    return session_id


def record_opened(
    session_id: str | None, kit: str, version: str, section_ids: list[str]
) -> None:
    """
    Record that the agent fetched sections of a kit in a conversation.

    :param session_id: A known conversation, or ``None`` to record nothing.
    :param kit: The kit's :attr:`app.visibility.VisibleKit.key`.
    :param version: The major served.
    :param section_ids: The sections it got.
    """
    ledger = _ledger()
    if ledger is not None:
        ledger.record_delivered(session_id, kit, version, section_ids)


def next_step(kits: list[dict[str, Any]], session_id: str | None) -> str | None:
    """
    Say which of the offered kits the agent has not loaded, and how to.

    :param kits: The kits of a full resolve result (with ``key``).
    :param session_id: The conversation, or ``None`` when there is none.
    :returns: The instruction for the agent, or ``None`` when there is
        nothing to say.
    """
    ledger = _ledger()
    loaded = ledger.loaded(session_id) if ledger is not None else set()
    waiting = [
        kit
        for kit in kits
        if not kit.get("always_load_markdown")
        and (kit.get("key"), kit.get("version")) not in loaded
    ]
    parts = []
    if waiting:
        parts += [
            "Not loaded yet:",
            *_by_reason(waiting),
            f"Load a kit with {_get_kit_call(session_id)} or by reading its"
            " skill, unless its text is already in your context.",
        ]
    if session_id is not None:
        parts.append(
            f'Pass session_id="{session_id}" to every later resolve_kits and'
            " get_kit call of this conversation."
        )
    return " ".join(parts) or None


def _by_reason(kits: list[dict[str, Any]]) -> list[str]:
    """Name *kits*, grouped by when the agent should load them."""
    unsure = [k["name"] for k in kits if k.get("only_for")]
    needed = [
        k["name"] for k in kits if k.get("mandatory") and not k.get("only_for")
    ]
    optional = [
        k["name"]
        for k in kits
        if not k.get("mandatory") and not k.get("only_for")
    ]
    groups = (
        (needed, "mandatory, load now"),
        (optional, "load if the description fits your work"),
        (unsure, "load if your work is in the fields of only_for"),
    )
    return [f"{', '.join(names)} ({when})." for names, when in groups if names]


def _get_kit_call(session_id: str | None) -> str:
    if session_id is None:
        return "get_kit(name)"
    return f'get_kit(name, session_id="{session_id}")'
