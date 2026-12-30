"""
Tests for serving the built SPA.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import webui


def test_no_build_is_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QM_WEBUI_DIST", "/nonexistent/dist")
    app = FastAPI()
    webui.mount_webui(app)
    # No SPA routes were added.
    assert TestClient(app).get("/").status_code == 404


@pytest.fixture()
def spa_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>app</title>")
    (dist / "assets" / "app.js").write_text("console.log('hi')")
    monkeypatch.setenv("QM_WEBUI_DIST", str(dist))
    app = FastAPI()

    @app.get("/api/kits")
    def kits() -> dict:
        return {"ok": True}

    webui.mount_webui(app)
    return TestClient(app)


def test_serves_index_at_root(spa_app: TestClient) -> None:
    resp = spa_app.get("/")
    assert resp.status_code == 200
    assert "<title>app</title>" in resp.text


def test_spa_fallback_serves_index(spa_app: TestClient) -> None:
    # A client-side route refresh returns the shell.
    resp = spa_app.get("/integration")
    assert resp.status_code == 200
    assert "<title>app</title>" in resp.text


def test_assets_served(spa_app: TestClient) -> None:
    resp = spa_app.get("/assets/app.js")
    assert resp.status_code == 200
    assert "console.log" in resp.text


@pytest.mark.parametrize("path", ["/api/none", "/auth/none", "/kits/none"])
def test_unknown_server_path_is_404_not_shell(
    spa_app: TestClient, path: str
) -> None:
    """Ensure the fallback does not answer for the server's own paths."""
    resp = spa_app.get(path)
    assert resp.status_code == 404
    assert "<title>" not in resp.text


def test_real_api_route_still_works(spa_app: TestClient) -> None:
    assert spa_app.get("/api/kits").json() == {"ok": True}
