"""Integration tests for the merged-view ``/api/prompts`` router."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import KitLayerConfig
from app.main import _register_exception_handlers
from app.media_types import VENDOR_MEDIA_TYPE
from app.routers import prompts_admin


@pytest.fixture()
def prompts_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "prompts"
    root.mkdir()
    layers = [KitLayerConfig(name="default", path=root, readonly=False)]
    settings = SimpleNamespace(
        effective_prompt_layers=layers,
        private_prompts_root=tmp_path / "private-prompts",
    )
    monkeypatch.setattr("app.prompt_catalog.get_settings", lambda: settings)
    return root


@pytest.fixture()
def client(prompts_root: Path) -> TestClient:
    app = FastAPI()
    app.include_router(prompts_admin.router)
    _register_exception_handlers(app)
    return TestClient(app, headers={"Accept": VENDOR_MEDIA_TYPE})


def test_list_and_get(client: TestClient, prompts_root: Path) -> None:
    (prompts_root / "my-prompt.md").write_text(
        "---\ntitle: My Prompt\ndescription: A prompt.\n---\nDo the thing."
    )

    listing = client.get("/api/prompts").json()
    assert [p["name"] for p in listing] == ["my-prompt"]
    assert listing[0]["title"] == "My Prompt"

    assert client.get("/api/prompts/my-prompt").json() == {
        "name": "my-prompt",
        "title": "My Prompt",
        "description": "A prompt.",
        "body": "Do the thing.",
        "source_layer": "default",
    }


def test_a_malformed_prompt_is_422(
    client: TestClient, prompts_root: Path
) -> None:
    (prompts_root / "broken.md").write_text("---\nBody without a title.")
    assert client.get("/api/prompts/broken").status_code == 422


def test_get_unknown_prompt_is_404(client: TestClient) -> None:
    assert client.get("/api/prompts/nope").status_code == 404
