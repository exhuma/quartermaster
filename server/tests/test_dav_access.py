"""
Tests for what a caller reaches and changes over WebDAV.

That other teams' layers answer like missing ones is part of
``test_hidden_kits``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import get_settings
from app.dav.webdav_app import mount_dav
from app.identity_middleware import IdentityMiddleware
from tests.team_catalogs import ADMIN, EDITOR, configure_layers, write_kit

ROLES = {
    "company": None,
    "design": "r-design",
    "events": "r-events",
}
DESIGNER = ("r-design", EDITOR)
FILE = "tone/v1/instructions/rules.md"

Send = Callable[..., int]


class _SignedIn:
    """Stand in for the authentication middleware."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            roles = dict(scope["headers"]).get(b"x-roles", b"").decode()
            scope["state"] = {"auth_sub": "ada", "auth_roles": roles.split()}
        await self.app(scope, receive, send)


@pytest.fixture()
def layers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[dict[str, Path]]:
    layers = configure_layers(monkeypatch, tmp_path, ROLES)
    for name, layer in layers.items():
        write_kit(layer, "tone", name)
    yield layers
    get_settings.cache_clear()


@pytest.fixture()
def send(layers: dict[str, Path]) -> Send:
    """Send a request as a caller with some roles; returns the status."""
    app = FastAPI()
    app.add_middleware(IdentityMiddleware)
    app.add_middleware(_SignedIn)
    mount_dav(app)
    client = TestClient(app)

    def _send(roles: tuple[str, ...], method: str, url: str, **h: str) -> int:
        headers = {"X-Roles": " ".join(roles), **h}
        return client.request(method, url, headers=headers).status_code

    return _send


@pytest.mark.parametrize(
    ("roles", "layer", "read", "write"),
    [
        pytest.param((), "company", 200, 403, id="reader, company-wide"),
        pytest.param((ADMIN,), "company", 200, 204, id="admin"),
        pytest.param((EDITOR,), "company", 200, 403, id="editor, no team"),
        pytest.param(DESIGNER, "design", 200, 204, id="team editor"),
        pytest.param(("r-design",), "design", 200, 403, id="team member"),
        pytest.param(
            ("r-design", ADMIN), "design", 200, 403, id="member and admin"
        ),
        pytest.param((ADMIN,), "design", 404, 404, id="admin outside"),
        pytest.param(DESIGNER, "events", 404, 404, id="editor elsewhere"),
    ],
)
def test_rights_are_those_of_the_layer(
    send: Send, roles: tuple[str, ...], layer: str, read: int, write: int
) -> None:
    """Ensure reading needs sight of a layer and changing it the right."""
    assert send(roles, "GET", f"/dav/{layer}/{FILE}") == read
    assert send(roles, "PUT", f"/dav/{layer}/{FILE}") == write
    assert send(roles, "DELETE", f"/dav/{layer}/tone/") == write


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
@pytest.mark.parametrize(
    ("destination", "status"),
    [
        pytest.param("/dav/design/new", 201, id="path"),
        pytest.param("http://testserver/dav/design/new", 201, id="URL"),
        pytest.param("/dav/d%65sign/new", 201, id="percent-encoded"),
        pytest.param("/DAV/Design/new", 201, id="mixed case"),
        pytest.param("/dav/company/new", 403, id="no right"),
        pytest.param("/%64av/COMPANY/new", 403, id="no right, disguised"),
        pytest.param("http://testserver/dav/events/new", 404, id="hidden"),
        pytest.param("/dav/no-such-layer/new", 404, id="missing"),
        pytest.param("/dav/design/../events/new", 400, id="dot segments"),
        pytest.param("/dav/design/%2e%2e/events/new", 400, id="encoded dots"),
        pytest.param("/dav/design", 403, id="layer root"),
        pytest.param("/events/new", 502, id="outside the mount"),
        pytest.param("http://elsewhere/dav/design/new", 502, id="other host"),
    ],
)
def test_the_destination_needs_the_same_right(
    send: Send,
    layers: dict[str, Path],
    method: str,
    destination: str,
    status: int,
) -> None:
    """Ensure no spelling of the target gets a kit to where the caller may
    not write, nor to an unexpected place."""
    before = _folders(layers)
    source = "/dav/design/tone/"
    assert send(DESIGNER, method, source, Destination=destination) == status
    added = _folders(layers) - before
    assert added == ({"design/new"} if status == 201 else set())
    moved = method == "MOVE" and status == 201
    assert moved or before <= _folders(layers)


def test_nothing_moves_between_layers_or_out_of_one_without_the_right(
    send: Send, layers: dict[str, Path]
) -> None:
    """Ensure the right to the source counts as much as that to the target,
    and that a kit stays in its layer even with both."""
    before = _folders(layers)
    to_design = {"Destination": "/dav/design/new"}
    for method in ("COPY", "MOVE"):
        assert send(DESIGNER, method, "/dav/company/tone/", **to_design) == 403
        assert send(DESIGNER, method, "/dav/events/tone/", **to_design) == 404
        both = (*DESIGNER, ADMIN)
        assert send(both, method, "/dav/company/tone/", **to_design) == 502
    assert _folders(layers) == before


def _folders(layers: dict[str, Path]) -> set[str]:
    """Return every kit folder as ``layer/kit``."""
    return {
        f"{name}/{path.name}"
        for name, layer in layers.items()
        for path in layer.iterdir()
    }


def test_a_single_layer_keeps_its_place_at_the_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, layers: dict[str, Path]
) -> None:
    """Ensure QM_KITS_ROOT alone serves kits at /dav/<kit>, copying too."""
    monkeypatch.delenv("QM_KIT_LAYERS_FILE")
    monkeypatch.setenv("QM_KITS_ROOT", str(layers["company"]))
    get_settings.cache_clear()
    app = FastAPI()
    app.add_middleware(IdentityMiddleware)
    app.add_middleware(_SignedIn)
    mount_dav(app)
    client = TestClient(app, headers={"X-Roles": ADMIN})
    assert client.get(f"/dav/{FILE}").status_code == 200
    copied = client.request(
        "COPY", "/dav/tone/", headers={"Destination": "/dav/tone-2/"}
    )
    assert copied.status_code == 201
    assert (layers["company"] / "tone-2").is_dir()
