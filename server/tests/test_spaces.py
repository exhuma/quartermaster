"""Spaces over HTTP: who may see, manage, join and rescue them.

The library ``purveyor`` has its own tests for the rules inside a space. These
run the whole application, to check what each kind of caller gets.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session
from turnstile.models import Account

from app.config import get_settings
from app.database import get_engine
from tests.callers import ADMIN
from tests.space_people import Person

READ, MANAGE = ["read"], ["manage"]
BOTH = ["manage", "read"]
NO_ID = "00000000-0000-0000-0000-000000000000"


def _leave_for(days: int, user: Person) -> None:
    """Make *user* somebody who last signed in *days* ago."""
    engine = get_engine(get_settings().database_path)
    with Session(engine) as session, session.begin():
        session.execute(
            update(Account)
            .where(Account.id == user.id)
            .values(last_seen_at=datetime.now(UTC) - timedelta(days=days))
        )


# ---------------------------------------------------------------------------
# Who sees a space
# ---------------------------------------------------------------------------


def test_a_hidden_space_answers_like_a_missing_one(
    full_app: FastAPI, person: Callable[..., Person]
) -> None:
    """Ensure no route tells an outsider, not even an admin, that a space
    exists; a new route has to pass as well."""
    ada, root = person("ada"), person("root", ADMIN)
    ada.create_space("hidden")
    body = {
        "name": "x",
        "description": "",
        "accepts_shared_runners": True,
        "permissions": READ,
        "user_id": root.id,
        "adapter": "folder",
        "settings": {"folder": "x"},
        "order": [],
        "everything": True,
    }
    routes = [
        (method, re.sub(r"\{\w+_id\}", NO_ID, route.path), route)
        for route in iter_route_contexts(full_app.routes)
        if isinstance(route.original_route, APIRoute)
        and "{space}" in route.path
        for method in route.methods - {"HEAD"}
    ]
    assert len(routes) >= 20
    for method, path, route in routes:
        fields = (
            route.body_field.field_info.annotation if route.body_field else None
        )
        sent = (
            {k: v for k, v in body.items() if k in fields.model_fields}
            if fields
            else None
        )
        answers = [
            root.send(
                method,
                path.removeprefix("/api").replace("{space}", slug),
                params={"role": "x"},
                json=sent,
            )
            for slug in ("hidden", "missing")
        ]
        hidden, missing = [
            (a.status_code, a.text.replace("missing", "hidden"))
            for a in answers
        ]
        assert hidden == missing, (method, path)
        expected = 204 if method == "DELETE" else 404
        assert hidden[0] == expected, (method, path, hidden)
    assert ada.permissions("hidden") == BOTH


def test_an_agent_reads_a_space_and_manages_nothing(
    person: Callable[..., Person],
) -> None:
    """Ensure the agent of an admin who manages a space sees who is in it,
    but neither links, invitations nor any right to create one."""
    root = person("root", ADMIN)
    root.create_space("ops")
    agent = root.agent()

    assert agent.permissions("ops") == BOTH
    assert len(agent.get("/spaces/ops/members").json()) == 1
    for path in ("roles", "invitations"):
        assert agent.get(f"/spaces/ops/{path}").status_code == 403
    assert agent.post("/spaces", {"slug": "a", "name": "A"}).status_code == 403


def test_creating_spaces_can_be_limited_to_roles(
    full_app: FastAPI, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure QM_SPACE_CREATOR_ROLES stops everybody else, admins too, and
    the web UI knows."""
    monkeypatch.setenv("QM_SPACE_CREATOR_ROLES", "architect, lead")
    get_settings.cache_clear()
    root = Person(full_app, provider, "root", ADMIN)
    refused = root.post("/spaces", {"slug": "a", "name": "A"})
    lead = Person(full_app, provider, "lead", "lead")
    lead.create_space("a")

    assert refused.status_code == 403
    assert root.get("/me").json()["may_create_spaces"] is False
    assert lead.get("/me").json()["may_create_spaces"] is True


def test_the_operator_limits_the_spaces_of_a_person(
    full_app: FastAPI, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure QM_SPACES_PER_PERSON counts, and the refusal says why."""
    monkeypatch.setenv("QM_SPACES_PER_PERSON", "1")
    get_settings.cache_clear()
    ada = Person(full_app, provider, "ada")
    ada.create_space("a")
    refused = ada.post("/spaces", {"slug": "b", "name": "B"})

    assert refused.status_code == 403
    assert "1 space" in refused.text


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------


def test_an_invitation_shows_what_it_offers_and_works_once(
    person: Callable[..., Person],
) -> None:
    """Ensure looking changes nothing, accepting gives exactly what was
    offered, and nobody can use the link again."""
    ada, bob, eve = person("ada"), person("bob"), person("eve")
    ada.create_space("tools")
    path = "/spaces/tools/invitations"
    invited = ada.post(path, {"permissions": READ, "note": "Bob"}).json()
    token = {"token": invited["token"]}

    seen = bob.post("/invitation-previews", token).json()
    assert (seen["slug"], seen["permissions"]) == ("tools", READ)
    assert bob.permissions("tools") is None
    accepted = bob.post("/memberships", token)
    assert accepted.headers["Location"] == "/api/spaces/tools"
    assert bob.permissions("tools") == READ
    assert ada.get(path).json() == []
    assert eve.post("/invitation-previews", token).status_code == 404
    assert eve.post("/memberships", token).status_code == 404
    # A reader neither manages the space nor sees its links.
    assert bob.get("/spaces/tools/roles").status_code == 403
    assert bob.post(path, {"permissions": READ}).status_code == 403


def test_a_withdrawn_invitation_does_not_work(
    person: Callable[..., Person],
) -> None:
    """Ensure nobody joins with a link that was withdrawn."""
    ada, bob = person("ada"), person("bob")
    ada.create_space("tools")
    path = "/spaces/tools/invitations"
    invited = ada.post(path, {"permissions": READ}).json()
    assert invited["token"] not in ada.get(path).text
    assert ada.delete(f"{path}/{invited['id']}").status_code == 204

    refused = bob.post("/memberships", {"token": invited["token"]})
    assert refused.status_code == 404
    assert set(refused.json()) == {"detail"}


def test_the_last_manager_cannot_leave(person: Callable[..., Person]) -> None:
    """Ensure a space keeps a manager, and people can leave otherwise."""
    ada, bob = person("ada"), person("bob")
    ada.create_space("tools")
    bob.join(ada, "tools", "read")
    members = "/spaces/tools/members"

    assert ada.delete(f"{members}/{ada.id}").status_code == 409
    assert ada.permissions("tools") == BOTH
    raised = ada.put(f"{members}/{bob.id}", {"permissions": MANAGE})
    assert raised.json()["permissions"] == MANAGE
    assert ada.delete(f"{members}/{ada.id}").status_code == 204
    assert ada.permissions("tools") is None


def test_only_the_person_agrees_to_get_the_kits(
    person: Callable[..., Person],
) -> None:
    """Ensure a manager gives ``read`` to nobody but themselves."""
    ada, bob = person("ada"), person("bob")
    ada.create_space("tools")
    bob.join(ada, "tools", "manage")
    member = "/spaces/tools/members/{}".format

    refused = ada.put(member(bob.id), {"permissions": BOTH})
    assert refused.status_code == 409
    assert "invitation" in refused.json()["detail"]
    assert bob.permissions("tools") == MANAGE

    assert bob.put(member(bob.id), {"permissions": BOTH}).status_code == 200
    # They have it now, so it may stay, and others may take it away.
    for permissions in (READ, BOTH, MANAGE):
        changed = ada.put(member(bob.id), {"permissions": permissions})
        assert changed.json()["permissions"] == permissions

    bob.join(ada, "tools", "read")
    assert bob.permissions("tools") == BOTH


# ---------------------------------------------------------------------------
# Linked roles: they put kits into the agents of people who never agreed
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("roles", "permissions", "in_person", "status"),
    [
        pytest.param([], BOTH, True, 403, id="a manager who is no admin"),
        pytest.param([ADMIN], READ, True, 403, id="an admin who only reads"),
        pytest.param([ADMIN], None, True, 404, id="an admin outside"),
        pytest.param([], None, True, 404, id="an outsider"),
        pytest.param([ADMIN], BOTH, False, 403, id="the agent of both"),
    ],
)
def test_only_an_admin_who_manages_the_space_links_roles(
    person: Callable[..., Person],
    roles: list[str],
    permissions: list[str] | None,
    in_person: bool,
    status: int,
) -> None:
    """Ensure neither right alone adds, changes or removes a link."""
    root = person("root", ADMIN)
    root.create_space("tools")
    link = "/spaces/tools/roles?role=/team/a"
    assert root.put(link, {"permissions": READ}).status_code == 201
    other = person("other", *roles)
    if permissions:
        other.join(root, "tools", *permissions)
    caller = other if in_person else other.agent()

    new = caller.put("/spaces/tools/roles?role=b", {"permissions": READ})
    changed = caller.put(link, {"permissions": MANAGE})
    removed = caller.delete(link)

    assert (new.status_code, changed.status_code) == (status, status)
    assert removed.status_code == (204 if status == 404 else status)
    links = root.get("/spaces/tools/roles").json()
    assert links == [{"role": "/team/a", "permissions": READ}]


def test_a_linked_role_lets_everybody_with_it_in(
    person: Callable[..., Person],
) -> None:
    """Ensure a link gives its permissions until an admin removes it, and
    every manager of the space sees it."""
    root, ada, bob = person("root", ADMIN), person("ada"), person("bob", "dev")
    root.create_space("tools")
    ada.join(root, "tools", "manage")
    link = "/spaces/tools/roles?role=dev"

    assert root.put(link, {"permissions": READ}).status_code == 201
    assert bob.permissions("tools") == READ
    assert root.put(link, {"permissions": BOTH}).status_code == 200
    assert bob.permissions("tools") == BOTH
    seen = ada.get("/spaces/tools/roles").json()
    assert seen == [{"role": "dev", "permissions": BOTH}]
    assert root.delete(link).status_code == 204
    assert bob.permissions("tools") is None


# ---------------------------------------------------------------------------
# Spaces without a manager
# ---------------------------------------------------------------------------


def test_an_admin_helps_only_spaces_whose_managers_are_gone(
    person: Callable[..., Person],
) -> None:
    """Ensure an admin sees and changes a space only after all who manage it,
    themselves or by a role, have stopped signing in."""
    root, ada, bob = person("root", ADMIN), person("ada"), person("bob", "ops")
    ada.create_space("alone")
    bob.join(ada, "alone", "read")
    root.create_space("helped")
    root.put("/spaces/helped/roles?role=ops", {"permissions": MANAGE})
    root.delete(f"/spaces/helped/members/{root.id}")
    body = {"user_id": bob.id}
    path = "/unmanaged-spaces"

    _leave_for(29, ada)
    assert root.get(path).json() == []
    assert ada.get(path).status_code == 403
    assert root.put(f"{path}/alone/manager", body).status_code == 404

    _leave_for(31, ada)
    assert root.get(path).json() == [{"slug": "alone", "name": "Alone"}]
    unknown = root.put(f"{path}/alone/manager", {"user_id": "nobody"})
    assert unknown.status_code == 422
    assert root.put(f"{path}/alone/manager", body).status_code == 204
    assert bob.permissions("alone") == BOTH
    assert root.get(path).json() == []


def test_a_server_without_sign_in_has_no_abandoned_space(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure the one user of such a server counts as there, although they
    never sign in."""
    monkeypatch.setenv("QM_AUTH_DISABLED", "true")
    monkeypatch.setenv("QM_DATABASE_PATH", str(tmp_path / "db"))
    from app.database import prepare_database
    from app.main import create_app
    from app.media_types import VENDOR_MEDIA_TYPE

    prepare_database(tmp_path / "db")
    get_settings.cache_clear()
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": VENDOR_MEDIA_TYPE,
        "X-CSRF-Protection": "1",
    }
    client = TestClient(
        create_app(), base_url="http://localhost", headers=headers
    )
    created = client.post("/api/spaces", json={"slug": "mine", "name": "Mine"})
    assert created.status_code == 201, created.text
    assert client.get("/api/unmanaged-spaces").json() == []
    get_settings.cache_clear()
