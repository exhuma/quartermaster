"""
Whether agents open the kits they are offered, and what their contexts do.

``resolve_kits`` sends the text of one kit and points at the others. This
module follows each kit of a conversation (:mod:`app.conversation`) from its
first offer on. It counts a kit once per conversation, however many calls
offer it, because an agent that has read a kit is right not to read it again:

- ``sent``: a response carried the kit's text;
- ``listed``: responses only pointed at it, and it was not opened so far;
- ``opened``: the agent fetched it after that.

Not opened does not mean missed. A matching kit is a suggestion the agent may
turn down, and it may know a kit from elsewhere, such as a skill file on its
disk. Kits of a response with low confidence are not followed at all unless
they are mandatory: the agent is told that they probably do not apply.

Some fetches name no conversation: skill files are read without one, and an
agent may leave it out. If such a caller was lately offered the kit, its newest
offer is marked as *maybe* opened. So the figures are a range, not a guess.

What is remembered lives in memory, bounded, and is lost on restart. The rows
of :mod:`app.observability.followup_tables` and the exported counters carry no
conversation, caller, task or context.
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from app import domains as domains_mod
from app import telemetry
from app.identity import current_sub
from app.observability import local_store

#: Most conversations followed at once (least recently used dropped).
MAX_CONVERSATIONS = 2048

#: Exported label of every domain that is not company-wide.
OTHER_DOMAIN = "(other)"

# Who asked, when a call names no conversation (app.selection_metrics).
Who = tuple[str, ...]


@dataclass
class _Followed:
    """A kit a conversation was offered, or fetched before any offer."""

    kind: str
    state: str
    row: int | None = None
    maybe_opened: bool = False


@dataclass
class _Conversation:
    who: Who | None
    last_offer: float = 0.0
    kits: dict[str, _Followed] = field(default_factory=dict)
    # The last context, hashed, if it left kits out.
    left_out_by: str | None = None


_conversations: OrderedDict[tuple[str, str | None], _Conversation] = (
    OrderedDict()
)
_lock = threading.Lock()


def _conversation(session_id: str, who: Who | None) -> _Conversation:
    """Return what is known of a conversation, as the newest. Lock held."""
    key = (session_id, current_sub())
    found = _conversations.pop(key, None) or _Conversation(who)
    found.who = who or found.who
    _conversations[key] = found
    while len(_conversations) > MAX_CONVERSATIONS:
        _conversations.popitem(last=False)
    return found


def record_offers(
    result: dict[str, Any], session_id: str | None, who: Who | None
) -> None:
    """
    Record the kits of a response that this conversation gets for the first
    time, and those whose text it gets now.

    :param result: The full resolve result.
    :param session_id: The conversation; ``None`` records nothing.
    :param who: Who asked, to find the offer from a fetch that names no
        conversation.
    """
    if session_id is None:
        return
    with _lock:
        conversation = _conversation(session_id, who)
        conversation.last_offer = time.monotonic()
        for kit in result["kits"]:
            kind = _kind(kit, result.get("confidence"))
            if kind is not None:
                _offer(conversation, kit, kind)


def _kind(kit: dict[str, Any], confidence: str | None) -> str | None:
    """Return why *kit* was offered, ``None`` if it is not followed."""
    if kit.get("only_for"):
        return "unsure"
    if kit.get("mandatory"):
        return "mandatory"
    return "matching" if confidence != "low" else None


def _offer(conversation: _Conversation, kit: dict[str, Any], kind: str) -> None:
    key = kit.get("key", kit["name"])
    with_text = kit.get("always_load_markdown") or kit.get("already_delivered")
    state = "sent" if with_text else "listed"
    known = conversation.kits.get(key)
    if known is None:
        row = local_store.write(
            "INSERT INTO kit_followups (ts, kit, kind, state) "
            "VALUES (?, ?, ?, ?)",
            (time.time(), key, kind, state),
        )
        conversation.kits[key] = _Followed(kind, state, row)
        telemetry.record_followup(kind, state)
    elif known.state == "listed" and state == "sent":
        _update(known, "sent")
        telemetry.record_followup(known.kind, "sent_later")


def _update(kit: _Followed, state: str) -> None:
    kit.state = state
    local_store.write(
        "UPDATE kit_followups SET state = ? WHERE id = ?", (state, kit.row)
    )


def record_opened(
    kit: str, session_id: str | None, who: Who | None, window: float
) -> None:
    """
    Record that an agent fetched text of a kit.

    :param kit: The kit's :attr:`app.visibility.VisibleKit.key`.
    :param session_id: The conversation the call named, if it is known.
    :param who: Who asked, for a call that named none.
    :param window: How many seconds back an offer to *who* counts.
    """
    with _lock:
        if session_id is None:
            _maybe_opened(kit, who, time.monotonic() - window)
            return
        conversation = _conversation(session_id, who)
        known = conversation.kits.get(kit)
        if known is None:
            # Found by a search: a later offer has nothing left to open.
            conversation.kits[kit] = _Followed("", "opened")
        elif known.state == "listed":
            _update(known, "opened")
            telemetry.record_followup(known.kind, "opened")


def _maybe_opened(kit: str, who: Who | None, horizon: float) -> None:
    """Mark the newest offer of *kit* to *who* since *horizon*. Lock held."""
    if who is None:
        return
    for conversation in reversed(_conversations.values()):
        offered = conversation.kits.get(kit)
        if (
            conversation.who != who
            or conversation.last_offer < horizon
            or offered is None
        ):
            continue
        if offered.state == "listed" and not offered.maybe_opened:
            offered.maybe_opened = True
            local_store.write(
                "UPDATE kit_followups SET maybe_opened = 1 WHERE id = ?",
                (offered.row,),
            )
            telemetry.record_followup(offered.kind, "maybe_opened")
        return


def record_context(
    result: dict[str, Any], context: str | None, session_id: str | None
) -> bool:
    """
    Record what the context of a call did.

    :param result: The full resolve result.
    :param context: The context's text. Only its hash is kept, in memory, to
        notice that the next one differs.
    :param session_id: The conversation, if there is one.
    :returns: Whether the agent asked again with another context after one that
        left kits out.
    """
    left_out = result.get("left_out_by_context", {}).get("domains", {})
    asked_again = _asked_again(context, bool(left_out), session_id)
    now = time.time()
    local_store.write(
        "INSERT INTO context_uses (ts, given, filter, left_out, asked_again) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            now,
            context is not None,
            result.get("context_filter", "none"),
            bool(left_out),
            asked_again,
        ),
    )
    unclear = result.get("unsure_by_context", {}).get("domains", [])
    outcomes = {d["id"]: "fits" for d in result.get("domains", [])}
    outcomes |= dict.fromkeys(unclear, "unclear")
    outcomes |= dict.fromkeys(left_out, "left_out")
    for domain, outcome in outcomes.items():
        local_store.write(
            "INSERT INTO context_domains (ts, domain, outcome) "
            "VALUES (?, ?, ?)",
            (now, domain, outcome),
        )
    if outcomes and telemetry.is_enabled():
        # Those who read the exported metrics are no callers of ours: they
        # learn the names of company-wide domains only.
        public, _problems = domains_mod.load_registry(None)
        for domain, outcome in outcomes.items():
            label = domain if domain in public else OTHER_DOMAIN
            telemetry.record_context_domain(label, outcome)
    return asked_again


def _asked_again(
    context: str | None, left_out: bool, session_id: str | None
) -> bool:
    if session_id is None or context is None:
        return False
    digest = hashlib.sha256(context.encode()).hexdigest()
    with _lock:
        conversation = _conversation(session_id, None)
        before = conversation.left_out_by
        conversation.left_out_by = digest if left_out else None
    return before not in (None, digest)


def reset_for_tests() -> None:
    """Forget every conversation (test hook only)."""
    with _lock:
        _conversations.clear()
