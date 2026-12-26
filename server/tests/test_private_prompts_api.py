"""Integration tests for the owner-scoped ``/api/private-prompts`` router."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.main import _register_exception_handlers
from app.media_types import VENDOR_MEDIA_TYPE
from app.private_prompts import private_root_for


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    settings = SimpleNamespace(
        effective_prompt_layers=[],
        private_prompts_root=tmp_path / "private-prompts",
    )
    monkeypatch.setattr("app.prompt_catalog.get_settings", lambda: settings)
    monkeypatch.setattr("app.private_prompts.get_settings", lambda: settings)

    from app.routers import private_prompts

    app = FastAPI()

    @app.middleware("http")
    async def _stamp_identity(request: Request, call_next):  # noqa: ANN001
        request.state.auth_sub = request.headers.get("X-Test-Sub", "")
        return await call_next(request)

    app.include_router(private_prompts.router)
    _register_exception_handlers(app)
    yield TestClient(app, headers={"Accept": VENDOR_MEDIA_TYPE})


def _add_prompt(sub: str, name: str = "my-notes") -> None:
    """Put a private prompt of *sub* on disk."""
    root = private_root_for(sub)
    root.mkdir(parents=True)
    (root / f"{name}.md").write_text(
        "---\ntitle: My Notes\n---\nSecret instructions."
    )


def _as(sub: str) -> dict[str, str]:
    return {"X-Test-Sub": sub}


def test_owner_lists_and_gets_own_private_prompt(client: TestClient) -> None:
    _add_prompt("alice")

    listing = client.get("/api/private-prompts", headers=_as("alice"))
    assert [p["name"] for p in listing.json()] == ["my-notes"]

    detail = client.get("/api/private-prompts/my-notes", headers=_as("alice"))
    assert detail.status_code == 200
    assert detail.json()["body"] == "Secret instructions."


def test_other_user_cannot_see_or_read_private_prompt(
    client: TestClient,
) -> None:
    _add_prompt("alice")

    # Bob's listing is empty and a direct read 404s (existence not leaked).
    assert client.get("/api/private-prompts", headers=_as("bob")).json() == []
    assert (
        client.get(
            "/api/private-prompts/my-notes", headers=_as("bob")
        ).status_code
        == 404
    )


def test_requires_authentication(client: TestClient) -> None:
    resp = client.get("/api/private-prompts", headers=_as(""))
    assert resp.status_code == 401
