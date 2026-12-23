"""Identity plumbing: contextvars + the middleware that binds them.

The critical guarantee is that the authenticated caller's ``sub`` — stashed on
``request.state`` (i.e. ``scope["state"]``) by the auth middleware — reaches a
*mounted* sub-app in the task that actually runs its handler, so
``app.identity.current_sub()`` works inside FastMCP tool functions, sync REST
routes and the WebDAV app.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse
from wsgidav.fs_dav_provider import FilesystemProvider

from app.config import get_settings
from app.identity import (
    current_claims,
    current_label,
    current_roles,
    current_sub,
    reset_identity,
    set_identity,
)
from app.identity_middleware import IdentityMiddleware
from app.media_types import VENDOR_MEDIA_TYPE
from app.private_kits import private_root_for
from app.private_prompts import private_root_for as private_prompts_for
from app.storage import app_tokens


def test_set_reset_identity_round_trip() -> None:
    """set/reset restore exactly the prior value, supporting nesting."""
    assert current_sub() is None
    outer = set_identity("sub-a", "Alice")
    assert current_sub() == "sub-a"
    inner = set_identity("sub-b", "Bob")
    assert current_sub() == "sub-b"
    reset_identity(inner)
    assert current_sub() == "sub-a"
    reset_identity(outer)
    assert current_sub() is None


def test_current_sub_visible_inside_mounted_app() -> None:
    """A mounted app wrapped by IdentityMiddleware can read the caller's sub.

    This mirrors the production wiring: an outer middleware writes identity to
    ``request.state`` (backed by ``scope["state"]``), the router dispatches
    into the mount, and the wrapper binds the contextvar in the mount's task.
    """
    captured: dict[str, str | None] = {}

    async def _inner(scope, receive, send):  # noqa: ANN001
        # Runs in the mounted task — must observe the bound identity.
        captured["sub"] = current_sub()
        captured["label"] = current_label()
        response = JSONResponse({"ok": True})
        await response(scope, receive, send)

    app = FastAPI()

    @app.middleware("http")
    async def _stash_identity(request: Request, call_next):  # noqa: ANN001
        request.state.auth_sub = "sub-123"
        request.state.auth_label = "Alice"
        return await call_next(request)

    app.mount("/kits", IdentityMiddleware(_inner))

    client = TestClient(app)
    resp = client.get("/kits/mcp")
    assert resp.status_code == 200
    assert captured == {"sub": "sub-123", "label": "Alice"}


def test_identity_cleared_after_request() -> None:
    """The contextvar does not leak across requests (reset in finally)."""

    async def _inner(scope, receive, send):  # noqa: ANN001
        response = JSONResponse({"sub": current_sub()})
        await response(scope, receive, send)

    app = FastAPI()

    @app.middleware("http")
    async def _stash_identity(request: Request, call_next):  # noqa: ANN001
        request.state.auth_sub = "ephemeral"
        return await call_next(request)

    app.mount("/kits", IdentityMiddleware(_inner))
    client = TestClient(app)
    assert client.get("/kits/mcp").json() == {"sub": "ephemeral"}
    # Outside any request the module-level contextvar is back to None.
    assert current_sub() is None


def test_claims_visible_inside_mounted_app() -> None:
    """Ensure the caller's token claims reach the mounted app's task."""
    captured: dict[str, object] = {}

    async def _inner(scope, receive, send):  # noqa: ANN001
        captured.update(current_claims())
        response = JSONResponse({"ok": True})
        await response(scope, receive, send)

    app = FastAPI()

    @app.middleware("http")
    async def _stash_identity(request: Request, call_next):  # noqa: ANN001
        request.state.auth_sub = "sub-123"
        request.state.auth_label = "Alice"
        request.state.auth_claims = {"sub": "sub-123", "azp": "platform"}
        return await call_next(request)

    app.mount("/kits", IdentityMiddleware(_inner))
    assert TestClient(app).get("/kits/mcp").status_code == 200
    assert captured == {"sub": "sub-123", "azp": "platform"}
    assert dict(current_claims()) == {}


@pytest.fixture()
def full_app(
    tmp_path: Path, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> Iterator[FastAPI]:
    """The production application over empty catalogs."""
    (tmp_path / "kits").mkdir()
    for key, value in {
        "OIDC_ISSUER": provider.keycloak,
        "OIDC_AUDIENCE": "quartermaster",
        "KITS_ROOT": str(tmp_path / "kits"),
        "PRIVATE_KITS_ROOT": str(tmp_path / "private-kits"),
        "PROMPTS_ROOT": str(tmp_path / "prompts"),
        "PRIVATE_PROMPTS_ROOT": str(tmp_path / "private-prompts"),
        "APP_TOKENS_PATH": str(tmp_path / "tokens.json"),
        "METRICS_LOCAL_DB_PATH": str(tmp_path / "metrics.db"),
        "EMBEDDINGS_ENABLED": "false",
        "DAV_REQUIRE_TLS": "false",
        "WEBUI_DIST": "/nonexistent",
    }.items():
        monkeypatch.setenv(f"QM_{key}", value)
    get_settings.cache_clear()
    from app.main import create_app

    yield create_app()
    get_settings.cache_clear()


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "User-Agent": "Mozilla/5.0",
        "Accept": VENDOR_MEDIA_TYPE,
    }


def _send_together(
    client: TestClient, requests: list[dict[str, Any]]
) -> list[int]:
    """Send *requests* at the same time and return their status codes."""
    with ThreadPoolExecutor(len(requests)) as pool:
        futures = [pool.submit(client.request, **r) for r in requests]
        return [f.result(timeout=20).status_code for f in futures]


def test_sync_rest_route_sees_its_own_caller(
    full_app: FastAPI, provider: Any
) -> None:
    """Ensure concurrent REST requests each see only their own caller."""
    both_running = Barrier(2, timeout=10)
    seen: dict[str, tuple[str | None, frozenset[str]]] = {}

    def probe(expected: str) -> None:
        if expected != "nobody":
            both_running.wait()
        seen[expected] = current_sub(), current_roles()

    full_app.add_api_route("/api/probe/{expected}", probe)
    full_app.add_api_route("/public/{expected}", probe)

    def as_user(name: str) -> dict[str, Any]:
        token = provider.keycloak_token(sub=name, roles=[f"role-of-{name}"])
        url = f"/api/probe/{name}"
        return {"method": "GET", "url": url, "headers": _headers(token)}

    with TestClient(full_app) as client:
        statuses = _send_together(client, [as_user("alice"), as_user("bob")])
        assert statuses == [200, 200]
        client.get("/public/nobody")

    assert seen == {
        "alice": ("alice", {"role-of-alice"}),
        "bob": ("bob", {"role-of-bob"}),
        "nobody": (None, set()),
    }


def test_webdav_app_sees_its_own_caller(
    full_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure concurrent WebDAV requests each see only their own caller."""
    both_running = Barrier(2, timeout=10)
    seen: dict[str, tuple[str | None, frozenset[str]]] = {}
    lookup = FilesystemProvider.get_resource_inst

    def spy(self: Any, path: str, environ: dict[str, Any]) -> Any:
        if path.strip("/") not in seen:
            both_running.wait()
            seen[path.strip("/")] = current_sub(), current_roles()
        return lookup(self, path, environ)

    monkeypatch.setattr(FilesystemProvider, "get_resource_inst", spy)

    def as_user(name: str) -> dict[str, Any]:
        _, token = app_tokens.mint(
            get_settings().app_tokens_path, name, roles=[f"role-of-{name}"]
        )
        return {"method": "GET", "url": f"/dav/{name}", "auth": (name, token)}

    with TestClient(full_app) as client:
        _send_together(client, [as_user("alice"), as_user("bob")])

    assert seen == {
        "alice": ("alice", {"role-of-alice"}),
        "bob": ("bob", {"role-of-bob"}),
    }


def _write_entries(kits: Path, prompts: Path, text: str) -> None:
    """Write a kit and a prompt, both named ``notes``, that say *text*."""
    instructions = kits / "notes" / "v1" / "instructions"
    instructions.mkdir(parents=True)
    (instructions / "index.toml").write_text(
        f'summary = "{text}"\n[[sections]]\nfile = "core.md"\n'
        f'title = "Core"\ngloss = "{text}"\nalways_load = true\n'
    )
    (instructions / "core.md").write_text(text)
    (kits / "notes" / "CHANGELOG.md").write_text(f"## v1.1.0\n{text}\n")
    prompts.mkdir(parents=True)
    (prompts / "notes.md").write_text(text)


@pytest.mark.parametrize(
    "path",
    [
        "/api/kits",
        "/api/kits/notes",
        "/api/kits/notes/versions/v1/outline",
        "/api/kits/notes/versions/v1/sections/core",
        "/api/kits/notes/changelog",
        "/api/kits/notes/compare?from=v1.0.0&to=v1.1.0",
        "/api/search?q=text",
        "/api/prompts",
        "/api/prompts/notes",
    ],
)
def test_shared_catalog_routes_ignore_private_entries(
    full_app: FastAPI, tmp_path: Path, provider: Any, path: str
) -> None:
    """Ensure an owner's private entry never stands in for the shared one."""
    _write_entries(tmp_path / "kits", tmp_path / "prompts", "shared text")
    _write_entries(
        private_root_for("alice"), private_prompts_for("alice"), "my text"
    )
    client = TestClient(full_app)
    answers = [
        client.get(path, headers=_headers(provider.keycloak_token(sub=sub)))
        for sub in ("alice", "bob")
    ]
    assert [a.status_code for a in answers] == [200, 200]
    assert any(word in answers[1].text for word in ("shared text", "notes"))
    assert answers[0].json() == answers[1].json()
