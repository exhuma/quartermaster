"""
Tests for :mod:`app.selection_metrics`: linking fetches to the offers of
``resolve_kits``, by MCP session or by caller within a window, and what is
written to the local store.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import selection_metrics as sm
from app.identity import reset_identity, set_identity
from app.observability import local_store


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[local_store.LocalMetricsStore]:
    """Install a fresh local store and forget every remembered offer."""
    local_store.reset_for_tests()
    sm.reset_for_tests()
    store = local_store.LocalMetricsStore(tmp_path / "m.db", retention_days=7)
    store.init()
    local_store._store = store
    yield store
    local_store.reset_for_tests()
    sm.reset_for_tests()


def _result(*kits: str, forced: tuple[str, ...] = ()) -> dict[str, Any]:
    """A resolver result offering *kits*, then the *forced* ones."""
    return {
        "engine": "hybrid",
        "candidates": 12,
        "rerank": None,
        "needs_clarification": None,
        "kits": [{"name": k, "reasons": ["bm25:#1"]} for k in kits]
        + [{"name": k, "reasons": ["always-select"]} for k in forced],
    }


def _fetches(store: local_store.LocalMetricsStore) -> list[dict[str, Any]]:
    rows = store._conn.execute(
        "SELECT kit, via, linked, resolve_id, offered_rank FROM fetches "
        "ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]


def test_fetch_in_the_same_session_links_to_the_offer_rank(store) -> None:
    """Ensure a session's fetch carries the rank its resolve offered."""
    sm.record_resolve(
        _result("kit-a", "kit-b"), response_tokens=500, session_id="s-1"
    )
    sm.record_fetch(kit="kit-b", version="v1", via="get_kit", session_id="s-1")

    [fetch] = _fetches(store)
    assert (fetch["linked"], fetch["offered_rank"]) == (1, 2)
    resolve_id = store._conn.execute(
        "SELECT resolve_id FROM resolve_events"
    ).fetchone()["resolve_id"]
    assert fetch["resolve_id"] == resolve_id


def test_fetch_of_an_unoffered_kit_is_a_miss(store) -> None:
    """Ensure a linked fetch of a kit nobody offered has no rank."""
    sm.record_resolve(_result("kit-a"), response_tokens=1, session_id="s-1")
    sm.record_fetch(kit="kit-z", version="v1", via="get_kit", session_id="s-1")
    sm.record_fetch(kit="kit-a", version="v1", via="get_kit", session_id="s-2")

    assert [(f["linked"], f["offered_rank"]) for f in _fetches(store)] == [
        (1, None),
        (1, None),
    ]
    assert store.selection_quality(0.0)["missed"] == 2


def test_sessionless_fetch_links_by_caller(store) -> None:
    """Ensure without a session the caller links the fetch to its offer."""
    tokens = set_identity("alice", "Alice")
    try:
        sm.record_resolve(_result("kit-a"), response_tokens=1, session_id=None)
        sm.record_fetch(
            kit="kit-a", version="v1", via="skills/get", session_id=None
        )
    finally:
        reset_identity(tokens)
    tokens = set_identity("bob", "Bob")
    try:
        sm.record_fetch(
            kit="kit-a", version="v1", via="skills/get", session_id=None
        )
    finally:
        reset_identity(tokens)

    assert [f["offered_rank"] for f in _fetches(store)] == [1, None]


def test_caller_offers_expire_after_the_window(
    store, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure a caller's offer stops linking after the caller window."""
    clock = {"now": 1000.0}
    monkeypatch.setattr(sm.time, "monotonic", lambda: clock["now"])
    tokens = set_identity("alice", "Alice")
    try:
        sm.record_resolve(_result("kit-a"), response_tokens=1, session_id=None)
        clock["now"] += sm.CALLER_WINDOW_SECONDS + 1
        sm.record_fetch(
            kit="kit-a", version="v1", via="get_kit", session_id=None
        )
    finally:
        reset_identity(tokens)

    assert _fetches(store)[0]["offered_rank"] is None


def test_anonymous_sessionless_fetch_is_unlinked(store) -> None:
    """Ensure a fetch nobody can be attributed to says nothing."""
    sm.record_resolve(_result("kit-a"), response_tokens=1, session_id=None)
    sm.record_fetch(kit="kit-a", version="v1", via="get_kit", session_id=None)

    [fetch] = _fetches(store)
    assert (fetch["linked"], fetch["offered_rank"]) == (0, None)
    assert store.selection_quality(0.0)["linked"] == 0


def test_newest_offer_wins(store) -> None:
    """Ensure a fetch links to the latest resolve that offered the kit."""
    sm.record_resolve(
        _result("kit-a", "kit-b"), response_tokens=1, session_id="s"
    )
    sm.record_resolve(_result("kit-b"), response_tokens=1, session_id="s")
    sm.record_fetch(kit="kit-b", version="v1", via="get_kit", session_id="s")

    assert _fetches(store)[0]["offered_rank"] == 1


def test_forced_kits_are_offered_as_always(store) -> None:
    """Ensure an appended always_select kit is marked as forced."""
    sm.record_resolve(
        _result("kit-a", forced=("kit-v",)), response_tokens=1, session_id="s"
    )
    sm.record_fetch(kit="kit-v", version="v1", via="get_kit", session_id="s")

    assert store.selection_quality(0.0)["by_rank"] == {"always": 1}
    forced = store._conn.execute(
        "SELECT kit FROM offers WHERE forced = 1"
    ).fetchall()
    assert [r["kit"] for r in forced] == ["kit-v"]


def test_resolve_row_holds_the_response_figures(store) -> None:
    """Ensure engine, candidates, kits, tokens and clarification persist."""
    result = _result("kit-a", "kit-b")
    result["needs_clarification"] = {"reason": "low_confidence"}
    result["rerank"] = {"ms": 12.5, "outcome": "changed"}
    sm.record_resolve(result, response_tokens=777, session_id=None)

    row = dict(
        store._conn.execute(
            "SELECT engine, candidates, kits, response_tokens, "
            "needs_clarification, rerank_outcome, rerank_ms "
            "FROM resolve_events"
        ).fetchone()
    )
    assert row == {
        "engine": "hybrid",
        "candidates": 12,
        "kits": 2,
        "response_tokens": 777,
        "needs_clarification": 1,
        "rerank_outcome": "changed",
        "rerank_ms": 12.5,
    }


def test_recording_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure a broken store cannot break a resolve or a fetch."""

    def _boom(**_kwargs: Any) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(local_store, "record_resolve", _boom)
    monkeypatch.setattr(local_store, "record_fetch", _boom)
    sm.record_resolve(_result("kit-a"), response_tokens=1, session_id="s")
    sm.record_fetch(kit="kit-a", version="v1", via="get_kit", session_id="s")
