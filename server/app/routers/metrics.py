"""
In-app metrics API for the Metrics dashboard.

Read-only endpoint that aggregates the always-on local event store
(:mod:`app.observability.local_store`) into a single bundle the SPA renders as
ECharts graphs. It answers: does selection offer the kits agents go on to
fetch (the production recall proxy, per-kit offers and fetches, kits never
offered), how many tokens a resolve costs, and how distinct kits are
(description overlap + behavioural co-occurrence), plus whether agents open the
kits they are offered, what their contexts leave out, selection health, tool
latency, and catalog growth.

This path is deliberately independent of OpenTelemetry: it reads the local
SQLite store, not the OTLP exporters, so the dashboard works even when OTEL is
broken or unconfigured. The bundle's ``meta.otel_status`` reports the OTLP
export state so the UI can badge it without depending on it.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app import domains as domains_mod
from app import telemetry
from app.kits import find_kit, visible_catalog
from app.media_types import VendorJSONResponse, require_vendor_accept
from app.observability import followup_tables, local_store
from app.services.kit_access import KitPlace, readable_kit
from app.services.kit_service import list_versions
from app.visibility import VisibleKit, shared_view

router = APIRouter(
    prefix="/api",
    tags=["metrics"],
    default_response_class=VendorJSONResponse,
    dependencies=[Depends(require_vendor_accept)],
    responses={406: {"description": "Vendor media type not requested."}},
)

_WINDOW = Query(
    default=local_store.DEFAULT_WINDOW,
    description="Time window: 24h, 7d, or 30d (capped to retention).",
)
_GRANULARITY = Query(
    default=local_store.DEFAULT_GRANULARITY,
    description="Time-series bucket size: 1h or 1d.",
)


def _otel_status() -> str:
    """Summarise OTLP export health for the UI badge.

    ``inert`` = no OTLP exporter configured (nothing to export); ``exporting``
    = all configured signals exported OK; ``failing`` = at least one export
    failed; ``configured`` = exporters set up but nothing exported yet.
    """
    try:
        health = telemetry.export_health()
    except Exception:  # noqa: BLE001 - the dashboard never depends on OTEL
        return "unknown"
    if not health:
        return "inert"
    if any(entry.get("ok") is False for entry in health):
        return "failing"
    if all(entry.get("ok") is True for entry in health):
        return "exporting"
    return "configured"


_EMPTY_QUALITY: dict[str, Any] = {
    "fetches": 0,
    "linked": 0,
    "offered": 0,
    "missed": 0,
    "recall_proxy": 0.0,
    "by_rank": {},
}
_EMPTY_HEALTH: dict[str, Any] = {
    "total_calls": 0,
    "engine_mix": {},
    "clarification_rate": 0.0,
    "candidates_p50": 0.0,
    "kits_p50": 0.0,
    "response_tokens_p50": 0.0,
    "response_tokens_p95": 0.0,
    "rerank_mix": {},
    "rerank_p50_ms": 0.0,
    "rerank_p95_ms": 0.0,
}


def _visible_names() -> dict[str, str]:
    """
    Return what the caller calls each shared kit they may see, by the key
    it is recorded under (:attr:`app.visibility.VisibleKit.key`).

    Events of any other kit must not be named to them: hidden ones, private
    ones and those that no longer exist, which cannot be told apart.
    """
    try:
        catalog = visible_catalog(shared_view())
        return {key: kit.address for key, kit in catalog.by_key.items()}
    except Exception:  # noqa: BLE001 - the dashboard never fails on this
        return {}


def _visible_domains() -> set[str]:
    """Return the ids of the domains the caller's shared kits may have."""
    try:
        registry, _problems = domains_mod.load_registry(shared_view())
        return set(registry)
    except Exception:  # noqa: BLE001 - the dashboard never fails on this
        return set()


def _with_catalog_kits(
    rows: list[dict[str, Any]], names: Iterable[str]
) -> list[dict[str, Any]]:
    """Add every kit among *names* the window never named, with zeros.

    So a kit no resolve offered shows up as ``offered: 0`` (never offered)
    instead of being missing.
    """
    seen = {row["kit"] for row in rows}
    return rows + [
        {"kit": n, "offered": 0, "fetched": 0, "fetched_unoffered": 0}
        for n in sorted(set(names) - seen)
    ]


def build_overview(
    window: str, granularity: str = local_store.DEFAULT_GRANULARITY
) -> dict[str, Any]:
    """Assemble the dashboard bundle for the requested time *window*.

    The effective window is capped to the store's retention. *granularity*
    (``1h``/``1d``) sets the bucket size of the time-series (tokens + catalog
    growth). When the local store is disabled/unavailable the event-derived
    series are empty, but the static structural-overlap matrix is still
    computed from the catalog. Kits are named as the request's caller
    addresses them, and only those the caller may see.
    """
    window_seconds = local_store._WINDOWS.get(
        window, local_store._WINDOWS[local_store.DEFAULT_WINDOW]
    )
    retention = local_store.retention_days()
    if retention:
        window_seconds = min(window_seconds, retention * 86_400)
    now = time.time()
    cutoff = now - window_seconds

    names = _visible_names()
    store = local_store.get_store()
    if store is not None:
        kit_selection = store.kit_selection(cutoff, names)
        selection_quality = store.selection_quality(cutoff)
        tokens_timeseries = store.tokens_timeseries(cutoff, granularity)
        resolve_health = store.resolve_health(cutoff)
        tool_latency = store.tool_latency(cutoff)
        co_occurrence = store.co_occurrence(cutoff, names)
        catalog_growth = store.catalog_growth(cutoff, granularity)
        followups = followup_tables.kit_followups(store, cutoff)
        context_use = followup_tables.context_use(
            store, cutoff, _visible_domains()
        )
    else:
        kit_selection = []
        selection_quality = _EMPTY_QUALITY
        tokens_timeseries = []
        resolve_health = _EMPTY_HEALTH
        tool_latency = []
        co_occurrence = {"kits": [], "cells": []}
        catalog_growth = {"catalog": [], "delivered": []}
        followups = followup_tables.empty_followups()
        context_use = followup_tables.empty_context_use()

    return {
        "meta": {
            "window": window,
            "granularity": granularity,
            "generated_at": now,
            "retention_days": retention,
            "store_enabled": store is not None,
            "otel_status": _otel_status(),
        },
        "kit_selection": _with_catalog_kits(kit_selection, names.values()),
        "selection_quality": selection_quality,
        "kit_followups": followups,
        "context_use": context_use,
        "tokens_timeseries": tokens_timeseries,
        "resolve_health": resolve_health,
        "tool_latency": tool_latency,
        "co_occurrence": co_occurrence,
        "structural_overlap": local_store.structural_overlap(shared_view()),
        "catalog_growth": catalog_growth,
    }


@router.get("/metrics/overview")
def metrics_overview(
    window: str = _WINDOW,
    granularity: str = _GRANULARITY,
) -> dict[str, Any]:
    """Return the aggregated metrics bundle for the Metrics dashboard."""
    if window not in local_store._WINDOWS:
        window = local_store.DEFAULT_WINDOW
    if granularity not in local_store._GRANULARITY_FORMATS:
        granularity = local_store.DEFAULT_GRANULARITY
    return build_overview(window, granularity)


@router.get("/kits/{name}/version-adoption")
def kit_version_adoption(
    name: str,
    window: str = _WINDOW,
    granularity: str = _GRANULARITY,
) -> dict[str, Any]:
    """Return per-bucket version-adoption for one kit (404 if not visible).

    Powers the per-kit chart on the kit detail page. Reads the isolated
    ``kit_version_uses`` telemetry, so it only reflects usage recorded
    since version pinning shipped (empty until data accrues).
    """
    return build_version_adoption(
        find_kit(name, shared_view()), window, granularity
    )


@router.get("/kits/layers/{layer_id}/{name}/version-adoption")
def kit_version_adoption_in_layer(
    layer_id: str,
    name: str,
    place: Annotated[KitPlace, Depends(readable_kit)],
    window: str = _WINDOW,
    granularity: str = _GRANULARITY,
) -> dict[str, Any]:
    """Return version-adoption for a kit addressed by its layer.

    Uses of a company-wide kit are recorded by name, whichever layer owns it
    at the time.
    """
    list_versions(*place)  # 404 when the layer does not hold the kit
    catalog = visible_catalog(shared_view())
    kit = catalog.find(f"{layer_id}/{name}") or find_kit(name, catalog)
    return build_version_adoption(kit, window, granularity)


def build_version_adoption(
    kit: VisibleKit, window: str, granularity: str
) -> dict[str, Any]:
    """Assemble the version-adoption chart of *kit*; an unknown *window* or
    *granularity* falls back to the default."""
    if window not in local_store._WINDOWS:
        window = local_store.DEFAULT_WINDOW
    if granularity not in local_store._GRANULARITY_FORMATS:
        granularity = local_store.DEFAULT_GRANULARITY

    window_seconds = local_store._WINDOWS[window]
    retention = local_store.retention_days()
    if retention:
        window_seconds = min(window_seconds, retention * 86_400)
    now = time.time()
    cutoff = now - window_seconds

    store = local_store.get_store()
    if store is not None:
        adoption = store.version_adoption(kit.key, cutoff, granularity)
    else:
        adoption = {
            "granularity": granularity,
            "versions": [],
            "buckets": [],
        }

    return {
        "meta": {
            "kit": kit.address,
            "window": window,
            "granularity": granularity,
            "generated_at": now,
            "retention_days": retention,
            "store_enabled": store is not None,
            "available_versions": list(kit.versions),
        },
        **adoption,
    }
