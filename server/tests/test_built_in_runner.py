"""The runner that comes with the server: the real program and a folder.

These tests start a web server and processes. Everything else about sources is
tested over HTTP in ``test_sources.py``.
"""

from __future__ import annotations

import socket
import threading
import time
import tomllib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient
from purveyor.sources.models import Source
from purveyor.sync.content import files
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog_files import read_bytes
from app.config import Settings, get_settings
from app.database import get_engine
from app.main import create_app
from app.spaces import runners
from app.spaces.default_space import create_default_space
from tests.callers import ADMIN
from tests.space_people import Person

#: Every kind of file that this server reads from a catalog.
WANTED = {
    "catalog.toml": b"",
    "eval-cases.yaml": b"cases: []",
    "prompts/review.md": b"# Review",
    "kits/web/api/CHANGELOG.md": b"# Changes",
    "kits/web/api/applicability.json": b"{}",
    "kits/web/api/v1/instructions/index.toml": b"""\
summary = "How to build an API"

[[sections]]
file = "rules.md"
title = "Rules"
gloss = "Always"
always_load = true
""",
    "kits/web/api/v1/instructions/rules.md": b"# Rules",
    "kits/web/api/v1/scripts/check.py": b"print()",
    # Larger than what the library accepts by default, and binary.
    "kits/web/api/v12/assets/logo.png": bytes(range(256)) * 5000,
}
UNWANTED = (
    "README.md",
    "CHANGELOG.md",
    "src/main.py",
    "docs/v1/index.md",
    "kits/web/api/v1/scripts/.check.py.swp",
    ".git/prompts/x.md",
)


def _wait(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 30
    while not condition():
        assert time.monotonic() < deadline, "nothing happened in 30 seconds"
        time.sleep(0.1)


@pytest.fixture()
def folder(tmp_path: Path) -> Path:
    """The folder of a source, with the files of kits and others."""
    folder = tmp_path / "source"
    for path, content in [*WANTED.items(), *((p, b"no") for p in UNWANTED)]:
        file = folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
    return folder


@pytest.fixture()
def server(
    full_app: Any, folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Any]:
    """Serve the application with its runner, and return the application."""
    config = tmp_path / "runner.toml"
    config.write_text(f'[folders.kits]\npath = "{folder}"\nspaces = ["crew"]\n')
    monkeypatch.setenv("QM_KITS_ROOT", str(folder))
    listener = socket.create_server(("127.0.0.1", 0))
    monkeypatch.setenv("QM_BUILT_IN_RUNNER", "true")
    monkeypatch.setenv("QM_RUNNER_CONFIG", str(config))
    monkeypatch.setenv("QM_SERVE_PORT", str(listener.getsockname()[1]))
    get_settings.cache_clear()
    app = create_app()
    # mcp.http_app's lifespan cannot run twice in one process, so the runner
    # gets one of its own.
    web = uvicorn.Server(
        uvicorn.Config(
            app,
            log_level="warning",
            lifespan="off",
            timeout_graceful_shutdown=1,
        )
    )
    thread = threading.Thread(target=web.run, args=([listener],))
    thread.start()
    create_default_space(get_settings())
    with runners.built_in_runner(get_settings()):
        yield app
    web.should_exit = True
    thread.join(20)
    assert not thread.is_alive(), "the server did not stop"


def _files(name: str) -> dict[str, bytes]:
    """Return what the source with this name holds now."""
    with Session(get_engine(get_settings().database_path)) as session:
        source = session.scalars(select(Source).filter_by(name=name)).one()
        return {f.path: read_bytes(f) for f in files(session, source.id)}


def test_the_files_of_kits_arrive(
    server: Any, provider: Any, folder: Path
) -> None:
    """Ensure everything a catalog consists of arrives as it is, nothing else
    does, a sync takes over what changed, and the kits are served."""
    ada = Person(server, provider, "ada")
    ada.create_space("crew")
    body = {"name": "Kits", "adapter": "folder", "settings": {"folder": "kits"}}
    source = ada.post("/spaces/crew/sources", body).json()

    def ended(before: str | None) -> bool:
        now = ada.get("/spaces/crew/sources").json()[0]
        return now["activity"] == "idle" and now["last_sync_at"] != before

    _wait(lambda: ended(None))
    first = ada.get("/spaces/crew/sources").json()[0]
    assert (first["last_status"], first["problems"]) == ("succeeded", [])
    assert _files("Kits") == WANTED
    assert first["files"] == len(WANTED)

    (folder / "prompts/review.md").unlink()
    (folder / "catalog.toml").write_bytes(b"mandatory = ['none']")
    ada.post(f"/spaces/crew/sources/{source['id']}/syncs")
    _wait(lambda: ended(first["last_sync_at"]))
    expected = {**WANTED, "catalog.toml": b"mandatory = ['none']"}
    del expected["prompts/review.md"]
    assert _files("Kits") == expected
    second = ada.get("/spaces/crew/sources").json()[0]
    assert second["last_status"] == "partial"
    assert [p["subject"] for p in second["problems"]] == ["catalog.toml"]
    [kit] = [k for k in ada.get("/kits").json() if k["space"] == "crew"]
    assert (kit["name"], kit["latest_version"]) == ("api", "v1")
    prompts = ada.get("/prompts").json()
    assert [p for p in prompts if p["space"] == "crew"] == []


def test_everybody_gets_the_kits_of_the_kits_root(
    server: Any, provider: Any
) -> None:
    """Ensure QM_KITS_ROOT is enough to give the kits in it to everybody who
    signs in, and to their agents, while only admins manage them."""
    eve = Person(server, provider, "eve")
    admin = Person(server, provider, "root", ADMIN)
    _wait(lambda: eve.agent().get("/kits").json() != [])

    [kit] = eve.agent().get("/kits").json()
    assert (kit["name"], kit["space"]) == ("api", "default")
    assert eve.permissions("default") == ["read"]
    assert admin.permissions("default") == ["manage", "read"]
    assert admin.get("/spaces/default/members").json() == []


def test_a_wrong_configuration_stops_the_start(
    full_app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure the server does not start with a mistake in the runner's file,
    and says where it is."""
    config = tmp_path / "runner.toml"
    config.write_text("[folder.typo]")
    monkeypatch.setenv("QM_BUILT_IN_RUNNER", "true")
    monkeypatch.setenv("QM_RUNNER_CONFIG", str(config))
    get_settings.cache_clear()
    with (
        pytest.raises(runners.RunnerConfigurationError, match="folder"),
        TestClient(create_app()),
    ):
        pass


def test_the_runner_gets_the_extra_certificates(tmp_path: Path) -> None:
    """Ensure own certificate authorities reach the runner beside its other
    settings."""
    config = tmp_path / "runner.toml"
    config.write_text('[folders.kits]\npath = "/kits"\n')
    certificates = tmp_path / "certs"
    certificates.mkdir()
    (certificates / "a.crt").write_text("CERT A")
    (certificates / "notes.txt").write_text("no certificate")
    single = tmp_path / "b.pem"
    single.write_text("CERT B")
    settings = Settings(
        runner_config=config, extra_ca_certs=[certificates, single]
    )

    with runners._configuration(settings) as written:
        assert written is not None
        content = tomllib.loads(written.read_text())
        bundle = Path(content["ca_file"]).read_text()

    assert content["folders"] == {"kits": {"path": "/kits"}}
    assert bundle == "CERT A\nCERT B"
    assert not written.exists()
