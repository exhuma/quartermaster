"""Signing in: who gets in, as whom, and what the server says to the others.

The ``turnstile`` library has its own tests for tokens and sessions. These run
the whole application against a local identity provider, to check that the
settings reach the library and that its answers reach the callers.
"""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from app.config import Settings, get_settings
from app.database import get_engine
from app.identity import current_roles
from app.keys import derived_key
from app.media_types import VENDOR_MEDIA_TYPE
from app.sign_in import SignInConfigurationError, build_sign_in
from tests.callers import ADMIN

ENTRA_AUDIENCE = "11111111-aaaa-bbbb-cccc-222222222222"
METADATA = "/realms/acme/.well-known/openid-configuration"


@pytest.fixture()
def start(
    tmp_path: Path, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., TestClient]]:
    """``start(**settings)`` returns a client of a freshly started server."""

    def _start(**settings: str) -> TestClient:
        for key, value in {
            "OIDC_ISSUER": provider.keycloak,
            "OIDC_AUDIENCE": "quartermaster",
            "RESOURCE_BASE_URL": "https://x.example.com",
            "CLIENT_REGISTRY_PATH": str(tmp_path / "clients.json"),
            "METRICS_LOCAL_DB_PATH": str(tmp_path / "metrics.db"),
            "WEBUI_DIST": "/nonexistent",
            **settings,
        }.items():
            monkeypatch.setenv(f"QM_{key}", value)
        get_settings.cache_clear()
        from app.main import create_app

        app = create_app()

        def probe() -> list[str]:
            return sorted(current_roles())

        app.add_api_route("/api/roles-probe", probe)
        return TestClient(
            app,
            headers={"User-Agent": "Mozilla/5.0", "Accept": VENDOR_MEDIA_TYPE},
        )

    yield _start
    get_settings.cache_clear()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _agent_token(client: TestClient, person: dict[str, str]) -> str:
    created = client.post(
        "/auth/tokens", json={"name": "laptop"}, headers=person
    )
    assert created.status_code == 201, created.text
    return created.json()["token"]


# ---------------------------------------------------------------------------
# Who gets in
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/api/me", "/kits/mcp"])
def test_unknown_callers_learn_how_to_sign_in(
    start: Callable[..., TestClient], provider: Any, path: str
) -> None:
    """Ensure the 401 names the metadata document and the scopes to request,
    without a token and with one for another application."""
    client = start(OAUTH_SCOPES="openid api://qm/access")
    foreign = _bearer(provider.keycloak_token(aud="other-application"))
    for headers in ({}, foreign):
        response = client.get(path, headers=headers)
        assert response.status_code == 401
        challenge = response.headers["WWW-Authenticate"]
        assert challenge.startswith("Bearer ")
        assert (
            'resource_metadata="https://x.example.com'
            '/.well-known/oauth-protected-resource"' in challenge
        )
        assert 'scope="openid api://qm/access"' in challenge


def test_browser_session_reaches_the_api_but_not_from_other_websites(
    start: Callable[..., TestClient], provider: Any
) -> None:
    """Ensure the cookie signs a person in, and a change needs the header
    that only the web UI can send."""
    client = start(SESSION_MAX_HOURS="1")
    person = provider.person(client, name="Ada")
    me = client.get("/api/me", headers=person)
    assert me.json()["label"] == "Ada"
    assert me.headers["Cache-Control"] == "no-store"

    cookie_only = {"Cookie": person["Cookie"]}
    body = {"user_agent": "script/1"}
    forged = client.post("/api/clients", headers=cookie_only, json=body)
    assert forged.status_code == 403
    allowed = client.post("/api/clients", headers=person, json=body)
    assert allowed.status_code == 201

    session = client.get("/auth/session", headers=person).json()
    ends = datetime.fromisoformat(session["expires_at"])
    assert ends <= datetime.now(UTC) + timedelta(hours=1)


def test_only_people_with_a_configured_role_get_in(
    start: Callable[..., TestClient], provider: Any
) -> None:
    """Ensure QM_SIGN_IN_ROLES keeps everybody else out of the API and the
    MCP endpoint, but no admin."""
    client = start(SIGN_IN_ROLES="staff, guest")

    def status(path: str, *roles: str) -> int:
        token = provider.keycloak_token(realm_access={"roles": list(roles)})
        return client.get(path, headers=_bearer(token)).status_code

    assert status("/api/me", "other") == 403
    assert status("/kits/mcp", "other") == 403
    assert status("/api/me", "guest") == 200
    assert status("/api/me", ADMIN) == 200


def test_agent_token_works_without_the_provider_and_is_no_admin(
    start: Callable[..., TestClient], provider: Any
) -> None:
    """Ensure an outage stops only the callers whose token must be checked
    with the provider, and says so instead of blaming the token."""
    client = start()
    person = provider.person(client, realm_access={"roles": [ADMIN]})
    agent = _bearer(_agent_token(client, person))
    provider.documents.clear()

    me = client.get("/api/me", headers=agent)
    assert (me.status_code, me.json()["admin"]) == (200, False)

    restarted = start()
    for path in ("/api/me", "/kits/mcp"):
        refused = restarted.get(
            path, headers=_bearer(provider.keycloak_token())
        )
        assert refused.status_code == 503
        assert "WWW-Authenticate" not in refused.headers


@pytest.mark.parametrize(("days", "status"), [(9, 200), (11, 401)])
def test_agent_token_rests_while_its_owner_is_away(
    start: Callable[..., TestClient], provider: Any, days: int, status: int
) -> None:
    """Ensure the configured number of days counts."""
    client = start(APP_TOKEN_MAX_ABSENCE_DAYS="10")
    agent = _bearer(_agent_token(client, provider.person(client)))
    with get_engine(get_settings().database_path).begin() as connection:
        connection.execute(
            text("UPDATE turnstile_account SET last_seen_at = :then"),
            {"then": f"{datetime.now(UTC) - timedelta(days=days):%F %T.%f}"},
        )
    assert client.get("/api/me", headers=agent).status_code == status


# ---------------------------------------------------------------------------
# As whom, with what roles
# ---------------------------------------------------------------------------


def test_user_is_recognised_by_the_configured_claim(
    start: Callable[..., TestClient], provider: Any
) -> None:
    """Ensure Entra users stay the same by their ``oid``, whatever the
    ``sub`` of one application is."""
    client = start(
        OIDC_ISSUER=provider.entra,
        OIDC_AUDIENCE=ENTRA_AUDIENCE,
        OIDC_USER_ID_CLAIM="oid",
    )
    ids = [
        client.get(
            "/api/me", headers=_bearer(provider.entra_token(**claims))
        ).json()["sub"]
        for claims in ({}, {"sub": "another"}, {"oid": "somebody-else"})
    ]
    assert ids[0] == ids[1] != ids[2]


@pytest.mark.parametrize(
    ("setting", "audience", "claims"),
    [
        pytest.param(
            None,
            "quartermaster",
            {
                "realm_access": {"roles": ["a"]},
                "resource_access": {
                    "quartermaster": {"roles": ["b"]},
                    "other-application": {"roles": ["ignored"]},
                },
                "roles": ["c"],
            },
            id="default",
        ),
        pytest.param(
            r"https://example\.com/roles",
            "quartermaster",
            {"https://example.com/roles": ["a", "b", "c"], "roles": ["x"]},
            id="escaped dot",
        ),
        pytest.param(
            "resource_access.{audience}.roles",
            "kits.example",
            {
                "resource_access": {
                    "kits.example": {"roles": ["a", "b", "c"]},
                    "kits": {"example": {"roles": ["ignored"]}},
                }
            },
            id="audience with a dot",
        ),
        pytest.param(
            '["first", "second.roles"]',
            "quartermaster",
            {"first": ["a", "b"], "second": {"roles": "c"}, "roles": ["x"]},
            id="JSON array",
        ),
    ],
)
def test_roles_are_read_from_the_configured_claims(
    start: Callable[..., TestClient],
    provider: Any,
    setting: str | None,
    audience: str,
    claims: dict[str, Any],
) -> None:
    """Ensure QM_ROLE_CLAIMS says where roles are, dots in keys included."""
    settings = {"ROLE_CLAIMS": setting} if setting else {}
    client = start(OIDC_AUDIENCE=audience, **settings)
    token = provider.keycloak_token(aud=audience, **claims)
    found = client.get("/api/roles-probe", headers=_bearer(token))
    assert found.json() == ["a", "b", "c"]


# ---------------------------------------------------------------------------
# Starting the server
# ---------------------------------------------------------------------------


def _settings(**values: Any) -> Settings:
    base = {
        "oidc_issuer": "",
        "oidc_audience": "",
        "oidc_client_id": "",
        "oidc_client_secret": "",
        "encryption_key": "",
    }
    return Settings(_env_file=None, **{**base, **values})


def test_incomplete_sign_in_names_every_missing_setting() -> None:
    """Ensure an operator learns all of them at once, and that a server
    without sign-in only needs the key."""
    with pytest.raises(SignInConfigurationError) as error:
        build_sign_in(_settings(oidc_audience="quartermaster"))
    for name in ("ISSUER", "CLIENT_ID", "CLIENT_SECRET"):
        assert f"QM_OIDC_{name}" in str(error.value)
    assert "QM_ENCRYPTION_KEY" in str(error.value)
    assert "QM_OIDC_AUDIENCE" not in str(error.value)

    with pytest.raises(SignInConfigurationError) as error:
        build_sign_in(_settings(auth_disabled=True))
    assert "QM_OIDC" not in str(error.value)


@pytest.mark.parametrize(
    ("wrong", "message"),
    [
        ({"encryption_key": "c2hvcnQ="}, "QM_ENCRYPTION_KEY must be 32"),
        ({"role_claims": ["realm_access..roles"]}, "empty key"),
        ({"extra_ca_certs": __file__}, "PEM certificate"),
    ],
)
def test_unusable_sign_in_stops_the_server(
    wrong: dict[str, Any], message: str
) -> None:
    """Ensure a mistake shows at startup, not when somebody signs in."""
    working = {
        "oidc_issuer": "https://auth.example.com",
        "oidc_audience": "quartermaster",
        "oidc_client_id": "web",
        "oidc_client_secret": "s",
        "encryption_key": base64.urlsafe_b64encode(bytes(32)).decode(),
    }
    build_sign_in(_settings(**working))
    with pytest.raises(SignInConfigurationError, match=message):
        build_sign_in(_settings(**{**working, **wrong}))


def test_each_library_gets_its_own_key() -> None:
    """Ensure one library cannot read the secrets of another."""
    key = base64.urlsafe_b64encode(bytes(32)).decode()
    derived = {derived_key(SecretStr(key), p) for p in ("one", "two", "two")}
    assert len(derived | {key}) == 3


def test_server_creates_its_database_before_it_serves(
    start: Callable[..., TestClient], tmp_path: Path
) -> None:
    """Ensure a new deployment can sign people in at once, and a database
    that cannot be created stops the startup."""
    blocked = tmp_path / "file"
    blocked.touch()
    broken = start(DATABASE_PATH=str(blocked / "qm.db"))
    with pytest.raises(OSError), broken:
        pass

    path = tmp_path / "new" / "qm.db"
    with start(DATABASE_PATH=str(path)) as client:
        assert path.is_file()
        assert client.get("/auth/session").json()["signed_in"] is False


# ---------------------------------------------------------------------------
# What MCP clients and probes read
# ---------------------------------------------------------------------------


def test_oauth_metadata_comes_from_discovery(
    start: Callable[..., TestClient], provider: Any
) -> None:
    """Ensure clients are sent to the endpoints the provider publishes."""
    client = start(OIDC_ISSUER=provider.entra)
    body = client.get("/.well-known/oauth-authorization-server").json()
    assert body["token_endpoint"].endswith("/oauth2/v2.0/token")
    assert "registration_endpoint" not in body
    resource = client.get("/.well-known/oauth-protected-resource/kits/mcp")
    assert resource.json()["authorization_servers"] == [provider.entra]


@pytest.mark.parametrize("answer", [None, {"issuer": "https://evil.example"}])
def test_unusable_metadata_answers_503_and_degrades_health(
    start: Callable[..., TestClient],
    provider: Any,
    answer: dict[str, str] | None,
) -> None:
    """Ensure clients never get metadata of another issuer, and an operator
    sees an outage without the server being restarted."""
    client = start()
    good = provider.documents[METADATA]
    provider.documents[METADATA] = answer and {**good, **answer}
    document = client.get("/.well-known/oauth-authorization-server")
    assert document.status_code == 503
    health = client.get("/healthz")
    assert (health.status_code, health.json()["status"]) == (200, "degraded")

    provider.documents[METADATA] = good
    assert client.get("/healthz").json()["status"] == "ok"


def test_server_without_sign_in_advertises_none(
    start: Callable[..., TestClient],
) -> None:
    """Ensure agents are told to connect without a token."""
    client = start(
        AUTH_DISABLED="true", RESOURCE_BASE_URL="http://testserver:8000"
    )
    connect = client.get("/api/integration").json()
    assert connect["auth_disabled"] is True
    assert connect["oidc_issuer"] is None
    assert connect["mcp_url"] == "http://testserver:8000/kits/mcp"
    path = "/.well-known/oauth-protected-resource"
    assert client.get(path).status_code == 404
    assert client.get("/auth/session").json()["fixed_user"] is True


def test_connect_page_learns_the_client_for_agents(
    start: Callable[..., TestClient], provider: Any
) -> None:
    """Ensure agents are given their own client id, not that of the web UI."""
    client = start(MCP_CLIENT_ID="agents")
    body = client.get(
        "/api/integration", headers=_bearer(provider.keycloak_token())
    ).json()
    assert body["mcp_client_id"] == "agents"
    assert body["oidc_issuer"] == provider.keycloak
    assert body["agents_md_block"].startswith("## Quartermaster")
    assert "quartermaster-web" not in body.values()
