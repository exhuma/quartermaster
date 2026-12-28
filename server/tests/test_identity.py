"""The caller of a request reaches the code that serves it."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

from app.caller_middleware import CallerMiddleware
from app.config import Settings
from app.identity import current_caller, current_label, current_roles
from app.media_types import VENDOR_MEDIA_TYPE
from app.private_kits import private_root_for
from app.private_prompts import private_root_for as private_prompts_for
from app.sign_in import build_sign_in


def test_caller_is_known_inside_the_mounted_mcp_app(provider: Any) -> None:
    """Ensure tools learn who calls, with what claims and that it is an
    agent, and that nothing of it is left after the request."""
    seen: list[Any] = []

    async def tools(scope: Any, receive: Any, send: Any) -> None:
        seen.append(current_caller())
        await JSONResponse({})(scope, receive, send)

    settings = Settings(
        oidc_issuer=provider.keycloak, oidc_audience="quartermaster"
    )
    app = FastAPI()
    app.mount("/kits", tools)
    app.add_middleware(
        CallerMiddleware, sign_in=build_sign_in(settings), settings=settings
    )
    token = provider.keycloak_token(name="Ada", azp="platform")
    response = TestClient(app).get(
        "/kits/mcp", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    (caller,) = seen
    assert caller.user.display_name == "Ada"
    assert caller.claims["azp"] == "platform"
    assert not caller.in_person
    assert current_caller() is None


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
        seen[expected] = current_label(), current_roles()

    full_app.add_api_route("/api/probe/{expected}", probe)
    full_app.add_api_route("/public/{expected}", probe)

    def as_user(name: str) -> dict[str, Any]:
        token = provider.keycloak_token(
            sub=name, name=name, roles=[f"role-of-{name}"]
        )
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
    prompts.mkdir(parents=True, exist_ok=True)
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
    client = TestClient(full_app)
    alice = client.get(
        "/api/me", headers=_headers(provider.keycloak_token(sub="alice"))
    ).json()["sub"]
    _write_entries(
        private_root_for(alice), private_prompts_for(alice), "my text"
    )
    answers = [
        client.get(path, headers=_headers(provider.keycloak_token(sub=sub)))
        for sub in ("alice", "bob")
    ]
    assert [a.status_code for a in answers] == [200, 200]
    assert any(word in answers[1].text for word in ("shared text", "notes"))
    assert answers[0].json() == answers[1].json()
