"""Tests that app tokens stop working when their owner stops signing in.

They run the whole application against a local identity provider.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.media_types import VENDOR_MEDIA_TYPE
from app.storage import app_tokens

ALICE = "5f0d2f0e-9c3f-4f5e-8f43-0c6b0f2f9a11"
ADMIN_ROLE = {"realm_access": {"roles": ["ai-skill-admin"]}}
LONG_AGO = (datetime.now(UTC) - timedelta(days=31)).isoformat()


@pytest.fixture()
def tokens(tmp_path: Path) -> Path:
    return tmp_path / "tokens.json"


@pytest.fixture()
def environment(
    tmp_path: Path,
    tokens: Path,
    provider: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    (tmp_path / "kits").mkdir()
    for key, value in {
        "OIDC_ISSUER": provider.keycloak,
        "OIDC_AUDIENCE": "quartermaster",
        "RESOURCE_BASE_URL": "https://x.example.com",
        "KITS_ROOT": str(tmp_path / "kits"),
        "APP_TOKENS_PATH": str(tokens),
        "METRICS_LOCAL_DB_PATH": str(tmp_path / "metrics.db"),
        "METRICS_PROMETHEUS_ENABLED": "true",
        "EMBEDDINGS_ENABLED": "false",
        "DAV_REQUIRE_TLS": "false",
        "WEBUI_DIST": "/nonexistent",
    }.items():
        monkeypatch.setenv(f"QM_{key}", value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _start() -> TestClient:
    """Return a client of a freshly started server."""
    from app.main import create_app

    return TestClient(
        create_app(),
        headers={"User-Agent": "Mozilla/5.0", "Accept": VENDOR_MEDIA_TYPE},
    )


@pytest.fixture()
def client(environment: None) -> TestClient:
    return _start()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _set_last_login(path: Path, value: str | None) -> None:
    """Rewrite the stored logins; ``None`` gives records of older releases."""
    records = json.loads(path.read_text())
    for record in records:
        record.pop("last_login")
        if value:
            record["last_login"] = value
    path.write_text(json.dumps(records))


@pytest.mark.parametrize(
    "request_args",
    [
        pytest.param(("POST", "/kits/mcp"), id="MCP"),
        pytest.param(("GET", "/api/me"), id="REST"),
        pytest.param(("PROPFIND", "/dav/"), id="WebDAV"),
        pytest.param(("GET", "/metrics"), id="metrics"),
    ],
)
def test_token_of_an_absent_owner_is_rejected(
    client: TestClient, tokens: Path, request_args: tuple[str, str]
) -> None:
    """Ensure every surface rejects the token and says what to do."""
    _, token = app_tokens.mint(tokens, ALICE)
    _set_last_login(tokens, LONG_AGO)
    basic = request_args[1] in ("/dav/", "/metrics")
    response = client.request(
        *request_args,
        auth=("alice", token) if basic else None,
        headers={} if basic else _bearer(token),
    )
    assert response.status_code == 401
    assert "Sign in to Quartermaster again" in response.json()["detail"]
    scheme = response.headers["WWW-Authenticate"].split()[0]
    assert scheme == ("Basic" if basic else "Bearer")


def test_login_reactivates_the_token(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure a request with a provider token counts as a login."""
    _, token = app_tokens.mint(tokens, ALICE)
    _set_last_login(tokens, LONG_AGO)
    client.get("/api/me", headers=_bearer(provider.keycloak_token()))
    assert client.get("/api/me", headers=_bearer(token)).status_code == 200


def test_rejected_provider_token_is_no_login(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure only a valid provider token reactivates app tokens."""
    _, token = app_tokens.mint(tokens, ALICE)
    _set_last_login(tokens, LONG_AGO)
    expired = provider.keycloak_token(exp=1)
    assert client.get("/api/me", headers=_bearer(expired)).status_code == 401
    assert client.get("/api/me", headers=_bearer(token)).status_code == 401


def test_using_the_token_is_no_login(client: TestClient, tokens: Path) -> None:
    """Ensure an app token cannot keep itself alive."""
    _, token = app_tokens.mint(tokens, ALICE)
    last_week = (datetime.now(UTC) - timedelta(days=7)).isoformat()
    _set_last_login(tokens, last_week)
    assert client.get("/api/me", headers=_bearer(token)).status_code == 200
    assert app_tokens.list_all(tokens)[0]["last_login"] == last_week


def test_app_token_has_the_roles_of_the_latest_login(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure a role granted or taken away reaches the token at once."""

    def sign_in(**claims: Any) -> dict[str, str]:
        login = _bearer(provider.keycloak_token(**claims))
        assert client.get("/api/me", headers=login).status_code == 200
        return login

    def status_with_token() -> int:
        url = "/api/admin/app-tokens"
        return client.get(url, headers=_bearer(token)).status_code

    admin = sign_in(**ADMIN_ROLE)
    token = client.post("/api/app-tokens", json={}, headers=admin).json()[
        "token"
    ]
    assert status_with_token() == 200
    sign_in()
    assert status_with_token() == 403
    sign_in(**ADMIN_ROLE)
    assert status_with_token() == 200


def test_older_login_token_does_not_bring_old_roles_back(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure a login token from before the last recorded login, still in use
    in another session, neither changes the roles of an app token nor hands
    them to a new one."""
    now = int(time.time())
    old = _bearer(provider.keycloak_token(iat=now - 60, **ADMIN_ROLE))
    latest = _bearer(provider.keycloak_token(iat=now))

    def new_app_token(login: dict[str, str]) -> dict[str, str]:
        response = client.post("/api/app-tokens", json={}, headers=login)
        return _bearer(response.json()["token"])

    app_token = new_app_token(old)
    assert client.get("/api/me", headers=app_token).json()["admin"] is True
    client.get("/api/me", headers=latest)
    client.get("/api/me", headers=old)
    # A login is written again after an hour, but without its old roles.
    earlier = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    _set_last_login(tokens, earlier)
    client.get("/api/me", headers=old)
    assert app_tokens.list_all(tokens)[0]["last_login"] > earlier
    # As for a login token without a time of issue.
    app_tokens.record_login(tokens, ALICE, "ada", ["ai-skill-admin"])
    for token in (app_token, new_app_token(old)):
        assert client.get("/api/me", headers=token).json()["admin"] is False


@pytest.mark.parametrize(
    "latest",
    [pytest.param([], id="same-roles"), pytest.param(["b"], id="other-roles")],
)
def test_a_login_with_unchanged_roles_counts_as_the_latest(
    tokens: Path, latest: list[str]
) -> None:
    """Ensure a token issued before the latest login changes nothing, also
    when that login had the roles already on record."""
    now = 1_000_000.0
    _, token = app_tokens.mint(tokens, ALICE, roles=[], issued=now - 300)
    app_tokens.record_login(tokens, ALICE, "ada", latest, now)
    app_tokens.record_login(tokens, ALICE, "ada", ["editor"], now - 150)
    _, second = app_tokens.mint(
        tokens, ALICE, roles=["editor"], issued=now - 150
    )
    for each in (token, second):
        found = app_tokens.verify(tokens, each, 30)
        assert found is not None
        assert found["roles"] == frozenset(latest)


def test_token_without_stored_roles_has_none_until_the_next_login(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure a record of an older release starts without rights."""
    _, token = app_tokens.mint(tokens, ALICE)
    records = json.loads(tokens.read_text())
    del records[0]["roles"]
    tokens.write_text(json.dumps(records))
    headers = _bearer(token)
    assert client.get("/api/me", headers=headers).json()["admin"] is False
    client.get(
        "/api/me", headers=_bearer(provider.keycloak_token(**ADMIN_ROLE))
    )
    assert client.get("/api/me", headers=headers).json()["admin"] is True


def test_app_token_cannot_mint_another(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure a token cannot outlive its owner through a successor."""
    _, token = app_tokens.mint(tokens, ALICE)
    create = {"url": "/api/app-tokens", "json": {"label": "successor"}}
    assert client.post(**create, headers=_bearer(token)).status_code == 403
    login = _bearer(provider.keycloak_token())
    assert client.post(**create, headers=login).status_code == 201


def test_requests_do_not_rewrite_a_recent_login(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure the registry is not written on every request, but once per
    login token."""
    app_tokens.mint(tokens, ALICE)
    login = _bearer(provider.keycloak_token())
    assert client.get("/api/me", headers=login).status_code == 200
    before = tokens.stat().st_ino, tokens.stat().st_mtime_ns
    assert client.get("/api/me", headers=login).status_code == 200
    assert (tokens.stat().st_ino, tokens.stat().st_mtime_ns) == before


def test_unreadable_registry_does_not_fail_logins(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure provider logins work even if they cannot be recorded."""
    tokens.write_text("{broken")
    login = _bearer(provider.keycloak_token())
    assert client.get("/api/me", headers=login).status_code == 200


def test_upgrade_grants_the_full_period_only_once(
    environment: None, tokens: Path
) -> None:
    """Ensure tokens without a recorded login work, but not forever."""
    _, token = app_tokens.mint(tokens, ALICE)
    _set_last_login(tokens, None)
    with _start() as client:
        assert client.get("/api/me", headers=_bearer(token)).status_code == 200
    _set_last_login(tokens, LONG_AGO)
    with _start() as client:
        assert client.get("/api/me", headers=_bearer(token)).status_code == 401


def test_admin_lists_and_revokes_any_token(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure admins can end another user's token and never see secrets."""
    _, token = app_tokens.mint(tokens, ALICE, "laptop", "alice")
    admin = _bearer(provider.keycloak_token(sub="the-admin", **ADMIN_ROLE))
    (listed,) = client.get("/api/admin/app-tokens", headers=admin).json()
    assert (listed["user_label"], listed["label"]) == ("alice", "laptop")
    assert "token" not in listed and "token_hash" not in listed

    url = f"/api/admin/app-tokens/{listed['id']}"
    assert client.delete(url, headers=admin).status_code == 204
    assert client.get("/api/me", headers=_bearer(token)).status_code == 401


def test_others_cannot_list_or_revoke_foreign_tokens(
    client: TestClient, tokens: Path, provider: Any
) -> None:
    """Ensure the administration of tokens is closed to everyone but admins."""
    record, _ = app_tokens.mint(tokens, "bob")
    alice = _bearer(provider.keycloak_token())
    url = "/api/admin/app-tokens"
    assert client.get(url, headers=alice).status_code == 403
    assert (
        client.delete(f"{url}/{record['id']}", headers=alice).status_code == 403
    )
    own_url = f"/api/app-tokens/{record['id']}"
    assert client.delete(own_url, headers=alice).status_code == 204
    assert len(app_tokens.list_all(tokens)) == 1
