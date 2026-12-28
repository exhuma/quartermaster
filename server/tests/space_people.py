"""People with browsers, for tests of the pages that manage spaces."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response

from app.media_types import VENDOR_MEDIA_TYPE


class Person:
    """Somebody who is signed in to the web UI."""

    def __init__(self, app: FastAPI, provider: Any, name: str, *roles: str):
        self._client = TestClient(
            app,
            headers={"User-Agent": "Mozilla/5.0", "Accept": VENDOR_MEDIA_TYPE},
        )
        self._claims = {"sub": name, "realm_access": {"roles": list(roles)}}
        self._provider = provider
        self._client.headers.update(
            provider.person(self._client, name=name, **self._claims)
        )
        self.id = self.get("/me").json()["sub"]

    def agent(self) -> Person:
        """Return the same user, but acting through an agent."""
        token = self._provider.keycloak_token(**self._claims)
        other = object.__new__(Person)
        other._client = TestClient(
            self._client.app,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": VENDOR_MEDIA_TYPE,
                "Authorization": f"Bearer {token}",
            },
        )
        other.id = self.id
        return other

    def send(self, method: str, path: str, **options: Any) -> Response:
        """Send a request to *path* below ``/api``."""
        return self._client.request(method, f"/api{path}", **options)

    def get(self, path: str) -> Response:
        return self.send("GET", path)

    def post(self, path: str, body: Any = None) -> Response:
        return self.send("POST", path, json=body)

    def put(self, path: str, body: Any = None) -> Response:
        return self.send("PUT", path, json=body)

    def delete(self, path: str) -> Response:
        return self.send("DELETE", path)

    def create_space(self, slug: str) -> None:
        """Create a space, which this person then manages and reads."""
        created = self.post("/spaces", {"slug": slug, "name": slug.title()})
        assert created.status_code == 201, created.text

    def join(self, manager: Person, slug: str, *permissions: str) -> None:
        """Accept an invitation from *manager*."""
        invited = manager.post(
            f"/spaces/{slug}/invitations", {"permissions": list(permissions)}
        )
        token = {"token": invited.json()["token"]}
        joined = self.post("/memberships", token)
        assert joined.status_code == 201, joined.text

    def permissions(self, slug: str) -> list[str] | None:
        """Return what they may do in a space, ``None`` if it is hidden."""
        spaces = self.get("/spaces").json()
        return {s["slug"]: s["permissions"] for s in spaces}.get(slug)
