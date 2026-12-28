"""Tests for what a caller may do with the roles of their token.

They run the whole application against a local identity provider.
"""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

from app.authz import may_edit_layer
from app.config import KitLayerConfig, get_settings
from app.media_types import VENDOR_MEDIA_TYPE
from tests.callers import ADMIN, EDITOR, reset_identity, set_identity
from tests.team_catalogs import signed_in, write_kit

# These change nothing. Any other route that is no GET needs a person.
OPEN_TO_AGENTS = (
    "/api/kit-suggestions",  # a preview; POST only carries a private body
    "/api/eval/resolution",
)
OPEN_TO_PEOPLE = (
    "/api/teams",  # a team's editors, see test_team_api
    "/api/clients",
    "/api/spaces",  # the managers of a space, see test_spaces
    "/api/invitation-previews",
    "/api/memberships",
)
ONLY_FOR_ADMINS = (
    "/api/company-catalog",
    "/api/unmanaged-spaces",
    "/api/shared-runners",
)


@pytest.fixture()
def client(full_app: FastAPI) -> TestClient:
    return TestClient(
        full_app,
        headers={"User-Agent": "Mozilla/5.0", "Accept": VENDOR_MEDIA_TYPE},
    )


def _agent(provider: Any, *roles: str) -> dict[str, str]:
    token = provider.keycloak_token(realm_access={"roles": list(roles)})
    return {"Authorization": f"Bearer {token}"}


def _person(client: TestClient, provider: Any, *roles: str) -> dict[str, str]:
    return provider.person(client, realm_access={"roles": list(roles)})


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
    """Ensure the web UI learns the caller and which rights they hold, and
    that their agents hold none of them."""
    person = _person(client, provider, *roles)
    body = client.get("/api/me", headers=person).json()
    assert body.pop("sub")
    assert body == {
        "label": "ada",
        "admin": admin,
        "editor": editor,
        "may_create_spaces": True,
    }

    agent = client.get("/api/me", headers=_agent(provider, *roles)).json()
    rights = (agent["admin"], agent["editor"], agent["may_create_spaces"])
    assert rights == (False, False, False)


def test_agents_manage_nothing_and_editors_only_their_teams(
    full_app: FastAPI, client: TestClient, provider: Any
) -> None:
    """Ensure each route that changes something refuses an admin's agent, and
    an editor where it is for admins."""
    agent = _agent(provider, ADMIN, EDITOR)
    editor = _person(client, provider, EDITOR)
    admin = _person(client, provider, ADMIN)
    routes = [
        (method, re.sub(r"\{[\w:]+\}", "x", route.path))
        for route in iter_route_contexts(full_app.routes)
        if isinstance(route.original_route, APIRoute)
        and route.path.startswith("/api/")
        and route.path not in OPEN_TO_AGENTS
        for method in route.methods - {"GET", "HEAD"}
    ]
    routes.append(("GET", "/auth/tokens"))
    assert len(routes) >= 11
    for method, path in routes:
        refused = client.request(method, path, headers=agent)
        # A team that does not exist, or that they are not in.
        hidden = path.startswith("/api/teams/")
        assert refused.status_code == (404 if hidden else 403), (method, path)
    for_admins = [r for r in routes if r[1].startswith(ONLY_FOR_ADMINS)]
    assert for_admins == [
        r
        for r in routes
        if r[1].startswith("/api/") and not r[1].startswith(OPEN_TO_PEOPLE)
    ]
    for method, path in for_admins:
        denied = client.request(method, path, headers=editor)
        assert denied.status_code == 403, (method, path)
        assert ADMIN in denied.json()["detail"]
        allowed = client.request(method, path, headers=admin)
        assert allowed.status_code != 403, (method, path)


def test_a_person_lets_a_script_in(
    full_app: FastAPI, client: TestClient, provider: Any
) -> None:
    """Ensure a User-Agent that a person registers is let in from then on."""
    script = {**_agent(provider), "User-Agent": "script/1"}
    refused = client.post(
        "/api/clients", headers=script, json={"user_agent": "script/1"}
    )
    assert refused.status_code == 403
    client.post(
        "/api/clients",
        headers=_person(client, provider),
        json={"user_agent": "script/1"},
    ).raise_for_status()
    assert client.get("/api/me", headers=script).status_code == 200


def test_no_route_changes_kits_or_prompts(full_app: FastAPI) -> None:
    """Ensure the API only reads kits and prompts, private ones included."""
    catalogs = ("/api/kits", "/api/prompts", "/api/private-")
    methods = {
        route.path: route.methods - {"GET", "HEAD"}
        for route in iter_route_contexts(full_app.routes)
        if isinstance(route.original_route, APIRoute)
        and route.path.startswith(catalogs)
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
    with signed_in(*roles):
        assert may_edit_layer(layer) is allowed


def test_an_agent_of_a_team_editor_may_not_edit() -> None:
    """Ensure the roles of the owner are not enough for an agent."""
    layer = KitLayerConfig(name="x", path=Path("/x"), role="design")
    token = set_identity("a", roles={EDITOR, "design"}, in_person=False)
    try:
        assert may_edit_layer(layer) is False
    finally:
        reset_identity(token)


@pytest.fixture()
def authless(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[TestClient]:
    monkeypatch.setenv("QM_AUTH_DISABLED", "true")
    monkeypatch.setenv("QM_KITS_ROOT", str(tmp_path))
    monkeypatch.setenv("QM_WEBUI_DIST", "/nonexistent")
    get_settings.cache_clear()
    from app.main import create_app

    yield TestClient(
        create_app(),
        base_url="http://localhost:8000",
        headers={"Accept": VENDOR_MEDIA_TYPE},
    )
    get_settings.cache_clear()


def test_everybody_has_all_rights_on_a_server_without_sign_in(
    authless: TestClient, tmp_path: Path
) -> None:
    """Ensure the web UI may change the rules, and agents still may not."""
    write_kit(tmp_path, "tone", "answer letters")
    me = authless.get("/api/me").json()
    assert (me["admin"], me["editor"]) == (True, True)
    url = "/api/company-catalog/mandatory/tone"
    assert authless.put(url).status_code == 403
    browser = {"X-CSRF-Protection": "1"}
    assert authless.put(url, headers=browser).status_code == 201


def test_a_server_without_sign_in_answers_only_under_its_own_names(
    authless: TestClient,
) -> None:
    """Ensure a website cannot reach it by pointing a name at this machine."""
    refused = authless.get("/api/me", headers={"Host": "evil.example"})
    assert refused.status_code == 403
