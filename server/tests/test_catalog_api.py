"""Tests for reading kits and prompts over the REST API."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import _register_exception_handlers
from app.media_types import VENDOR_MEDIA_TYPE
from app.routers import kits_admin, prompts_admin, search
from tests.catalogs import Spaces, write_kit, write_prompt


@pytest.fixture()
def client(spaces: Spaces) -> TestClient:
    """The routes alone, asked by the reader of a space with a kit that works
    and one that does not."""
    folder = spaces.folder()
    kit = write_kit(folder, "tone", "answer letters", ("v1", "v2"))
    (kit / "applicability.json").write_text('{"requires_tools": ["mail"]}')
    broken = write_kit(folder, "broken")
    (broken / "v1" / "instructions" / "rules.md").unlink()
    write_prompt(folder, "notes", "Take notes.")
    (folder / "prompts" / "bad.md").write_text("---\nauthor: x\n---\n")
    (folder / "catalog.toml").write_text('mandatory = ["tone"]')
    spaces.sync()
    app = FastAPI()
    for module in (kits_admin, prompts_admin, search):
        app.include_router(module.router)
    _register_exception_handlers(app)
    return TestClient(app, headers={"Accept": VENDOR_MEDIA_TYPE})


def test_kits(client: TestClient) -> None:
    """Ensure the pages about kits get all they show."""
    tone = {
        "name": "tone",
        "space": "crew",
        "address": "tone",
        "description": "How to answer letters, v2.",
        "versions": ["v1", "v2"],
        "latest_version": "v2",
        "mandatory": True,
        "subscriptions": [],
        "error": None,
    }
    broken, listed = client.get("/api/kits").json()
    assert listed == tone
    assert broken["name"] == "broken" and "rules.md" in broken["error"]

    url = "/api/kits/tone"
    assert client.get(url).json() == {
        **tone,
        "applicability": {"requires_tools": ["mail"]},
    }
    major = f"{url}/versions/v1"
    outline = client.get(f"{major}/outline?space=crew").json()
    assert [s["id"] for s in outline["sections"]] == ["rules", "more"]
    section = client.get(f"{major}/sections/more").json()
    assert section["title"] == "More: answer letters"
    assert section["body"] == "## More\n\nSometimes answer letters.\n"
    changelog = client.get(f"{url}/changelog").json()["changelog"]
    assert changelog.startswith("# Changelog")
    compared = client.get(f"{url}/compare?from=v1&to=v2").json()
    assert [c["version"] for c in compared["changes"]] == ["v2"]


def test_a_comparison_needs_a_changelog(
    spaces: Spaces, client: TestClient
) -> None:
    """Ensure a kit without a changelog is told apart from one without
    changes, and is no failure of the server."""
    (write_kit(spaces.folder(), "tone") / "CHANGELOG.md").unlink()
    spaces.sync()
    answer = client.get("/api/kits/tone/compare?from=v1&to=v2")
    assert answer.status_code == 404
    assert "CHANGELOG.md" in answer.json()["detail"]


def test_a_broken_kit_has_a_page_that_says_why(client: TestClient) -> None:
    """Ensure its manager finds out more than that it is missing."""
    detail = client.get("/api/kits/broken")
    assert detail.status_code == 200 and detail.json()["error"]
    outline = client.get("/api/kits/broken/versions/v1/outline")
    assert outline.status_code == 409
    assert "rules.md" in outline.json()["detail"]


def test_prompts(client: TestClient) -> None:
    """Ensure the list has broken prompts too, and only one of them opens."""
    bad, notes = client.get("/api/prompts").json()
    assert (bad["name"], notes["name"]) == ("bad", "notes")
    assert "author" in bad["error"]
    assert client.get("/api/prompts/notes?space=crew").json() == {
        "name": "notes",
        "space": "crew",
        "address": "notes",
        "title": "Notes",
        "description": "Take notes.",
        "error": None,
        "body": "\nTake notes.\n",
    }
    assert client.get("/api/prompts/bad").status_code == 422


@pytest.mark.parametrize(
    "path",
    [
        "/kits/nope",
        "/kits/tone?space=nope",
        "/kits/tone/versions/v9/outline",
        "/kits/tone/versions/v1/sections/nope",
        "/prompts/nope",
        "/prompts/notes?space=nope",
    ],
)
def test_what_is_missing_is_404(client: TestClient, path: str) -> None:
    """Ensure a missing part of an address never gives another answer."""
    assert client.get(f"/api{path}").status_code == 404


def test_kits_are_suggested_for_a_task(client: TestClient) -> None:
    """Ensure the web UI can show what an agent would get."""
    found = client.get("/api/kit-suggestions", params={"task": "a letter"})
    [kit] = found.json()["kits"]
    assert (kit["name"], kit["space"]) == ("tone", "crew")
    assert client.get("/api/kit-suggestions?task=").status_code == 422


@pytest.mark.parametrize("accept", ["application/json", "*/*"])
def test_only_the_vendor_media_type(client: TestClient, accept: str) -> None:
    """Ensure a client that did not read the contract is told so."""
    refused = client.get("/api/kits", headers={"Accept": accept})
    assert refused.status_code == 406
    assert "vnd.instructions" in json.dumps(refused.json())
    assert client.get("/api/kits").headers["content-type"] == VENDOR_MEDIA_TYPE
