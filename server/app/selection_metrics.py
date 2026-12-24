"""
Selection-quality telemetry: what ``resolve_kits`` offered, what was fetched.

A ``resolve_kits`` response *offers* kits at ranks; an agent then *fetches*
some of them (``get_kit``, ``resources/read`` of a skill file,
``skills/get``). Linking each fetch to the offer that preceded it gives a
production proxy for selection recall without ever looking at the task:

- a fetch of a kit the caller was recently offered counts as a hit at the
  rank it was offered at;
- a fetch of a kit no recent resolve offered is a selection miss (the agent
  had to find the kit some other way);
- a fetch that cannot be attributed to anyone says nothing and is
  ``unlinked``.

**Linking.** Each response is remembered in memory under its conversation
(:mod:`app.conversation`), and under who asked: the MCP session id on a
handshake-era connection, else the caller's authenticated subject. A fetch that
names a conversation links to that one's newest response that offered the kit.
Skill files are read without a conversation, and an agent may leave it out:
such a fetch looks under who asked instead, within
:data:`SESSION_WINDOW_SECONDS` for a session or conversation (their ids are
long-lived and unambiguous) or :data:`CALLER_WINDOW_SECONDS` for a caller (a
sessionless caller may run several agents at once, so only a short window is
meaningful). With none of the three the fetch is unlinked. The memory holds at
most :data:`MAX_KEYS` keys and is lost on restart; keys are never persisted,
exported or used as metric labels.

Kits are recorded under their caller-independent key
(:attr:`app.visibility.VisibleKit.key`). The local store keeps it; its readers
name only the kits their viewer may see. The exported metrics go to people who
are no callers of ours, so they carry the names of company-wide kits only and
count the others as :data:`TEAM_KIT` or :data:`PRIVATE_KIT`.

:mod:`app.followups` turns the same events around: of the kits offered, which
were opened.

Every recording is best-effort and never raises into a request.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import OrderedDict
from typing import Any

from app import followups, telemetry
from app.identity import current_sub
from app.observability import local_store
from app.retrieval import MANDATORY_REASON

logger = logging.getLogger(__name__)

#: How long a session's offers stay linkable.
SESSION_WINDOW_SECONDS = 8 * 3600
#: How long a sessionless caller's offers stay linkable.
CALLER_WINDOW_SECONDS = 30 * 60
#: Most sessions/callers remembered at once (least recently used dropped).
MAX_KEYS = 2048
#: Most responses remembered per session/caller.
MAX_OFFERS_PER_KEY = 16

#: Rank label of a mandatory kit appended after the limit cut.
ALWAYS = "always"

#: Exported label of every team's kit, and of every private one.
TEAM_KIT = "(team)"
PRIVATE_KIT = "(private)"

# Who asked: a conversation or session with its caller, or a caller alone.
_CallerKey = tuple[str, ...]


def _exported(key: str) -> str:
    """Return the metric label for the kit with *key*."""
    if key.startswith("~"):
        return PRIVATE_KIT
    return TEAM_KIT if "/" in key else key


class _Offer:
    """One remembered response: when, its id, and each kit's rank."""

    __slots__ = ("forced", "ranks", "resolve_id", "ts")

    def __init__(
        self, resolve_id: str, ranks: dict[str, int], forced: set[str]
    ) -> None:
        self.ts = time.monotonic()
        self.resolve_id = resolve_id
        self.ranks = ranks
        self.forced = forced


class OfferLedger:
    """In-memory, bounded memory of recent offers per session or caller."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._offers: OrderedDict[_CallerKey, list[_Offer]] = OrderedDict()

    def remember(self, key: _CallerKey, offer: _Offer) -> None:
        """Remember *offer* as the newest response for *key*."""
        with self._lock:
            offers = self._offers.pop(key, [])
            offers.append(offer)
            self._offers[key] = offers[-MAX_OFFERS_PER_KEY:]
            while len(self._offers) > MAX_KEYS:
                self._offers.popitem(last=False)

    def find(self, key: _CallerKey, kit: str) -> _Offer | None:
        """Return the newest offer of *kit* to *key* within its window."""
        horizon = time.monotonic() - _window(key)
        with self._lock:
            for offer in reversed(self._offers.get(key, [])):
                if offer.ts < horizon:
                    return None
                if kit in offer.ranks:
                    return offer
        return None

    def clear(self) -> None:
        """Forget everything (tests)."""
        with self._lock:
            self._offers.clear()


_ledger = OfferLedger()


def _window(key: _CallerKey) -> float:
    """Return how long the offers to *key* stay linkable."""
    if key[0] == "caller":
        return CALLER_WINDOW_SECONDS
    return SESSION_WINDOW_SECONDS


def _keys(session_id: str | None, conversation: str | None) -> list[_CallerKey]:
    """Return the keys of who asked, the most precise first: the
    conversation, then the session or else the caller."""
    subject = current_sub()
    keys: list[_CallerKey] = []
    if conversation:
        keys.append(("conversation", conversation, subject or ""))
    if session_id:
        keys.append(("session", session_id, subject or ""))
    elif subject:
        keys.append(("caller", subject))
    return keys


def _who(session_id: str | None) -> _CallerKey | None:
    """Return who asked, whichever conversation it was."""
    return next(iter(_keys(session_id, None)), None)


def record_resolve(
    result: dict[str, Any],
    *,
    response_tokens: int,
    session_id: str | None,
    conversation: str | None = None,
    context: str | None = None,
) -> None:
    """
    Record a ``resolve_kits`` response and remember what it offered.

    :param result: The full resolver result (diagnostic fields included):
        ``engine``, ``candidates``, ``rerank``, ``confidence`` and ``kits``,
        each kit with ``name``, ``key`` and ``reasons``.
    :param response_tokens: Tokens of the payload returned to the client.
    :param session_id: The MCP session id, or ``None`` when sessionless.
    :param conversation: The conversation's id, if it has one.
    :param context: The context the agent passed. Its text is not recorded.
    """
    try:
        resolve_id = uuid.uuid4().hex
        ranks: dict[str, int] = {}
        forced: set[str] = set()
        for rank, kit in enumerate(result.get("kits", []), start=1):
            key_of_kit = kit.get("key", kit["name"])
            ranks[key_of_kit] = rank
            if kit.get("reasons") == [MANDATORY_REASON]:
                forced.add(key_of_kit)
        if ranks:
            offer = _Offer(resolve_id, ranks, forced)
            for key in _keys(session_id, conversation):
                _ledger.remember(key, offer)
        followups.record_offers(result, conversation, _who(session_id))
        asked_again = followups.record_context(result, context, conversation)
        needs_clarification = result.get("needs_clarification") is not None
        engine = result.get("engine") or "none"
        rerank = result.get("rerank")
        candidates = int(result.get("candidates") or 0)
        telemetry.record_resolve(
            engine=engine,
            confidence=result.get("confidence") or "none",
            needs_clarification=needs_clarification,
            context={
                "context_source": "agent" if context else "none",
                "context_filter": result.get("context_filter", "none"),
                "asked_again": asked_again,
            },
            candidates=candidates,
            offers=[
                (_exported(kit), ALWAYS if kit in forced else str(rank))
                for kit, rank in ranks.items()
            ],
            response_tokens=response_tokens,
            rerank=rerank,
        )
        local_store.record_resolve(
            resolve_id=resolve_id,
            engine=engine,
            candidates=candidates,
            offers=[(kit, rank, kit in forced) for kit, rank in ranks.items()],
            response_tokens=response_tokens,
            needs_clarification=needs_clarification,
            rerank=rerank,
        )
    except Exception:  # noqa: BLE001 - metrics must never break a resolve
        logger.debug("selection record_resolve failed", exc_info=True)


def record_fetch(
    *,
    kit: str,
    version: str | None,
    via: str,
    session_id: str | None,
    conversation: str | None = None,
    section_ids: list[str] | None = None,
) -> None:
    """
    Record a fetch of kit content, linked to the offer that preceded it.

    :param kit: The kit's :attr:`app.visibility.VisibleKit.key`.
    :param version: The major served, when known.
    :param via: ``get_kit``, ``resources/read`` or ``skills/get``.
    :param session_id: The MCP session id, or ``None`` when sessionless.
    :param conversation: The conversation the agent named, if it is known.
    :param section_ids: Sections the fetch carried, for the opt-in
        section-level metric.
    """
    try:
        keys = _keys(session_id, conversation)[:1]
        offer = _ledger.find(keys[0], kit) if keys else None
        if not keys:
            label = "unlinked"
        elif offer is None:
            label = "none"
        elif kit in offer.forced:
            label = ALWAYS
        else:
            label = str(offer.ranks[kit])
        exported = _exported(kit)
        telemetry.record_fetch(
            kit=exported,
            via=via,
            offered_rank=label,
            # Section ids of a kit nobody may be told about stay here too.
            section_ids=(section_ids or []) if exported == kit else [],
        )
        local_store.record_fetch(
            kit=kit,
            version=version,
            via=via,
            linked=bool(keys),
            resolve_id=offer.resolve_id if offer else None,
            offered_rank=offer.ranks[kit] if offer else None,
        )
        if via != "skills/get":  # lists the files, returns no text
            who = _who(session_id)
            window = _window(who) if who else 0
            followups.record_opened(kit, conversation, who, window)
    except Exception:  # noqa: BLE001 - metrics must never break a fetch
        logger.debug("selection record_fetch failed", exc_info=True)


def reset_for_tests() -> None:
    """Forget every remembered offer (test hook only)."""
    _ledger.clear()
    followups.reset_for_tests()
