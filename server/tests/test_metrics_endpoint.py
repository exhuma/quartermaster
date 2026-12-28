"""
Tests for who may read the Prometheus ``/metrics`` endpoint.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings


@pytest.fixture()
def start(
    tmp_path: Path, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., TestClient]]:
    """``start(**settings)`` returns a client of a server with metrics."""

    def _start(**settings: str) -> TestClient:
        for key, value in {
            "OIDC_ISSUER": provider.keycloak,
            "OIDC_AUDIENCE": "quartermaster",
            "KITS_ROOT": str(tmp_path),
            "WEBUI_DIST": "/nonexistent",
            "METRICS_PROMETHEUS_ENABLED": "true",
            **settings,
        }.items():
            monkeypatch.setenv(f"QM_{key}", value)
        get_settings.cache_clear()
        from app.main import create_app

        return TestClient(create_app())

    yield _start
    get_settings.cache_clear()


def test_metrics_take_an_agent_token_as_the_password(
    start: Callable[..., TestClient], provider: Any
) -> None:
    """Ensure Prometheus gets in with a token, and nobody without one."""
    client = start()
    token = client.post(
        "/auth/tokens",
        json={"name": "prometheus"},
        headers=provider.person(client),
    ).json()["token"]

    metrics = client.get("/metrics", auth=("any", token))
    assert metrics.status_code == 200
    assert "text/plain" in metrics.headers["content-type"]
    for login in (None, ("any", "agent_nope"), ("any", "")):
        refused = client.get("/metrics", auth=login)
        assert refused.status_code == 401
        assert refused.headers["WWW-Authenticate"].startswith("Basic ")


def test_metrics_are_open_when_the_operator_says_so(
    start: Callable[..., TestClient],
) -> None:
    """Ensure a scraper needs neither a token nor a registered User-Agent."""
    client = start(METRICS_ALLOW_ANONYMOUS="true")
    assert client.get("/metrics").status_code == 200
