"""
What agents did with the kits they were offered, and what contexts did.

Two parts of the local metrics store (:mod:`app.observability.local_store`),
written by :mod:`app.followups`. ``kit_followups`` has one row per conversation
and kit, however often the kit was offered in it. It never says which
conversation or caller that was. ``context_uses`` has one row per
``resolve_kits`` call, ``context_domains`` one per call and domain that the
filter looked at; neither holds the text of a context.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.observability.local_store import LocalMetricsStore

TABLES = ("kit_followups", "context_uses", "context_domains")

SCHEMA = """
CREATE TABLE IF NOT EXISTS kit_followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    kit TEXT NOT NULL,
    kind TEXT NOT NULL,
    state TEXT NOT NULL,
    maybe_opened INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_kit_followups_ts ON kit_followups (ts);

CREATE TABLE IF NOT EXISTS context_uses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    given INTEGER NOT NULL,
    filter TEXT NOT NULL,
    left_out INTEGER NOT NULL,
    asked_again INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_context_uses_ts ON context_uses (ts);

CREATE TABLE IF NOT EXISTS context_domains (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    domain TEXT NOT NULL,
    outcome TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_context_domains_ts ON context_domains (ts);
"""

#: Why a kit was offered: it is mandatory, its description matches the task, or
#: the context fits its field only just, so the agent is to judge.
KINDS = ("mandatory", "matching", "unsure")

#: What a context can say about a domain.
OUTCOMES = ("fits", "unclear", "left_out")


def empty_followups() -> dict[str, dict[str, int]]:
    """Return :func:`kit_followups` for a period without any."""
    return {
        kind: {"sent": 0, "listed": 0, "opened": 0, "maybe_opened": 0}
        for kind in KINDS
    }


def kit_followups(
    store: LocalMetricsStore, cutoff: float
) -> dict[str, dict[str, int]]:
    """
    Count what became of the offered kits, by why they were offered.

    A kit counts once per conversation. ``sent`` came with its text, so there
    was nothing to open. ``listed`` came as a pointer. Of these, ``opened``
    were opened in the same conversation, and ``maybe_opened`` more were opened
    by a call that did not say which conversation it belongs to.

    :param store: The metrics store.
    :param cutoff: Start of the period (Unix time).
    """
    figures = empty_followups()
    for row in store.query(
        "SELECT kind, SUM(state = 'sent') AS sent, "
        "SUM(state != 'sent') AS listed, SUM(state = 'opened') AS opened, "
        "SUM(state = 'listed' AND maybe_opened) AS maybe_opened "
        "FROM kit_followups WHERE ts >= ? GROUP BY kind",
        (cutoff,),
    ):
        if row["kind"] in figures:
            figures[row["kind"]] = {
                key: row[key] for key in figures[row["kind"]]
            }
    return figures


def empty_context_use() -> dict[str, Any]:
    """Return :func:`context_use` for a period without calls."""
    return {
        "calls": 0,
        "given": 0,
        "skipped": 0,
        "left_out": 0,
        "asked_again": 0,
        "domains": [],
    }


def context_use(
    store: LocalMetricsStore, cutoff: float, domains: Mapping[str, str]
) -> dict[str, Any]:
    """
    Count how often agents gave a context, and what it did.

    :param store: The metrics store.
    :param cutoff: Start of the period (Unix time).
    :param domains: What the viewer calls the domains they may know of, by
        key; others are not named.
    :returns: ``calls`` in total, of these ``given`` with a context, ``skipped``
        where it could not be judged, ``left_out`` where kits were left out and
        ``asked_again`` that came with another context right after that; and
        ``domains``: ``{domain, fits, unclear, left_out}``, by name.
    """
    [totals] = store.query(
        "SELECT COUNT(*) AS calls, SUM(given) AS given, "
        "SUM(filter = 'skipped') AS skipped, SUM(left_out) AS left_out, "
        "SUM(asked_again) AS asked_again FROM context_uses WHERE ts >= ?",
        (cutoff,),
    ) or [{}]
    figures = {
        key: totals[key] or 0
        for key in ("calls", "given", "skipped", "left_out", "asked_again")
        if totals
    }
    by_domain: dict[str, dict[str, Any]] = {}
    for row in store.query(
        "SELECT domain, outcome, COUNT(*) AS n FROM context_domains "
        "WHERE ts >= ? GROUP BY domain, outcome ORDER BY domain",
        (cutoff,),
    ):
        if name := domains.get(row["domain"]):
            entry = by_domain.setdefault(
                name, {"domain": name, **dict.fromkeys(OUTCOMES, 0)}
            )
            entry[row["outcome"]] = row["n"]
    return {**empty_context_use(), **figures, "domains": [*by_domain.values()]}
