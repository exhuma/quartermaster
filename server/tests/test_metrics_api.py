"""
Tests for the in-app metrics API (``GET /api/metrics/overview``).

The router is mounted on a bare FastAPI app (no JWT/UA middleware) to isolate
the endpoint contract: vendor ``Accept`` negotiation and the overview bundle
shape. The aggregation itself is covered by ``test_metrics_local_store``; here
we assert the bundle is well-formed both with an initialised store and when the
store is disabled (empty series, but structural overlap still present).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import _register_exception_handlers
from app.media_types import VENDOR_MEDIA_TYPE
from app.observability import local_store
from app.routers import metrics as metrics_router
from tests.catalogs import Spaces, write_kit


@pytest.fixture()
def client(tmp_path: Path, spaces: Spaces) -> TestClient:
    local_store.reset_for_tests()
    store = local_store.LocalMetricsStore(
        tmp_path / "metrics.db", retention_days=7
    )
    store.init()
    local_store._store = store  # install as the process-wide store
    app = FastAPI()
    app.include_router(metrics_router.router)
    yield TestClient(app, headers={"Accept": VENDOR_MEDIA_TYPE})
    local_store.reset_for_tests()


_BUNDLE_KEYS = {
    "meta",
    "kit_selection",
    "selection_quality",
    "kit_followups",
    "context_use",
    "tokens_timeseries",
    "resolve_health",
    "tool_latency",
    "co_occurrence",
    "structural_overlap",
    "catalog_growth",
}


def test_overview_returns_vendor_bundle(client: TestClient) -> None:
    resp = client.get("/api/metrics/overview")
    assert resp.status_code == 200
    assert VENDOR_MEDIA_TYPE in resp.headers["content-type"]
    body = resp.json()
    assert _BUNDLE_KEYS.issubset(body.keys())
    assert body["meta"]["store_enabled"] is True
    assert body["meta"]["otel_status"] == "inert"  # no OTLP configured in tests


def test_overview_rejects_bare_json(client: TestClient) -> None:
    resp = client.get(
        "/api/metrics/overview", headers={"Accept": "application/json"}
    )
    assert resp.status_code == 406


def test_overview_reflects_offers_and_fetches(
    client: TestClient, spaces: Spaces
) -> None:
    """Ensure offers and fetches feed the selection figures."""
    _fake_kits(spaces, "kit-a", "kit-idle")
    store = local_store.get_store()
    store.record_resolve(
        resolve_id="r1",
        engine="hybrid",
        candidates=25,
        offers=[("crew/kit-a", 1, False)],
        response_tokens=640,
        needs_clarification=False,
    )
    store.record_fetch(
        kit="crew/kit-a",
        version="v1",
        via="get_kit",
        linked=True,
        resolve_id="r1",
        offered_rank=1,
    )
    body = client.get("/api/metrics/overview?window=24h").json()
    assert body["meta"]["window"] == "24h"
    rows = {r["kit"]: r for r in body["kit_selection"]}
    assert rows["kit-a"]["fetched"] == 1
    # A catalog kit no resolve offered is listed as never offered.
    assert rows["kit-idle"] == {
        "kit": "kit-idle",
        "name": "kit-idle",
        "space": "crew",
        "address": "kit-idle",
        "offered": 0,
        "fetched": 0,
        "fetched_unoffered": 0,
    }
    assert body["selection_quality"]["recall_proxy"] == 1.0
    assert body["tokens_timeseries"][0]["mean_tokens"] == 640


def test_unknown_window_falls_back_to_default(client: TestClient) -> None:
    resp = client.get("/api/metrics/overview?window=bogus")
    assert resp.status_code == 200
    assert resp.json()["meta"]["window"] == local_store.DEFAULT_WINDOW


def test_granularity_reflected_in_meta(client: TestClient) -> None:
    resp = client.get("/api/metrics/overview?window=24h&granularity=1h")
    assert resp.status_code == 200
    assert resp.json()["meta"]["granularity"] == "1h"


def test_unknown_granularity_falls_back_to_default(client: TestClient) -> None:
    resp = client.get("/api/metrics/overview?granularity=bogus")
    assert resp.status_code == 200
    assert resp.json()["meta"]["granularity"] == local_store.DEFAULT_GRANULARITY


def test_overview_without_store_still_serves(spaces: Spaces) -> None:
    """Ensure what does not come from events is there without a store."""
    _fake_kits(spaces, "kit-a", "kit-b")
    local_store.reset_for_tests()
    app = FastAPI()
    app.include_router(metrics_router.router)
    http = TestClient(app, headers={"Accept": VENDOR_MEDIA_TYPE})
    body = http.get("/api/metrics/overview").json()
    assert body["meta"]["store_enabled"] is False
    assert {r["kit"]: r["offered"] for r in body["kit_selection"]} == {
        "kit-a": 0,
        "kit-b": 0,
    }
    assert body["selection_quality"]["linked"] == 0
    assert body["structural_overlap"]["kits"] == ["kit-a", "kit-b"]


# ---------------------------------------------------------------------------
# Per-kit version-adoption route
# ---------------------------------------------------------------------------


def _fake_kits(spaces: Spaces, *names: str) -> None:
    for name in names or ("kit-alpha",):
        write_kit(spaces.folder(), name, versions=("v1", "v2"))
    spaces.sync()


def test_version_adoption_returns_vendor_series(
    client: TestClient, spaces: Spaces
) -> None:
    _fake_kits(spaces)
    store = local_store.get_store()
    store.record_kit_version_use(kit="crew/kit-alpha", version="v1")
    store.record_kit_version_use(kit="crew/kit-alpha", version="v2")
    store.record_kit_version_use(kit="crew/kit-alpha", version="v2")

    resp = client.get("/api/kits/kit-alpha/version-adoption")
    assert resp.status_code == 200
    assert VENDOR_MEDIA_TYPE in resp.headers["content-type"]
    body = resp.json()
    assert body["meta"]["kit"] == "kit-alpha"
    assert body["meta"]["available_versions"] == ["v1", "v2"]
    assert body["versions"] == ["v1", "v2"]
    assert len(body["buckets"]) == 1
    assert body["buckets"][0]["counts"] == {"v1": 1, "v2": 2}


def test_version_adoption_unknown_kit_404(
    client: TestClient, spaces: Spaces
) -> None:
    _fake_kits(spaces)
    _register_exception_handlers(client.app)
    resp = client.get("/api/kits/ghost/version-adoption")
    assert resp.status_code == 404


def test_version_adoption_rejects_bare_json(
    client: TestClient, spaces: Spaces
) -> None:
    _fake_kits(spaces)
    resp = client.get(
        "/api/kits/kit-alpha/version-adoption",
        headers={"Accept": "application/json"},
    )
    assert resp.status_code == 406
