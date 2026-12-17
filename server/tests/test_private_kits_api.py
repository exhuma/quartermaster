"""Integration tests for the owner-scoped ``/api/private-kits`` router."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.config import get_settings
from app.media_types import VENDOR_MEDIA_TYPE
from app.private_kits import private_root_for


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    for key, value in {
        "OIDC_ISSUER": "https://auth.example.com/realms/master",
        "OIDC_AUDIENCE": "quartermaster",
        "RESOURCE_BASE_URL": "https://x.example.com",
        "KITS_ROOT": str(tmp_path / "kits"),
        "PRIVATE_KITS_ROOT": str(tmp_path / "private"),
    }.items():
        monkeypatch.setenv(f"QM_{key}", value)
    (tmp_path / "kits").mkdir()
    get_settings.cache_clear()

    from app.main import _register_exception_handlers
    from app.routers import private_kits

    app = FastAPI()

    @app.middleware("http")
    async def _stamp_identity(request: Request, call_next):  # noqa: ANN001
        request.state.auth_sub = request.headers.get("X-Test-Sub", "")
        return await call_next(request)

    app.include_router(private_kits.router)
    _register_exception_handlers(app)
    yield TestClient(app, headers={"Accept": VENDOR_MEDIA_TYPE})
    get_settings.cache_clear()


def _payload(name: str = "my-notes") -> dict:
    return {
        "name": name,
        "applicability": {"always_select": False},
        "summary": "Private notes.",
        "sections": [
            {
                "file": "invariant.md",
                "title": "Invariants",
                "gloss": "Core rules",
                "always_load": True,
                "body": "# Invariants\n\nSecret.\n",
            }
        ],
    }


def _as(sub: str) -> dict[str, str]:
    return {"X-Test-Sub": sub}


def test_create_list_get_delete_own_private_kit(client: TestClient) -> None:
    created = client.post(
        "/api/private-kits", headers=_as("alice"), json=_payload()
    )
    assert created.status_code == 201, created.text
    assert created.headers["Location"] == "/api/private-kits/my-notes"

    listing = client.get("/api/private-kits", headers=_as("alice"))
    assert [k["name"] for k in listing.json()] == ["my-notes"]

    detail = client.get("/api/private-kits/my-notes", headers=_as("alice"))
    assert detail.status_code == 200
    assert detail.json()["latest_version"] == "v1"

    gone = client.delete("/api/private-kits/my-notes", headers=_as("alice"))
    assert gone.status_code == 204
    assert client.get("/api/private-kits", headers=_as("alice")).json() == []


def test_other_user_cannot_see_or_read_private_kit(client: TestClient) -> None:
    client.post("/api/private-kits", headers=_as("alice"), json=_payload())

    # Bob's listing is empty and a direct read 404s (existence not leaked).
    assert client.get("/api/private-kits", headers=_as("bob")).json() == []
    assert (
        client.get("/api/private-kits/my-notes", headers=_as("bob")).status_code
        == 404
    )


def test_owner_reads_a_section(client: TestClient) -> None:
    """Ensure only the owner can read a section of a private kit."""
    client.post("/api/private-kits", headers=_as("alice"), json=_payload())
    url = "/api/private-kits/my-notes/versions/v1/sections/invariant"

    section = client.get(url, headers=_as("alice"))
    assert section.status_code == 200
    assert "Secret." in section.json()["body"]
    assert client.get(url, headers=_as("bob")).status_code == 404


def test_owner_edits_sections_of_a_kit_tagged_with_a_private_domain(
    client: TestClient,
) -> None:
    """
    Ensure the owner can add and delete a section of a private kit tagged
    with a domain that only their own private domains.toml declares.
    """
    client.post("/api/private-kits", headers=_as("alice"), json=_payload())
    root = private_root_for("alice")
    (root / "domains.toml").write_text(
        '[domains.my-team]\ndescription = "What my team does."\n'
    )
    index = root / "my-notes" / "v1" / "instructions" / "index.toml"
    index.write_text(
        index.read_text().replace(
            'summary = "Private notes."',
            'summary = "Private notes."\ndomains = ["my-team"]',
        )
    )
    url = "/api/private-kits/my-notes/versions/v1/sections/extra"
    section = {"title": "Extra", "gloss": "More", "body": "# Extra\n"}

    added = client.put(url, headers=_as("alice"), json=section)
    deleted = client.delete(url, headers=_as("alice"))

    assert (added.status_code, deleted.status_code) == (200, 204)
    assert 'domains = ["my-team"]' in index.read_text()


def test_requires_authentication(client: TestClient) -> None:
    resp = client.get("/api/private-kits", headers=_as(""))
    assert resp.status_code == 401
