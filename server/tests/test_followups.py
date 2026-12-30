"""
Tests for :mod:`app.followups`: what the metrics say about the kits agents were
offered, and about the contexts they gave. Events go in where the MCP tools
report them (:mod:`app.selection_metrics`) and come out as the figures of the
Metrics page.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import selection_metrics as sm
from app.observability import followup_tables, local_store
from tests.catalogs import signed_in


@pytest.fixture(autouse=True)
def store(tmp_path: Path) -> Iterator[local_store.LocalMetricsStore]:
    """Install a fresh local store, with a signed-in caller."""
    local_store.reset_for_tests()
    sm.reset_for_tests()
    store = local_store.LocalMetricsStore(tmp_path / "m.db", retention_days=7)
    store.init()
    local_store._store = store
    with signed_in("alice"):
        yield store
    local_store.reset_for_tests()
    sm.reset_for_tests()


def _kit(name: str, **fields: Any) -> dict[str, Any]:
    return {"name": name, "reasons": ["bm25:#1"], **fields}


RULES = _kit("rules", mandatory=True)
MATCH = _kit("match")
UNSURE = _kit("unsure", mandatory=True, only_for=["cooking"])
SENT = _kit("sent", always_load_markdown="Do it.")


def _offer(
    conversation: str | None,
    *kits: dict[str, Any],
    context: str | None = None,
    **result: Any,
) -> None:
    sm.record_resolve(
        {"confidence": "medium", "kits": list(kits), **result},
        response_tokens=1,
        session_id=None,
        conversation=conversation,
        context=context,
    )


def _open(kit: str, conversation: str | None, via: str = "get_kit") -> None:
    sm.record_fetch(
        kit=kit,
        version="v1",
        via=via,
        session_id=None,
        conversation=conversation,
    )


def _figures(kind: str) -> tuple[int, int, int, int]:
    store = local_store.get_store()
    assert store is not None
    row = followup_tables.kit_followups(store, 0)[kind]
    return row["sent"], row["listed"], row["opened"], row["maybe_opened"]


def test_a_kit_counts_once_per_conversation() -> None:
    """Ensure offering and opening a kit again changes no figure, while
    another conversation counts on its own."""
    for _ in range(3):
        _offer("one", SENT, RULES, MATCH)
        _open("rules", "one")
    _offer("two", RULES)

    assert _figures("mandatory") == (0, 2, 1, 0)
    assert _figures("matching") == (1, 1, 0, 0)


def test_only_kits_the_agent_should_look_at_are_expected_to_be_opened() -> None:
    """Ensure kits of a weak match do not count unless mandatory, and those
    the agent has to judge count apart."""
    _offer("one", MATCH, RULES, UNSURE, confidence="low")

    assert _figures("matching") == (0, 0, 0, 0)
    assert _figures("mandatory") == (0, 1, 0, 0)
    assert _figures("unsure") == (0, 1, 0, 0)


def test_a_kit_the_agent_already_has_is_not_expected_to_be_opened() -> None:
    """Ensure a kit opened before its first offer does not count, and one
    whose text comes with a later response counts as sent."""
    _open("match", "one")
    _offer("one", MATCH, _kit("sent"))
    _offer("one", SENT)

    assert _figures("matching") == (1, 0, 0, 0)


def test_a_fetch_without_a_conversation_is_only_a_maybe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure such a fetch marks one offer to the same caller, the newest,
    once and only within the window, and never one known to be opened."""
    clock = {"now": 1000.0}
    monkeypatch.setattr("app.followups.time.monotonic", lambda: clock["now"])
    _offer("one", RULES, MATCH)
    _offer("two", RULES)
    with signed_in("bob"):
        _open("rules", None)
    _open("rules", None, via="skills/get")  # returns no text
    assert _figures("mandatory") == (0, 2, 0, 0)

    _open("rules", None, via="resources/read")
    _open("rules", None)
    assert _figures("mandatory") == (0, 2, 0, 1)
    _open("rules", "two")
    assert _figures("mandatory") == (0, 2, 1, 0)

    clock["now"] += sm.CALLER_WINDOW_SECONDS + 1
    _open("match", None)
    assert _figures("matching") == (0, 1, 0, 0)


def test_contexts_are_counted_by_what_they_did() -> None:
    """Ensure calls count by context, domains by outcome, hidden domains are
    not named, and only another context after kits were left out counts as
    asking again."""
    left_out: dict[str, Any] = {
        "context_filter": "applied",
        "domain_outcomes": {
            "crew/music": "fits",
            "crew/cooking": "left_out",
            "secret/secret": "left_out",
        },
        "left_out_by_context": {"domains": {"cooking": {"kits": 2}}},
    }
    unsure = {
        "context_filter": "applied",
        "domain_outcomes": {"crew/cooking": "unclear"},
    }
    _offer("one")
    _offer("one", context="A concert.", **left_out)
    _offer("one", context="A concert.", **left_out)
    _offer("two", context="A dinner.", context_filter="skipped")
    _offer("one", context="A concert with dinner.", **unsure)
    _offer("one", context="A dinner.", **unsure)

    store = local_store.get_store()
    assert store is not None
    names = {"crew/cooking": "cooking", "crew/music": "music"}
    assert followup_tables.context_use(store, 0, names) == {
        "calls": 6,
        "given": 5,
        "skipped": 1,
        "left_out": 2,
        "asked_again": 1,
        "domains": [
            {"domain": "cooking", "fits": 0, "unclear": 2, "left_out": 2},
            {"domain": "music", "fits": 2, "unclear": 0, "left_out": 0},
        ],
    }


def test_the_store_holds_no_conversation_and_no_context(
    store: local_store.LocalMetricsStore,
) -> None:
    """Ensure neither the id, the caller nor the context reaches the disk."""
    _offer("conversation-1", RULES, context="A very private dinner.")
    _open("rules", "conversation-1")
    assert store._conn is not None
    dump = "\n".join(store._conn.iterdump())

    assert "'rules'" in dump
    for secret in ("conversation-1", "alice", "private dinner"):
        assert secret not in dump


def test_an_empty_period_has_every_figure() -> None:
    """Ensure the figures of an unused server have the shape the page
    reads."""
    store = local_store.get_store()
    assert store is not None
    assert (
        followup_tables.kit_followups(store, 0)
        == followup_tables.empty_followups()
    )
    assert (
        followup_tables.context_use(store, 0, {})
        == followup_tables.empty_context_use()
    )
