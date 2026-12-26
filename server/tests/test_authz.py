"""Tests for what a caller may do with the roles of their token.

They run the whole application against a local identity provider.
"""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.authz import may_edit_layer
from app.config import KitLayerConfig, get_settings
from app.media_types import VENDOR_MEDIA_TYPE
from tests.team_catalogs import write_kit

ADMIN = "ai-skill-admin"
EDITOR = "ai-skill-editor"

# Every caller may change these: what they own, or what only tells the server
# about their client. Any other route that changes something is for admins.
OPEN_TO_ALL = (
    "/api/teams",  # a team's editors, see test_team_api
    "/api/kit-suggestions",  # a preview; POST only carries a private body
    "/api/app-tokens",
    "/api/clients",
    "/api/eval/",
)


@pytest.fixture()
def client(full_app: FastAPI) -> TestClient:
    return TestClient(
        full_app,
        headers={"User-Agent": "Mozilla/5.0", "Accept": VENDOR_MEDIA_TYPE},
    )


def _as(provider: Any, *roles: str) -> dict[str, str]:
    token = provider.keycloak_token(realm_access={"roles": list(roles)})
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize(
    ("roles", "admin", "editor"),
    [
        pytest.param([], False, False, id="no roles"),
        pytest.param(["ai-skill", "admin"], False, False, id="other roles"),
        pytest.param([ADMIN], True, False, id="admin"),
        pytest.param([EDITOR], False, True, id="editor"),
    ],
)
def test_me_reports_the_rights_of_the_token(
    client: TestClient,
    provider: Any,
    roles: list[str],
    admin: bool,
    editor: bool,
) -> None:
    """Ensure the web UI learns the caller and which rights they hold."""
    body = client.get("/api/me", headers=_as(provider, *roles)).json()
    assert body == {
        "sub": "5f0d2f0e-9c3f-4f5e-8f43-0c6b0f2f9a11",
        "label": "ada",
        "admin": admin,
        "editor": editor,
    }


def test_only_admins_reach_routes_that_change_shared_things(
    full_app: FastAPI, client: TestClient, provider: Any
) -> None:
    """Ensure editors get 403 where admins do, on each such route."""
    editor, admin = _as(provider, EDITOR), _as(provider, ADMIN)
    routes = [
        (method, re.sub(r"\{[\w:]+\}", "x", route.path))
        for route in full_app.routes
        if isinstance(route, APIRoute)
        and route.path.startswith("/api/")
        and not route.path.startswith(OPEN_TO_ALL)
        for method in route.methods - {"GET", "HEAD"}
    ]
    assert len(routes) >= 3
    routes.append(("GET", "/api/admin/app-tokens"))
    for method, path in routes:
        denied = client.request(method, path, headers=editor)
        assert denied.status_code == 403, (method, path)
        assert ADMIN in denied.json()["detail"]
        allowed = client.request(method, path, headers=admin)
        assert allowed.status_code != 403, (method, path)


def test_no_route_changes_kits_or_prompts(full_app: FastAPI) -> None:
    """Ensure the API only reads kits and prompts, private ones included."""
    catalogs = ("/api/kits", "/api/prompts", "/api/private-")
    methods = {
        route.path: route.methods - {"GET", "HEAD"}
        for route in full_app.routes
        if isinstance(route, APIRoute) and route.path.startswith(catalogs)
    }
    assert {"/api/kits/{name}", "/api/private-prompts/{name}"} <= set(methods)
    assert not any(methods.values()), methods


@pytest.mark.parametrize(
    ("role", "roles", "allowed"),
    [
        pytest.param(None, {ADMIN}, True, id="company-wide, admin"),
        pytest.param(None, {EDITOR}, False, id="company-wide, editor"),
        pytest.param("design", {EDITOR, "design"}, True, id="team editor"),
        pytest.param("design", {"design"}, False, id="team member"),
        pytest.param("design", {EDITOR, "events"}, False, id="other team"),
        pytest.param("design", {ADMIN}, False, id="admin outside the team"),
    ],
)
def test_who_may_edit_a_layer(
    role: str | None, roles: set[str], allowed: bool
) -> None:
    """Ensure admins edit company-wide layers and team editors their team's."""
    layer = KitLayerConfig(name="x", path=Path("/x"), role=role)
    assert may_edit_layer(roles, layer) is allowed


@pytest.fixture()
def authless(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[TestClient]:
    monkeypatch.setenv("QM_AUTH_DISABLED", "true")
    monkeypatch.setenv("QM_KITS_ROOT", str(tmp_path))
    monkeypatch.setenv("QM_WEBUI_DIST", "/nonexistent")
    get_settings.cache_clear()
    from app.main import create_app

    yield TestClient(create_app(), headers={"Accept": VENDOR_MEDIA_TYPE})
    get_settings.cache_clear()


def test_local_operator_of_an_authless_server_may_edit(
    authless: TestClient, tmp_path: Path
) -> None:
    """Ensure the rules are writable over REST and the files over WebDAV."""
    write_kit(tmp_path, "tone", "answer letters")
    me = authless.get("/api/me").json()
    assert (me["admin"], me["editor"]) == (True, True)
    mandatory = authless.put("/api/company-catalog/mandatory/tone")
    assert mandatory.status_code == 201
    assert authless.put("/dav/note.md", content="hi").status_code == 201
    assert (tmp_path / "note.md").read_text() == "hi"
