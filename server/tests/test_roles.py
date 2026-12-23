"""
Tests for the roles a caller gets from their token.

They run the real middleware against a local identity provider whose tokens
have the layout of Keycloak and Microsoft Entra ID.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import JWTAuthMiddleware, NoAuthMiddleware
from app.config import Settings
from app.dev_auth import mint_dev_token
from app.identity import current_roles
from app.identity_middleware import IdentityMiddleware

ENTRA_AUDIENCE = "11111111-aaaa-bbbb-cccc-222222222222"
DEV_SECRET = "dev-shared-secret-0123456789-abcdefghij"


def _settings(**overrides: Any) -> Settings:
    base = {
        "_env_file": None,
        "resource_base_url": "https://x.example.com",
        "kits_root": Path("/tmp"),
        "oidc_audience": "quartermaster",
        "oidc_issuer": "https://auth.example.com",
        "app_tokens_path": Path("/nonexistent/tokens.json"),
    }
    return Settings(**{**base, **overrides})


def _client(settings: Settings) -> TestClient:
    """Build an app behind the auth middleware that echoes the roles."""
    app = FastAPI()

    @app.get("/api/roles-probe")
    def probe() -> list[str]:
        return sorted(current_roles())

    auth = NoAuthMiddleware if settings.auth_disabled else JWTAuthMiddleware
    app.add_middleware(IdentityMiddleware)
    app.add_middleware(auth, settings=settings)
    return TestClient(app)


def _roles(settings: Settings, token: str) -> list[str]:
    response = _client(settings).get(
        "/api/roles-probe", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _keycloak(provider: Any, **overrides: Any) -> Settings:
    return _settings(oidc_issuer=provider.keycloak, **overrides)


def test_keycloak_realm_and_own_client_roles_are_merged(provider: Any) -> None:
    """Ensure roles of the realm and of our own client count, others do not."""
    token = provider.keycloak_token(
        realm_access={"roles": ["offline_access", "team-design"]},
        resource_access={
            "quartermaster": {"roles": ["ai-skill-editor"]},
            "account": {"roles": ["manage-account"]},
            "other-application": {"roles": ["ai-skill-admin"]},
        },
    )
    assert _roles(_keycloak(provider), token) == [
        "ai-skill-editor",
        "offline_access",
        "team-design",
    ]


def test_entra_app_roles_are_read(provider: Any) -> None:
    """Ensure an Entra user gets the app roles of the ``roles`` claim."""
    settings = _settings(
        oidc_issuer=provider.entra,
        oidc_audience=ENTRA_AUDIENCE,
        oidc_user_id_claim="oid",
    )
    token = provider.entra_token(roles=["ai-skill-admin", "Team.Design"])
    assert _roles(settings, token) == ["Team.Design", "ai-skill-admin"]


@pytest.mark.parametrize(
    ("claims", "expected"),
    [
        pytest.param({}, [], id="no role claims"),
        pytest.param({"realm_access": ["admin"]}, [], id="list, not table"),
        pytest.param({"realm_access": "roles"}, [], id="text, not table"),
        pytest.param({"realm_access": {"roles": None}}, [], id="null"),
        pytest.param({"roles": {"admin": True}}, [], id="table, not list"),
        pytest.param({"roles": 7}, [], id="number"),
        pytest.param({"roles": ["a", 1, None, "", ["b"]]}, ["a"], id="mixed"),
        pytest.param({"roles": "one role"}, ["one role"], id="single string"),
    ],
)
def test_malformed_role_claims_grant_nothing(
    provider: Any, claims: dict[str, Any], expected: list[str]
) -> None:
    """Ensure only names count and a malformed claim is no server error."""
    token = provider.keycloak_token(**claims)
    assert _roles(_keycloak(provider), token) == expected


@pytest.mark.parametrize(
    ("setting", "audience", "claims"),
    [
        pytest.param(
            r"https://example\.com/roles",
            "quartermaster",
            {"https://example.com/roles": ["a"], "roles": ["ignored"]},
            id="escaped dot",
        ),
        pytest.param(
            "resource_access.{audience}.roles",
            "kits.example",
            {
                "resource_access": {
                    "kits.example": {"roles": ["a"]},
                    "kits": {"example": {"roles": ["ignored"]}},
                }
            },
            id="audience with a dot",
        ),
        pytest.param(
            '["first", "second.roles"]',
            "quartermaster",
            {"first": ["a"], "second": {"roles": ["a"]}, "roles": ["ignored"]},
            id="JSON array",
        ),
    ],
)
def test_configured_claims_replace_the_default(
    provider: Any,
    monkeypatch: pytest.MonkeyPatch,
    setting: str,
    audience: str,
    claims: dict[str, Any],
) -> None:
    """Ensure QM_ROLE_CLAIMS says where roles are, dots in keys included."""
    monkeypatch.setenv("QM_ROLE_CLAIMS", setting)
    token = provider.keycloak_token(aud=audience, **claims)
    settings = _keycloak(provider, oidc_audience=audience)
    assert _roles(settings, token) == ["a"]


@pytest.mark.parametrize("value", ["", "realm_access..roles", '["a"'])
def test_unusable_role_claims_stop_startup(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """Ensure a mistake in QM_ROLE_CLAIMS cannot silently drop all roles."""
    monkeypatch.setenv("QM_ROLE_CLAIMS", value)
    with pytest.raises(ValidationError, match="role_claims"):
        _settings()


def test_fixed_header_client_gets_the_roles_of_its_token(
    provider: Any,
) -> None:
    """Ensure a client signing in with a secret has its own token's roles."""
    issued = provider.keycloak_token(realm_access={"roles": ["team-design"]})
    provider.token_response = (200, {"access_token": issued})
    client = _client(_keycloak(provider, copilot_auth_enabled=True))
    response = client.get(
        "/api/roles-probe",
        headers={"X-Client-Id": "agent", "X-Client-Secret": "s"},
    )
    assert response.json() == ["team-design"]


@pytest.mark.parametrize(
    ("setting", "expected"),
    [
        pytest.param(None, ["ai-skill-editor", "boss"], id="unset: all"),
        pytest.param("team-design,x", ["team-design", "x"], id="configured"),
        pytest.param("", [], id="empty: none"),
    ],
)
def test_dev_token_roles(
    monkeypatch: pytest.MonkeyPatch,
    setting: str | None,
    expected: list[str],
) -> None:
    """Ensure dev tokens carry QM_DEV_ROLES, wherever roles are read from."""
    monkeypatch.setenv("QM_ROLE_CLAIMS", "a.{audience}.b")
    if setting is not None:
        monkeypatch.setenv("QM_DEV_ROLES", setting)
    settings = _settings(admin_role="boss", dev_shared_secret=DEV_SECRET)
    assert _roles(settings, mint_dev_token(settings)) == expected


def test_local_operator_holds_every_role() -> None:
    """Ensure the caller of an auth-less server has all configured roles."""
    settings = _settings(auth_disabled=True, admin_role="boss")
    response = _client(settings).get("/api/roles-probe")
    assert response.json() == ["ai-skill-editor", "boss"]
