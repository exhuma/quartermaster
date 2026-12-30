"""Sources and runners over HTTP, with a runner that these tests play.

``test_built_in_runner.py`` lets the real program read a folder.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from purveyor.builtin import BUILT_IN_ID
from purveyor.runners.models import Runner
from purveyor.sync.models import Job
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from tests.callers import ADMIN
from tests.space_people import Person

SOURCE = {
    "name": "Kits",
    "adapter": "git",
    "settings": {"url": "https://git.example/kits.git"},
}
SOURCES, RUNNERS = "/spaces/crew/sources", "/spaces/crew/runners"


@pytest.fixture()
def ada(person: Callable[..., Person]) -> Person:
    """The manager of the space ``crew``."""
    ada = person("ada")
    ada.create_space("crew")
    return ada


class FakeRunner:
    """Speaks the interface for runners, as a program with a token."""

    def __init__(self, app: FastAPI, token: str) -> None:
        self._client = TestClient(
            app,
            headers={
                "User-Agent": "purveyor",
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.purveyor.runner+json; v=1.0",
            },
        )

    def send(self, method: str, path: str, body: Any) -> Response:
        return self._client.request(method, f"/api/runner{path}", json=body)

    def register(self, **capabilities: Any) -> Response:
        hosts = [{"name": "git.example", "spaces": ["*"]}]
        able = {"adapters": ["git"], "hosts": hosts, **capabilities}
        return self.send("PUT", "/runner", able)

    def sync(self, **result: Any) -> dict[str, Any]:
        """Take the waiting job and end it."""
        job = self.send("POST", "/claims", {"wait_seconds": 0}).json()
        done = self.send(
            "PUT",
            f"/jobs/{job['id']}/result?attempt={job['attempt']}",
            {"outcome": "succeeded", "complete": True, **result},
        )
        assert done.is_success, done.text
        return job


def test_a_source_and_its_token(ada: Person) -> None:
    """Ensure a stored token is never answered, stays when the source changes
    and does not go to another server."""
    secret = {"kind": "stored", "token": "glpat-secret"}
    added = ada.post(SOURCES, {**SOURCE, "credential": secret})
    assert added.status_code == 201
    address = added.headers["location"].removeprefix("/api")
    change = {"name": "New name", "settings": SOURCE["settings"]}
    changed = ada.put(address, change)
    other = {"url": "https://evil.example/kits.git"}
    moved = ada.put(address, {**change, "settings": other})

    source = ada.get(SOURCES).json()[0]
    assert source == changed.json()
    assert source["name"] == "New name"
    assert source["credential"] == {"kind": "stored", "name": None}
    assert (source["activity"], source["last_status"]) == ("queued", "never")
    assert moved.status_code == 422
    assert "access token" in moved.json()["detail"]
    for answer in (added, changed, moved, ada.get(SOURCES)):
        assert "glpat-secret" not in answer.text


def test_sources_keep_their_order(ada: Person) -> None:
    """Ensure the order counts, and a removed source is gone."""
    ids = [
        ada.post(SOURCES, {**SOURCE, "name": name}).json()["id"]
        for name in ("a", "b", "c")
    ]
    order = [ids[2], ids[0], ids[1]]
    ordered = ada.put("/spaces/crew/source-order", {"order": order}).json()
    removed = ada.delete(f"{SOURCES}/{ids[0]}")

    assert [s["id"] for s in ordered] == order
    assert removed.status_code == 204
    assert [s["name"] for s in ada.get(SOURCES).json()] == ["c", "b"]


def test_the_result_of_a_sync(full_app: FastAPI, ada: Person) -> None:
    """Ensure managers read what runs, what came out, and what to repair."""
    source = ada.post(SOURCES, SOURCE).json()
    token = ada.post(RUNNERS, {"name": "ours"}).json()["token"]
    runner = FakeRunner(full_app, token)
    runner.register()
    problem = {"code": "skipped", "subject": "x.md", "message": "too large"}

    def state() -> tuple[Any, ...]:
        now = ada.get(SOURCES).json()[0]
        at = now["last_sync_at"], now["last_success_at"]
        return now["last_status"], now["activity"], now["problems"], *at

    runner.sync()
    clean = state()
    ada.post(f"{SOURCES}/{source['id']}/syncs")
    queued = state()
    runner.sync(problems=[problem])
    partial = state()
    ada.post(f"{SOURCES}/{source['id']}/syncs")
    runner.sync(outcome="failed", complete=False, problems=[problem])
    failed = state()

    assert clean[:3] == ("succeeded", "idle", [])
    assert clean[3] == clean[4] is not None
    assert queued == ("succeeded", "queued", *clean[2:])
    assert partial[:3] == ("partial", "idle", [problem])
    assert failed[:3] == ("failed", "idle", [problem])
    # The files of the last good sync stay.
    assert failed[3] > failed[4] == partial[4]


def test_a_sync_that_nobody_takes(ada: Person) -> None:
    """Ensure managers learn that no runner can read their source."""
    ada.post(SOURCES, SOURCE)
    assert not ada.get(SOURCES).json()[0]["waiting_for_runner"]
    with Session(get_engine(get_settings().database_path)) as session:
        ago = datetime.now(UTC) - timedelta(minutes=6)
        session.execute(update(Job).values(created_at=ago))
        session.commit()
    assert ada.get(SOURCES).json()[0]["waiting_for_runner"]


def test_the_token_of_a_runner(full_app: FastAPI, ada: Person) -> None:
    """Ensure a runner's token is shown once, opens the interface for runners
    and nothing else, and ends with the runner."""
    created = ada.post(RUNNERS, {"name": "ours"})
    token = created.json()["token"]
    runner = FakeRunner(full_app, token)
    registered = runner.register()
    listed = ada.get(RUNNERS)
    browser = {
        "Authorization": f"Bearer {token}",
        "User-Agent": "Mozilla/5.0",
    }
    others = [
        TestClient(full_app).get(path, headers=browser).status_code
        for path in ("/api/spaces", "/api/runners")
    ]
    ada.delete(created.headers["location"].removeprefix("/api"))

    assert registered.json()["name"] == "ours"
    assert listed.json()[0]["online"] is True
    assert token not in listed.text
    assert others == [401, 401]
    assert runner.register().status_code == 401
    assert FakeRunner(full_app, "wrong").register().json() == {
        "code": "unauthorized",
        "message": "this runner token is not valid",
    }


def test_shared_runners(
    full_app: FastAPI, ada: Person, person: Callable[..., Person]
) -> None:
    """Ensure a space sees shared runners only if it accepts them, and never
    what they hold for other spaces."""
    root = person("root", ADMIN)
    token = root.post("/shared-runners", {"name": "all"}).json()["token"]
    folders = [
        {"name": "for-crew", "spaces": ["crew"]},
        {"name": "for-all", "spaces": ["*"]},
        {"name": "secret-project", "spaces": ["other"]},
    ]
    FakeRunner(full_app, token).register(folders=folders)
    seen = ada.get(RUNNERS).json()
    space = {"name": "Crew", "description": "", "accepts_shared_runners": False}
    ada.put("/spaces/crew", space)

    assert ada.get("/shared-runners").status_code == 403
    assert [(r["name"], r["folders"]) for r in seen] == [
        ("all", ["for-all", "for-crew"])
    ]
    assert ada.get(RUNNERS).json() == []
    everything = root.get("/shared-runners").json()[0]["folders"]
    assert everything == ["for-all", "for-crew", "secret-project"]


def test_the_built_in_runner_stays_while_it_is_on(
    person: Callable[..., Person], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure an admin removes the built-in runner only once it is off."""
    root = person("root", ADMIN)
    with Session(get_engine(get_settings().database_path)) as session:
        now = datetime.now(UTC)
        session.add(
            Runner(
                id=BUILT_IN_ID, name="built-in", token_hash="x", created_at=now
            )
        )
        session.commit()
    address = f"/shared-runners/{BUILT_IN_ID}"
    for on, expected in (("true", 409), ("false", 204)):
        monkeypatch.setenv("QM_BUILT_IN_RUNNER", on)
        get_settings.cache_clear()
        assert root.delete(address).status_code == expected
    assert root.get("/shared-runners").json() == []


def test_readers_do_not_see_sources(
    ada: Person, person: Callable[..., Person]
) -> None:
    """Ensure somebody who only reads a space learns nothing about its
    sources and runners."""
    bob = person("bob")
    bob.join(ada, "crew", "read")
    answers = [
        bob.get(SOURCES),
        bob.post(SOURCES, SOURCE),
        bob.get(RUNNERS),
        bob.post(RUNNERS, {"name": "x"}),
    ]
    assert [a.status_code for a in answers] == [403] * 4
