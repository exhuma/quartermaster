"""
Always-on local metrics store (SQLite), independent of OpenTelemetry.

The store records four event streams — resolve calls, the kits each resolve
offered, kit fetches and MCP tool calls — plus a daily catalog snapshot, into
a single SQLite database on a mounted volume (so it survives container
restarts). It keeps only a rolling window (``retention_days``) to bound
storage; long-term history is OTEL's job.

Design rules, mirroring :mod:`app.telemetry`:

* **Best-effort.** Every write is wrapped so a storage failure never raises
  into the request/tool path.
* **OTEL-independent.** Recording is *not* gated on ``telemetry._initialized``;
  it runs whether or not an OTLP endpoint is configured.
* **Event rows, not counters.** Offers carry their resolve's opaque id, so
  the "which kits were offered together" set survives (the behavioural
  distinctness view), and a fetch carries the id and rank of the offer
  :mod:`app.selection_metrics` linked it to (the selection-quality view).
* **No task text, no caller.** Resolve, offer and fetch rows hold kit names,
  ranks, counts, tokens and durations; the session or caller only keys the
  in-memory offer linking and is never written here.

Read/aggregate helpers (used by ``app.routers.metrics``) do all grouping in SQL
where possible; percentiles are computed in Python since SQLite has none.
"""

from __future__ import annotations

import logging
import math
import re
import sqlite3
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.observability import followup_tables

logger = logging.getLogger("app.observability")

# Prune at most once every this-many writes (plus once on init), so a hot path
# never pays for a DELETE on every event.
_PRUNE_EVERY = 200

# Bumped whenever the event tables change shape. An older database loses
# its resolve/offer/fetch rows on open (a rolling window, rebuilt in days)
# instead of carrying migrations for data that expires anyway.
_SCHEMA_VERSION = 2
_EVENT_TABLES = ("resolve_events", "deliveries", "offers", "fetches")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS resolve_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    resolve_id TEXT NOT NULL,
    engine TEXT,
    candidates INTEGER NOT NULL DEFAULT 0,
    kits INTEGER NOT NULL DEFAULT 0,
    response_tokens INTEGER NOT NULL DEFAULT 0,
    needs_clarification INTEGER NOT NULL DEFAULT 0,
    rerank_outcome TEXT,
    rerank_ms REAL
);
CREATE INDEX IF NOT EXISTS ix_resolve_ts ON resolve_events (ts);

CREATE TABLE IF NOT EXISTS offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    resolve_id TEXT NOT NULL,
    kit TEXT NOT NULL,
    rank INTEGER NOT NULL,
    forced INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_offers_ts ON offers (ts);

CREATE TABLE IF NOT EXISTS fetches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    kit TEXT NOT NULL,
    version TEXT,
    via TEXT NOT NULL,
    linked INTEGER NOT NULL DEFAULT 0,
    resolve_id TEXT,
    offered_rank INTEGER
);
CREATE INDEX IF NOT EXISTS ix_fetches_ts ON fetches (ts);

CREATE TABLE IF NOT EXISTS tool_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    tool TEXT NOT NULL,
    ok INTEGER NOT NULL,
    duration_ms REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tool_ts ON tool_calls (ts);

CREATE TABLE IF NOT EXISTS catalog_daily (
    day TEXT PRIMARY KEY,
    kits INTEGER NOT NULL DEFAULT 0,
    sections INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    always_load_tokens INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS kit_version_uses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    subject TEXT,
    project_id TEXT,
    kit TEXT NOT NULL,
    version TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    advisory_shown INTEGER NOT NULL DEFAULT 0,
    resolve_id INTEGER
);
CREATE INDEX IF NOT EXISTS ix_kit_version_uses_ts
    ON kit_version_uses (ts);
CREATE INDEX IF NOT EXISTS ix_kit_version_uses_kit
    ON kit_version_uses (kit, ts);
"""


def _version_sort_key(v: str) -> tuple[int, str]:
    """Sort ``v<N>`` labels numerically, unknown shapes last by label."""
    m = re.fullmatch(r"v(\d+)", v or "")
    return (int(m.group(1)), "") if m else (10**9, v or "")


def _percentile(values: list[float], q: float) -> float:
    """Linear-interpolation percentile (``q`` in ``[0, 1]``); 0.0 if empty."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    k = (len(ordered) - 1) * q
    low = math.floor(k)
    high = math.ceil(k)
    if low == high:
        return float(ordered[int(k)])
    return float(ordered[low] * (high - k) + ordered[high] * (k - low))


class LocalMetricsStore:
    """A thread-safe SQLite-backed rolling-window metrics store.

    A single connection is shared behind a lock (``check_same_thread=False``);
    events are tiny and infrequent, so a global lock is simpler than a pool and
    keeps writes atomic. WAL mode lets the read API run concurrently with
    writes.
    """

    def __init__(
        self,
        db_path: Path,
        retention_days: int,
        version_telemetry_enabled: bool = True,
    ) -> None:
        self._path = Path(db_path)
        self._retention_seconds = max(1, int(retention_days)) * 86_400
        self._version_telemetry_enabled = bool(version_telemetry_enabled)
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._writes = 0

    # -- lifecycle ---------------------------------------------------------

    def init(self) -> None:
        """Open the DB, create the schema, prune once, snapshot the catalog."""
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(
                str(self._path), check_same_thread=False
            )
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._migrate_locked()
            self._conn.executescript(_SCHEMA + followup_tables.SCHEMA)
            self._conn.commit()
            self._prune_locked()
        # Snapshot outside the lock (it reads the catalog, which can be slow)
        # but is itself best-effort and takes the lock only to write.
        self.maybe_snapshot_catalog()

    def close(self) -> None:
        """Close the underlying connection (used in tests and shutdown)."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    # -- write path (best-effort; never raises) ----------------------------

    def record_resolve(
        self,
        *,
        resolve_id: str,
        engine: str,
        candidates: int,
        offers: list[tuple[str, int, bool]],
        response_tokens: int,
        needs_clarification: bool,
        rerank: dict[str, Any] | None = None,
    ) -> None:
        """Record one ``resolve_kits`` response plus the kits it offered.

        :param resolve_id: The opaque id :mod:`app.selection_metrics`
            minted for the response.
        :param engine: The selection engine that ran.
        :param candidates: Retrieval candidates before the limit cut.
        :param offers: ``(kit, rank, forced)`` per offered kit, by its
            :attr:`app.visibility.VisibleKit.key`; *forced*
            marks a mandatory kit appended after the cut.
        :param response_tokens: Tokens of the response.
        :param needs_clarification: Whether the response asks to clarify.
        :param rerank: ``{ms, outcome}`` when an LLM reranked, else ``None``.
        """
        now = time.time()
        try:
            with self._lock:
                conn = self._conn
                if conn is None:
                    return
                conn.execute(
                    "INSERT INTO resolve_events "
                    "(ts, resolve_id, engine, candidates, kits, "
                    " response_tokens, needs_clarification, rerank_outcome, "
                    " rerank_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        now,
                        resolve_id,
                        engine,
                        int(candidates),
                        len(offers),
                        int(response_tokens),
                        1 if needs_clarification else 0,
                        rerank["outcome"] if rerank else None,
                        float(rerank["ms"]) if rerank else None,
                    ),
                )
                conn.executemany(
                    "INSERT INTO offers (ts, resolve_id, kit, rank, forced) "
                    "VALUES (?, ?, ?, ?, ?)",
                    [
                        (now, resolve_id, kit, int(rank), 1 if forced else 0)
                        for kit, rank, forced in offers
                    ],
                )
                conn.commit()
                self._after_write_locked()
        except Exception:  # noqa: BLE001 - metrics must never break a resolve
            logger.debug("record_resolve failed", exc_info=True)

    def record_fetch(
        self,
        *,
        kit: str,
        version: str | None,
        via: str,
        linked: bool,
        resolve_id: str | None = None,
        offered_rank: int | None = None,
    ) -> None:
        """Record one fetch of kit content, with the offer it was linked to.

        :param kit: The kit's :attr:`app.visibility.VisibleKit.key`.
        :param version: The major served, when known.
        :param via: ``get_kit``, ``resources/read`` or ``skills/get``.
        :param linked: Whether the fetch could be attributed to a session or
            caller at all; an unlinked fetch says nothing about selection.
        :param resolve_id: The resolve that offered the kit, if any.
        :param offered_rank: The rank it was offered at, if offered.
        """
        now = time.time()
        try:
            with self._lock:
                conn = self._conn
                if conn is None:
                    return
                conn.execute(
                    "INSERT INTO fetches "
                    "(ts, kit, version, via, linked, resolve_id, "
                    " offered_rank) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        now,
                        kit,
                        version,
                        via,
                        1 if linked else 0,
                        resolve_id,
                        offered_rank,
                    ),
                )
                conn.commit()
                self._after_write_locked()
        except Exception:  # noqa: BLE001
            logger.debug("record_fetch failed", exc_info=True)

    def record_kit_version_use(
        self,
        *,
        kit: str,
        version: str,
        pinned: bool = False,
        advisory_shown: bool = False,
        subject: str | None = None,
        project_id: str | None = None,
        resolve_id: int | None = None,
    ) -> None:
        """Record which major version of a kit was served to a caller.

        Kept in its own table so version/pin semantics stay isolated.
        Feeds the per-kit version-adoption chart and operator telemetry.

        :param kit: The kit's :attr:`app.visibility.VisibleKit.key`.
        :param version: The major version actually served (``v<N>``).
        :param pinned: Whether the served version came from a valid pin
            (the caller's or a server-side pin profile's).
        :param advisory_shown: Whether a ``version_note`` was attached
            (the kit has other majors).
        :param subject: The caller's stable IdP subject, when authenticated.
        :param project_id: Optional stable repo label (telemetry grouping).
        :param resolve_id: The owning ``resolve_events`` id, when this use
            came from a ``resolve_kits`` call; ``None`` for direct
            ``get_kit`` pulls.
        """
        if not self._version_telemetry_enabled:
            return
        now = time.time()
        try:
            with self._lock:
                conn = self._conn
                if conn is None:
                    return
                conn.execute(
                    "INSERT INTO kit_version_uses "
                    "(ts, subject, project_id, kit, version, pinned, "
                    " advisory_shown, resolve_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        now,
                        subject,
                        project_id,
                        kit,
                        version,
                        1 if pinned else 0,
                        1 if advisory_shown else 0,
                        resolve_id,
                    ),
                )
                conn.commit()
                self._after_write_locked()
        except Exception:  # noqa: BLE001 - telemetry must never break a resolve
            logger.debug("record_kit_version_use failed", exc_info=True)

    def record_tool_call(
        self, *, tool: str, ok: bool, duration_ms: float
    ) -> None:
        """Record one MCP tool invocation (name, outcome, duration)."""
        now = time.time()
        try:
            with self._lock:
                conn = self._conn
                if conn is None:
                    return
                conn.execute(
                    "INSERT INTO tool_calls (ts, tool, ok, duration_ms) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        now,
                        tool or "unknown",
                        1 if ok else 0,
                        float(duration_ms),
                    ),
                )
                conn.commit()
                self._after_write_locked()
        except Exception:  # noqa: BLE001
            logger.debug("record_tool_call failed", exc_info=True)

    def write(self, sql: str, params: tuple[Any, ...]) -> int | None:
        """Run one INSERT or UPDATE; return the id of an inserted row, or
        ``None`` when nothing was written."""
        try:
            with self._lock:
                conn = self._conn
                if conn is None:
                    return None
                cursor = conn.execute(sql, params)
                conn.commit()
                self._after_write_locked()
                return cursor.lastrowid
        except Exception:  # noqa: BLE001
            logger.debug("write failed", exc_info=True)
            return None

    def maybe_snapshot_catalog(self) -> None:
        """Write today's catalog snapshot if not already present.

        Opportunistic (no scheduler): the first event of each UTC day pays the
        catalog walk; subsequent calls short-circuit on the ``day`` check. Gives
        the catalog-growth series daily granularity across restarts.
        """
        day = time.strftime("%Y-%m-%d", time.gmtime())
        try:
            with self._lock:
                conn = self._conn
                if conn is None:
                    return
                row = conn.execute(
                    "SELECT 1 FROM catalog_daily WHERE day = ? LIMIT 1",
                    (day,),
                ).fetchone()
                if row is not None:
                    return
            # Compute the (potentially slow) stats outside the lock.
            stats = _compute_catalog_stats()
            if not stats["kits"]:
                return
            with self._lock:
                conn = self._conn
                if conn is None:
                    return
                conn.execute(
                    "INSERT OR REPLACE INTO catalog_daily "
                    "(day, kits, sections, total_tokens, always_load_tokens) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        day,
                        stats["kits"],
                        stats["sections"],
                        stats["total_tokens"],
                        stats["always_load_tokens"],
                    ),
                )
                conn.commit()
        except Exception:  # noqa: BLE001
            logger.debug("maybe_snapshot_catalog failed", exc_info=True)

    def _after_write_locked(self) -> None:
        """Throttled prune; caller must hold the lock."""
        self._writes += 1
        if self._writes % _PRUNE_EVERY == 0:
            self._prune_locked()

    def _prune_locked(self) -> None:
        """Drop rows older than the retention window; caller holds the lock."""
        conn = self._conn
        if conn is None:
            return
        cutoff = time.time() - self._retention_seconds
        for table in (
            "resolve_events",
            "offers",
            "fetches",
            "tool_calls",
            *followup_tables.TABLES,
        ):
            conn.execute(f"DELETE FROM {table} WHERE ts < ?", (cutoff,))
        conn.execute("DELETE FROM kit_version_uses WHERE ts < ?", (cutoff,))
        day_cutoff = time.strftime("%Y-%m-%d", time.gmtime(cutoff - 86_400))
        conn.execute("DELETE FROM catalog_daily WHERE day < ?", (day_cutoff,))
        conn.commit()

    def _migrate_locked(self) -> None:
        """Drop event tables of an older schema; caller holds the lock.

        Runs before the schema script, which then recreates them empty.
        """
        conn = self._conn
        if conn is None:
            return
        (version,) = conn.execute("PRAGMA user_version").fetchone()
        if version >= _SCHEMA_VERSION:
            return
        for table in _EVENT_TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {table}")
        # Per-domain catalog snapshots, replaced by catalog_daily when kit
        # manifests stopped declaring domains.
        conn.execute("DROP TABLE IF EXISTS catalog_snapshots")
        conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
        conn.commit()

    # -- read/aggregate path (used by the /api/metrics endpoint) -----------

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[Any]:
        """Return the rows of a SELECT; none when the store is closed."""
        with self._lock:
            conn = self._conn
            if conn is None:
                return []
            return conn.execute(sql, params).fetchall()

    def kit_selection(
        self, cutoff: float, names: Mapping[str, str]
    ) -> list[dict[str, Any]]:
        """Per kit: how often it was offered, fetched, and fetched unoffered.

        *names* maps the recorded key of every kit the viewer may see
        (:attr:`app.visibility.VisibleKit.key`) to what the viewer calls it;
        rows of any other kit are left out. ``fetched_unoffered`` counts
        linked fetches no recent resolve of the same session or caller had
        offered: a selection miss. Kits the
        catalog holds but no row names are added by the caller (the router),
        which knows the catalog.
        """
        offered = self.query(
            "SELECT kit, COUNT(*) AS n FROM offers WHERE ts >= ? GROUP BY kit",
            (cutoff,),
        )
        fetched = self.query(
            "SELECT kit, COUNT(*) AS n, "
            "SUM(CASE WHEN linked = 1 AND offered_rank IS NULL "
            "    THEN 1 ELSE 0 END) AS missed "
            "FROM fetches WHERE ts >= ? GROUP BY kit",
            (cutoff,),
        )
        by_kit: dict[str, dict[str, Any]] = {}
        for r in offered:
            if r["kit"] in names:
                name = names[r["kit"]]
                by_kit.setdefault(name, _kit_row(name))["offered"] = r["n"]
        for r in fetched:
            if r["kit"] not in names:
                continue
            name = names[r["kit"]]
            row = by_kit.setdefault(name, _kit_row(name))
            row["fetched"] = r["n"]
            row["fetched_unoffered"] = r["missed"] or 0
        return sorted(
            by_kit.values(),
            key=lambda e: (-e["offered"], -e["fetched"], e["kit"]),
        )

    def selection_quality(self, cutoff: float) -> dict[str, Any]:
        """The production recall proxy, from fetches linked to offers.

        Only *linked* fetches count (a session or caller was known): of
        those, ``offered`` were offered by a recent resolve of the same
        session or caller, ``missed`` were not. ``recall_proxy`` is
        ``offered / linked``; ``by_rank`` counts offered fetches by the rank
        the kit was offered at (``always`` for appended mandatory
        kits).
        """
        rows = self.query(
            "SELECT f.linked, f.offered_rank, o.forced FROM fetches f "
            "LEFT JOIN offers o ON o.resolve_id = f.resolve_id "
            "AND o.kit = f.kit WHERE f.ts >= ?",
            (cutoff,),
        )
        linked = [r for r in rows if r["linked"]]
        hits = [r for r in linked if r["offered_rank"] is not None]
        by_rank: dict[str, int] = {}
        for r in hits:
            key = "always" if r["forced"] else str(r["offered_rank"])
            by_rank[key] = by_rank.get(key, 0) + 1
        return {
            "fetches": len(rows),
            "linked": len(linked),
            "offered": len(hits),
            "missed": len(linked) - len(hits),
            "recall_proxy": (len(hits) / len(linked)) if linked else 0.0,
            "by_rank": dict(sorted(by_rank.items(), key=_rank_sort_key)),
        }

    def tokens_timeseries(
        self, cutoff: float, granularity: str = "1d"
    ) -> list[dict[str, Any]]:
        """Per-bucket resolve count and mean/max response tokens.

        *granularity* selects the bucket size (``1h``/``1d``); the ``day``
        key is an opaque, sorted bucket label (a date, or
        ``YYYY-MM-DD HH:00`` hourly).
        """
        fmt = _GRANULARITY_FORMATS.get(granularity, _GRANULARITY_FORMATS["1d"])
        rows = self.query(
            f"SELECT strftime('{fmt}', ts, 'unixepoch') AS day, "
            "COUNT(*) AS resolves, AVG(response_tokens) AS mean, "
            "MAX(response_tokens) AS max FROM resolve_events WHERE ts >= ? "
            "GROUP BY day ORDER BY day ASC",
            (cutoff,),
        )
        return [
            {
                "day": r["day"],
                "resolves": r["resolves"],
                "mean_tokens": round(r["mean"] or 0),
                "max_tokens": r["max"] or 0,
            }
            for r in rows
        ]

    def version_adoption(
        self, kit: str, cutoff: float, granularity: str = "1d"
    ) -> dict[str, Any]:
        """Per-bucket count of which major versions of *kit* were served.

        *kit* is the recorded key (:attr:`app.visibility.VisibleKit.key`),
        not the address a caller uses.

        Powers the per-kit version-adoption chart on the kit detail page.
        Reads ``kit_version_uses``. *granularity*
        selects the bucket size (``1h``/``1d``); the ``day`` key is an
        opaque, sorted bucket label.

        :returns: ``{"granularity", "versions": [...], "buckets":
            [{"day", "counts": {version: n}}]}`` with ``versions`` sorted
            oldest → newest across the window.
        """
        fmt = _GRANULARITY_FORMATS.get(granularity, _GRANULARITY_FORMATS["1d"])
        rows = self.query(
            f"SELECT strftime('{fmt}', ts, 'unixepoch') AS day, "
            "version, COUNT(*) AS uses "
            "FROM kit_version_uses WHERE kit = ? AND ts >= ? "
            "GROUP BY day, version ORDER BY day ASC",
            (kit, cutoff),
        )
        by_day: dict[str, dict[str, int]] = {}
        versions: set[str] = set()
        for r in rows:
            versions.add(r["version"])
            by_day.setdefault(r["day"], {})[r["version"]] = r["uses"]
        ordered_versions = sorted(versions, key=lambda v: _version_sort_key(v))
        buckets = [
            {"day": day, "counts": by_day[day]} for day in sorted(by_day)
        ]
        return {
            "granularity": granularity,
            "versions": ordered_versions,
            "buckets": buckets,
        }

    def resolve_health(self, cutoff: float) -> dict[str, Any]:
        """Engine mix, clarification rate, candidate/kit/token percentiles,
        and the LLM rerank's outcomes and latency."""
        rows = self.query(
            "SELECT engine, candidates, kits, response_tokens, "
            "needs_clarification, rerank_outcome, rerank_ms "
            "FROM resolve_events WHERE ts >= ?",
            (cutoff,),
        )
        engine_mix: dict[str, int] = {}
        rerank_mix: dict[str, int] = {}
        for r in rows:
            engine = r["engine"] or "unknown"
            engine_mix[engine] = engine_mix.get(engine, 0) + 1
            if r["rerank_outcome"]:
                outcome = r["rerank_outcome"]
                rerank_mix[outcome] = rerank_mix.get(outcome, 0) + 1
        total = len(rows)
        tokens = [float(r["response_tokens"]) for r in rows]
        rerank_ms = [r["rerank_ms"] for r in rows if r["rerank_ms"] is not None]
        return {
            "total_calls": total,
            "engine_mix": engine_mix,
            "clarification_rate": (
                sum(1 for r in rows if r["needs_clarification"]) / total
                if total
                else 0.0
            ),
            "candidates_p50": _percentile(
                [float(r["candidates"]) for r in rows], 0.5
            ),
            "kits_p50": _percentile([float(r["kits"]) for r in rows], 0.5),
            "response_tokens_p50": _percentile(tokens, 0.5),
            "response_tokens_p95": _percentile(tokens, 0.95),
            "rerank_mix": rerank_mix,
            "rerank_p50_ms": _percentile(rerank_ms, 0.5),
            "rerank_p95_ms": _percentile(rerank_ms, 0.95),
        }

    def tool_latency(self, cutoff: float) -> list[dict[str, Any]]:
        """Per-tool call count, error count, p50/p95 latency (ms)."""
        rows = self.query(
            "SELECT tool, ok, duration_ms FROM tool_calls WHERE ts >= ?",
            (cutoff,),
        )
        by_tool: dict[str, dict[str, Any]] = {}
        for r in rows:
            entry = by_tool.setdefault(
                r["tool"], {"durations": [], "errors": 0}
            )
            entry["durations"].append(r["duration_ms"])
            if not r["ok"]:
                entry["errors"] += 1
        out = [
            {
                "tool": tool,
                "calls": len(entry["durations"]),
                "errors": entry["errors"],
                "p50_ms": _percentile(entry["durations"], 0.5),
                "p95_ms": _percentile(entry["durations"], 0.95),
            }
            for tool, entry in by_tool.items()
        ]
        out.sort(key=lambda e: e["calls"], reverse=True)
        return out

    def co_occurrence(
        self, cutoff: float, names: Mapping[str, str]
    ) -> dict[str, Any]:
        """Behavioural distinctness: how often two kits are offered together.

        Built from the retrieved offers of each resolve; appended
        mandatory kits are left out, as they travel with every
        resolve. Cell value is the Jaccard ratio
        ``together / (times_a + times_b - together)`` in ``[0, 1]``;
        ``count`` is the raw co-occurrence for tooltips. *names* limits and
        names the kits as for :meth:`kit_selection`.
        """
        rows = self.query(
            "SELECT DISTINCT resolve_id, kit FROM offers "
            "WHERE ts >= ? AND forced = 0",
            (cutoff,),
        )
        by_resolve: dict[str, set[str]] = {}
        for r in rows:
            if r["kit"] in names:
                kits_of = by_resolve.setdefault(r["resolve_id"], set())
                kits_of.add(names[r["kit"]])

        singles: dict[str, int] = {}
        pairs: dict[tuple[str, str], int] = {}
        for kit_set in by_resolve.values():
            members = sorted(kit_set)
            for kit in members:
                singles[kit] = singles.get(kit, 0) + 1
            for i, a in enumerate(members):
                for b in members[i + 1 :]:
                    pairs[(a, b)] = pairs.get((a, b), 0) + 1

        kits = sorted(singles)
        index = {kit: i for i, kit in enumerate(kits)}
        cells: list[dict[str, Any]] = []
        for (a, b), count in pairs.items():
            union = singles[a] + singles[b] - count
            jaccard = (count / union) if union else 0.0
            cells.append(
                {"x": index[a], "y": index[b], "value": jaccard, "count": count}
            )
            cells.append(
                {"x": index[b], "y": index[a], "value": jaccard, "count": count}
            )
        return {"kits": kits, "cells": cells}

    def catalog_growth(
        self, cutoff: float, granularity: str = "1d"
    ) -> dict[str, Any]:
        """Per-bucket catalog token mass, with response tokens overlaid.

        Tells the "flattening" story: catalog mass can climb while the
        tokens resolves return stay flat. Catalog snapshots are stored once
        per UTC day, so under hourly *granularity* each day's snapshot is
        forward-filled across that day's hourly buckets — the catalog area
        holds flat while the response-token line moves — keeping both
        series on one aligned x-axis.
        """
        fmt = _GRANULARITY_FORMATS.get(granularity, _GRANULARITY_FORMATS["1d"])
        day_cutoff = time.strftime("%Y-%m-%d", time.gmtime(cutoff))
        snap_rows = self.query(
            "SELECT day, total_tokens, always_load_tokens "
            "FROM catalog_daily WHERE day >= ? ORDER BY day ASC",
            (day_cutoff,),
        )
        if granularity == "1h":
            catalog = self._catalog_snapshots_hourly(snap_rows, cutoff)
        else:
            catalog = [_snapshot_point(r["day"], r) for r in snap_rows]

        del_rows = self.query(
            f"SELECT strftime('{fmt}', ts, 'unixepoch') AS day, "
            "COALESCE(SUM(response_tokens), 0) AS tokens "
            "FROM resolve_events WHERE ts >= ? GROUP BY day ORDER BY day",
            (cutoff,),
        )
        delivered = [{"day": r["day"], "tokens": r["tokens"]} for r in del_rows]
        return {"catalog": catalog, "delivered": delivered}

    @staticmethod
    def _catalog_snapshots_hourly(
        snap_rows: list[Any], cutoff: float
    ) -> list[dict[str, Any]]:
        """Forward-fill daily catalog snapshots across hourly buckets.

        Steps ``cutoff → now`` in whole hours and emits, for each hourly bucket,
        the snapshot of the UTC day it falls in — so the catalog area stays flat
        within a day while aligning to the hourly delivered series.
        """
        by_day = {r["day"]: r for r in snap_rows}
        if not by_day:
            return []
        out: list[dict[str, Any]] = []
        now = time.time()
        step = int(cutoff - (cutoff % 3600))  # align to top of the hour
        while step <= now:
            day = time.strftime("%Y-%m-%d", time.gmtime(step))
            bucket = time.strftime("%Y-%m-%d %H:00", time.gmtime(step))
            if day in by_day:
                out.append(_snapshot_point(bucket, by_day[day]))
            step += 3600
        return out


def _kit_row(kit: str) -> dict[str, Any]:
    return {"kit": kit, "offered": 0, "fetched": 0, "fetched_unoffered": 0}


def _rank_sort_key(item: tuple[str, int]) -> tuple[int, str]:
    """Sort rank labels numerically, ``always`` last."""
    rank = item[0]
    return (int(rank), "") if rank.isdigit() else (10**9, rank)


def _snapshot_point(bucket: str, row: Any) -> dict[str, Any]:
    return {
        "day": bucket,
        "total_tokens": row["total_tokens"],
        "always_load_tokens": row["always_load_tokens"],
    }


# ---------------------------------------------------------------------------
# Catalog-derived helpers (independent of the DB and of OTEL)
# ---------------------------------------------------------------------------


def _kit_word_sets(subject: Any) -> dict[str, set[str]]:
    """Return each visible kit's description words: the stopword-free tokens
    of its latest major's retrieval document (name, summary, section titles
    and glosses). Used for structural distinctness."""
    from app.retrieval_documents import build_documents
    from app.retrieval_index import tokenize

    docs = [
        d for d in build_documents(subject)[0] if d.version == d.latest_version
    ]
    tokens = tokenize([d.text for d in docs])
    return {d.name: set(t) for d, t in zip(docs, tokens, strict=True)}


def structural_overlap(subject: Any = None) -> dict[str, Any]:
    """Structural distinctness: pairwise description-word Jaccard.

    *subject* says whose kits take part (:func:`app.kits.visible_catalog`);
    by default the company-wide ones.

    Static (needs no usage data), so it works on day one. A bright off-diagonal
    cell = two kits describe overlapping work → they compete for the same
    tasks in selection, or are redundant.
    """
    try:
        sets = _kit_word_sets(subject)
    except Exception:  # noqa: BLE001
        logger.debug("structural_overlap failed", exc_info=True)
        return {"kits": [], "cells": []}
    kits = sorted(sets)
    cells: list[dict[str, Any]] = []
    for i, a in enumerate(kits):
        for j in range(i + 1, len(kits)):
            b = kits[j]
            sa, sb = sets[a], sets[b]
            union = sa | sb
            jaccard = (len(sa & sb) / len(union)) if union else 0.0
            cells.append({"x": i, "y": j, "value": jaccard})
            cells.append({"x": j, "y": i, "value": jaccard})
    return {"kits": kits, "cells": cells}


def _compute_catalog_stats() -> dict[str, int]:
    """Kit/section/token tallies of the company-wide kits, for the snapshot.

    Walks the catalog like ``telemetry._compute_catalog_stats`` but returns
    a plain dict and lives here so the local store never depends on OTEL
    being importable/initialised.
    """
    from app.kits import iter_catalog, read_kit, read_kit_outline
    from app.tokens import count_tokens, estimate_tokens_from_bytes

    stats = {
        "kits": 0,
        "sections": 0,
        "total_tokens": 0,
        "always_load_tokens": 0,
    }
    for info, _applicability in iter_catalog():
        stats["kits"] += 1
        outline = read_kit_outline(info.name, subject=None)
        version = outline["version"]
        for section in outline["sections"]:
            try:
                body = read_kit(
                    info.name, version, [section["id"]], subject=None
                )
                toks = count_tokens(body)
            except Exception:  # noqa: BLE001
                toks = estimate_tokens_from_bytes(section["bytes"])
            stats["sections"] += 1
            stats["total_tokens"] += toks
            if section["always_load"]:
                stats["always_load_tokens"] += toks
    return stats


# ---------------------------------------------------------------------------
# Module-level singleton + best-effort tap helpers (called from request paths)
# ---------------------------------------------------------------------------

_store: LocalMetricsStore | None = None
_init_lock = threading.Lock()

# Window aliases accepted by the API; each maps to a number of seconds. The
# effective window is capped to the configured retention.
_WINDOWS: dict[str, int] = {
    "24h": 24 * 3600,
    "7d": 7 * 86_400,
    "30d": 30 * 86_400,
}
DEFAULT_WINDOW = "7d"

# Time-series bucket sizes accepted by the API; each maps to the ``strftime``
# format that groups a Unix timestamp into that bucket. Hourly is useful for
# watching the 24h window evolve live; daily is the long-view default.
_GRANULARITY_FORMATS: dict[str, str] = {
    "1h": "%Y-%m-%d %H:00",
    "1d": "%Y-%m-%d",
}
DEFAULT_GRANULARITY = "1d"


def init(settings: Any) -> LocalMetricsStore | None:
    """Initialise the process-wide store from settings; idempotent.

    Returns ``None`` (and records nothing thereafter) when
    ``metrics_local_enabled`` is false or initialisation fails.
    """
    global _store
    with _init_lock:
        if _store is not None:
            return _store
        if not getattr(settings, "metrics_local_enabled", True):
            return None
        try:
            store = LocalMetricsStore(
                db_path=getattr(settings, "metrics_local_db_path"),
                retention_days=getattr(
                    settings, "metrics_local_retention_days", 30
                ),
                version_telemetry_enabled=getattr(
                    settings, "version_telemetry_enabled", True
                ),
            )
            store.init()
            _store = store
            return _store
        except Exception:  # noqa: BLE001 - never block app startup on metrics
            logger.warning("local metrics store init failed", exc_info=True)
            return None


def get_store() -> LocalMetricsStore | None:
    """Return the initialised store, or ``None`` if disabled/unavailable."""
    return _store


def reset_for_tests() -> None:
    """Drop the process-wide store (test hook only)."""
    global _store
    with _init_lock:
        if _store is not None:
            _store.close()
        _store = None


def retention_days() -> int:
    """Retention of the active store in days (0 when no store)."""
    store = _store
    return int(store._retention_seconds // 86_400) if store is not None else 0


def record_resolve(**kwargs: Any) -> None:
    """Best-effort tap: forward a resolve event to the store if enabled."""
    store = _store
    if store is not None:
        store.record_resolve(**kwargs)


def record_fetch(**kwargs: Any) -> None:
    """Best-effort tap: forward a kit fetch to the store."""
    store = _store
    if store is not None:
        store.record_fetch(**kwargs)


def write(sql: str, params: tuple[Any, ...]) -> int | None:
    """Best-effort tap: forward one INSERT or UPDATE of the modules that
    have tables of their own; return the id of an inserted row."""
    store = _store
    return store.write(sql, params) if store is not None else None


def record_kit_version_use(**kwargs: Any) -> None:
    """Best-effort tap: forward a kit version-use event to the store."""
    store = _store
    if store is not None:
        store.record_kit_version_use(**kwargs)


def record_tool_call(**kwargs: Any) -> None:
    """Best-effort tap: forward a tool call to the store."""
    store = _store
    if store is not None:
        store.record_tool_call(**kwargs)


def maybe_snapshot_catalog() -> None:
    """Best-effort tap: let the store take today's catalog snapshot."""
    store = _store
    if store is not None:
        store.maybe_snapshot_catalog()
