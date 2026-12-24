"""
Tests for the always-on local metrics store (``app.observability.local_store``).

These exercise the SQLite event store directly against a ``tmp_path`` database:
schema init, record→aggregate roundtrips (offers, fetches, the recall proxy),
rolling-window pruning, behavioural co-occurrence, and the static
structural-overlap (description Jaccard).
The store is deliberately OTEL-independent, so nothing here touches telemetry.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.observability import local_store as ls

# A viewer who sees every kit the tests record, under its own name.
_NAMES = {k: k for k in ("kit-a", "kit-b", "kit-c", "v", "old", "new")}


@pytest.fixture()
def store(tmp_path: Path) -> ls.LocalMetricsStore:
    s = ls.LocalMetricsStore(tmp_path / "metrics.db", retention_days=7)
    s.init()
    return s


def _resolve(
    store: ls.LocalMetricsStore,
    resolve_id: str,
    offers: list[tuple[str, int, bool]],
    *,
    tokens: int = 100,
    engine: str = "hybrid",
    candidates: int = 25,
    needs_clarification: bool = False,
    rerank: dict[str, Any] | None = None,
) -> None:
    store.record_resolve(
        resolve_id=resolve_id,
        engine=engine,
        candidates=candidates,
        offers=offers,
        response_tokens=tokens,
        needs_clarification=needs_clarification,
        rerank=rerank,
    )


def test_init_is_idempotent_and_creates_schema(tmp_path: Path) -> None:
    """Ensure a second init is harmless and an empty store aggregates."""
    s = ls.LocalMetricsStore(tmp_path / "m.db", retention_days=7)
    s.init()
    s.init()
    assert s.kit_selection(0.0, {}) == []
    assert s.tokens_timeseries(0.0) == []
    assert s.resolve_health(0.0)["total_calls"] == 0
    assert s.selection_quality(0.0)["recall_proxy"] == 0.0


def test_kit_selection_counts_offers_fetches_and_misses(
    store: ls.LocalMetricsStore,
) -> None:
    """Ensure per-kit offered/fetched/unoffered counts come from the rows."""
    _resolve(store, "r1", [("kit-a", 1, False), ("kit-b", 2, False)])
    store.record_fetch(
        kit="kit-a",
        version="v1",
        via="get_kit",
        linked=True,
        resolve_id="r1",
        offered_rank=1,
    )
    store.record_fetch(kit="kit-c", version="v1", via="get_kit", linked=True)
    store.record_fetch(kit="kit-c", version="v1", via="get_kit", linked=False)

    rows = {r["kit"]: r for r in store.kit_selection(0.0, _NAMES)}
    assert rows["kit-a"] == {
        "kit": "kit-a",
        "offered": 1,
        "fetched": 1,
        "fetched_unoffered": 0,
    }
    assert rows["kit-b"]["fetched"] == 0
    # Only the linked fetch of an unoffered kit is a miss.
    assert rows["kit-c"]["offered"] == 0
    assert rows["kit-c"]["fetched"] == 2
    assert rows["kit-c"]["fetched_unoffered"] == 1


def test_selection_quality_recall_proxy_and_ranks(
    store: ls.LocalMetricsStore,
) -> None:
    """Ensure the proxy counts linked fetches only, by offered rank."""
    _resolve(
        store,
        "r1",
        [("kit-a", 1, False), ("kit-b", 2, False), ("kit-v", 3, True)],
    )
    for kit, rank in [("kit-a", 1), ("kit-b", 2), ("kit-v", 3)]:
        store.record_fetch(
            kit=kit,
            version="v1",
            via="resources/read",
            linked=True,
            resolve_id="r1",
            offered_rank=rank,
        )
    store.record_fetch(kit="kit-x", version="v1", via="get_kit", linked=True)
    store.record_fetch(kit="kit-y", version=None, via="get_kit", linked=False)

    quality = store.selection_quality(0.0)
    assert quality["fetches"] == 5
    assert quality["linked"] == 4
    assert quality["offered"] == 3
    assert quality["missed"] == 1
    assert quality["recall_proxy"] == pytest.approx(0.75)
    assert quality["by_rank"] == {"1": 1, "2": 1, "always": 1}


def test_tokens_timeseries_hourly_vs_daily_buckets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure response tokens are averaged per hour or per day bucket."""
    clock = {"now": 1_000_000.0}  # 1970-01-12 13:46:40 UTC
    monkeypatch.setattr(ls.time, "time", lambda: clock["now"])
    s = ls.LocalMetricsStore(tmp_path / "m.db", retention_days=7)
    s.init()

    _resolve(s, "r1", [("kit-a", 1, False)], tokens=100)
    clock["now"] += 3600
    _resolve(s, "r2", [("kit-a", 1, False)], tokens=300)

    hourly = s.tokens_timeseries(0.0, "1h")
    assert [p["mean_tokens"] for p in hourly] == [100, 300]

    daily = s.tokens_timeseries(0.0, "1d")
    assert len(daily) == 1
    assert daily[0] == {
        "day": daily[0]["day"],
        "resolves": 2,
        "mean_tokens": 200,
        "max_tokens": 300,
    }


def test_catalog_growth_hourly_forward_fills_daily_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(ls.time, "time", lambda: clock["now"])
    s = ls.LocalMetricsStore(tmp_path / "m.db", retention_days=7)
    s.init()

    day = ls.time.strftime("%Y-%m-%d", ls.time.gmtime(clock["now"]))
    with s._lock:
        s._conn.execute("DELETE FROM catalog_daily")
        s._conn.execute(
            "INSERT INTO catalog_daily "
            "(day, kits, sections, total_tokens, always_load_tokens) "
            "VALUES (?, ?, ?, ?, ?)",
            (day, 1, 1, 500, 100),
        )
        s._conn.commit()

    g = s.catalog_growth(0.0, "1h")
    # The single daily snapshot is forward-filled across hourly buckets, each
    # holding the day's value and labelled with an hourly ("day HH:00") bucket.
    assert g["catalog"]
    assert all(p["day"].startswith(day + " ") for p in g["catalog"])
    assert all(p["total_tokens"] == 500 for p in g["catalog"])


def test_resolve_health_engine_clarification_and_rerank(
    store: ls.LocalMetricsStore,
) -> None:
    """Ensure engine mix, clarification rate and rerank stats aggregate."""
    _resolve(
        store,
        "r1",
        [("kit-a", 1, False)],
        engine="hybrid+rerank",
        rerank={"ms": 120.0, "outcome": "changed"},
    )
    _resolve(
        store,
        "r2",
        [],
        tokens=10,
        engine="hybrid",
        candidates=0,
        needs_clarification=True,
        rerank={"ms": 40.0, "outcome": "failed"},
    )
    health = store.resolve_health(0.0)
    assert health["total_calls"] == 2
    assert health["engine_mix"] == {"hybrid+rerank": 1, "hybrid": 1}
    assert health["clarification_rate"] == 0.5
    assert health["rerank_mix"] == {"changed": 1, "failed": 1}
    assert health["rerank_p50_ms"] == pytest.approx(80.0)
    assert health["response_tokens_p95"] == pytest.approx(95.5)


def test_tool_latency_percentiles_and_errors(
    store: ls.LocalMetricsStore,
) -> None:
    for d, ok in [(10.0, True), (20.0, True), (30.0, False)]:
        store.record_tool_call(tool="get_kit", ok=ok, duration_ms=d)
    rows = {r["tool"]: r for r in store.tool_latency(0.0)}
    assert rows["get_kit"]["calls"] == 3
    assert rows["get_kit"]["errors"] == 1
    assert rows["get_kit"]["p50_ms"] == 20.0


def test_co_occurrence_jaccard_leaves_out_forced_kits(
    store: ls.LocalMetricsStore,
) -> None:
    """Ensure co-offers are Jaccard ratios over retrieved offers only."""
    _resolve(
        store, "r1", [("kit-a", 1, False), ("kit-b", 2, False), ("v", 3, True)]
    )
    _resolve(store, "r2", [("kit-a", 1, False), ("kit-c", 2, False)])
    result = store.co_occurrence(0.0, _NAMES)
    assert result["kits"] == ["kit-a", "kit-b", "kit-c"]
    idx = {k: i for i, k in enumerate(result["kits"])}
    # kit-a appears in 2 resolves, kit-b in 1, together once → 1/(2+1-1)=0.5
    ab = [
        c
        for c in result["cells"]
        if c["x"] == idx["kit-a"] and c["y"] == idx["kit-b"]
    ]
    assert ab and ab[0]["value"] == pytest.approx(0.5)
    assert ab[0]["count"] == 1


def test_rolling_window_prunes_old_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure rows older than the retention window are pruned."""
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(ls.time, "time", lambda: clock["now"])
    s = ls.LocalMetricsStore(tmp_path / "m.db", retention_days=1)
    s.init()

    _resolve(s, "old", [("old", 1, False)])
    s.record_fetch(kit="old", version="v1", via="get_kit", linked=False)
    clock["now"] += 2 * 86_400
    _resolve(s, "new", [("new", 1, False)])

    s._prune_locked()
    assert {r["kit"] for r in s.kit_selection(0.0, _NAMES)} == {"new"}


def test_structural_overlap_jaccard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure overlap is the Jaccard of the kits' description words."""
    from app.retrieval_documents import KitDocument

    def _doc(name: str, text: str) -> KitDocument:
        return KitDocument(
            name=name,
            version="v1",
            text=text,
            summary=text,
            latest_version="v1",
            mandatory=False,
            requires_tools=(),
            private=False,
        )

    docs = [
        _doc("kit-a", "python fastapi backend"),
        _doc("kit-b", "python django backend"),
    ]
    monkeypatch.setattr(
        "app.retrieval_documents.build_documents", lambda _s: (docs, [])
    )
    result = ls.structural_overlap()
    assert result["kits"] == ["kit-a", "kit-b"]
    # Shared: python, backend; union adds fastapi, django → 2/4.
    cell = next(c for c in result["cells"] if c["x"] == 0 and c["y"] == 1)
    assert cell["value"] == pytest.approx(0.5)


def test_old_per_domain_snapshots_are_dropped(tmp_path: Path) -> None:
    """Ensure a store from before catalog_daily loses the old table."""
    import sqlite3

    db_path = tmp_path / "old.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE catalog_snapshots (day TEXT, domain TEXT)")
    conn.commit()
    conn.close()
    s = ls.LocalMetricsStore(db_path, retention_days=7)
    s.init()
    tables = {
        r["name"] for r in s._conn.execute("SELECT name FROM sqlite_master")
    }
    assert "catalog_snapshots" not in tables
    assert "catalog_daily" in tables


def test_old_event_schema_is_dropped(tmp_path: Path) -> None:
    """Ensure a store from before offers/fetches restarts its event rows."""
    import sqlite3

    db_path = tmp_path / "old.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE resolve_events (id INTEGER PRIMARY KEY, ts REAL, "
        "engine TEXT, confidence TEXT, subject TEXT)"
    )
    conn.execute(
        "INSERT INTO resolve_events (ts, engine, subject) "
        "VALUES (1.0, 'lexical', 'alice')"
    )
    conn.execute("CREATE TABLE deliveries (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()

    s = ls.LocalMetricsStore(db_path, retention_days=7)
    s.init()
    tables = {
        r["name"] for r in s._conn.execute("SELECT name FROM sqlite_master")
    }
    assert "deliveries" not in tables
    assert {"offers", "fetches"} <= tables
    cols = {
        r["name"] for r in s._conn.execute("PRAGMA table_info(resolve_events)")
    }
    assert "subject" not in cols
    assert s.resolve_health(0.0)["total_calls"] == 0


def test_event_rows_hold_no_caller(store: ls.LocalMetricsStore) -> None:
    """Ensure no resolve, offer or fetch column can hold a caller."""
    for table in ("resolve_events", "offers", "fetches"):
        cols = {
            r["name"]
            for r in store._conn.execute(f"PRAGMA table_info({table})")
        }
        assert not cols & {"subject", "session_id", "task", "project_id"}


# ---------------------------------------------------------------------------
# kit_version_uses: version-adoption telemetry
# ---------------------------------------------------------------------------


def test_record_kit_version_use_and_adoption_series(
    store: ls.LocalMetricsStore,
) -> None:
    store.record_kit_version_use(
        kit="kit-alpha",
        version="v1",
        pinned=False,
        advisory_shown=True,
        subject="alice",
        project_id="qm_1",
    )
    store.record_kit_version_use(
        kit="kit-alpha",
        version="v1",
        pinned=True,
        subject="bob",
    )
    store.record_kit_version_use(
        kit="kit-alpha",
        version="v2",
        pinned=True,
        project_id="qm_1",
    )
    # A different kit must not leak into kit-alpha's series.
    store.record_kit_version_use(kit="kit-beta", version="v1")

    adoption = store.version_adoption("kit-alpha", 0.0, "1d")
    assert adoption["versions"] == ["v1", "v2"]
    assert len(adoption["buckets"]) == 1
    counts = adoption["buckets"][0]["counts"]
    assert counts == {"v1": 2, "v2": 1}


def test_version_adoption_empty_for_unknown_kit(
    store: ls.LocalMetricsStore,
) -> None:
    adoption = store.version_adoption("nope", 0.0, "1d")
    assert adoption["versions"] == []
    assert adoption["buckets"] == []


def test_version_telemetry_gate_disables_recording(tmp_path: Path) -> None:
    s = ls.LocalMetricsStore(
        tmp_path / "m.db", retention_days=7, version_telemetry_enabled=False
    )
    s.init()
    s.record_kit_version_use(kit="kit-alpha", version="v1")
    assert s.version_adoption("kit-alpha", 0.0, "1d")["buckets"] == []
