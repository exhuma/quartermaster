"""Tests for discovery and token validation against an OIDC provider.

They run the real middleware against a local provider whose metadata and
tokens have the layout of Microsoft Entra ID and Keycloak.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.auth import JWTAuthMiddleware
from app.config import Settings, get_settings

ENTRA_AUDIENCE = "11111111-aaaa-bbbb-cccc-222222222222"


def _client(**settings: Any) -> TestClient:
    """Build an app behind the auth middleware that echoes the caller."""
    app = FastAPI()

    @app.get("/api/whoami")
    async def whoami(request: Request) -> dict[str, str]:
        return {"user": request.state.auth_sub}

    app.add_middleware(
        JWTAuthMiddleware,
        settings=Settings(
            _env_file=None,
            app_tokens_path=Path("/nonexistent/tokens.json"),
            **settings,
        ),
    )
    return TestClient(app)


def _keycloak(provider: Any, **settings: Any) -> TestClient:
    return _client(
        oidc_issuer=provider.keycloak,
        oidc_audience="quartermaster",
        **settings,
    )


def _entra(provider: Any, **settings: Any) -> TestClient:
    return _client(
        oidc_issuer=provider.entra,
        oidc_audience=ENTRA_AUDIENCE,
        oidc_user_id_claim="oid",
        **settings,
    )


def _get(client: TestClient, token: str) -> Any:
    return client.get(
        "/api/whoami", headers={"Authorization": f"Bearer {token}"}
    )


def test_keycloak_user_is_identified_by_sub(provider: Any) -> None:
    """Ensure a Keycloak user keeps the ``sub`` as id by default."""
    response = _get(_keycloak(provider), provider.keycloak_token())
    assert response.json() == {"user": "5f0d2f0e-9c3f-4f5e-8f43-0c6b0f2f9a11"}


def test_entra_user_is_identified_by_oid(provider: Any) -> None:
    """Ensure an Entra user is identified by the configured ``oid`` claim."""
    response = _get(_entra(provider), provider.entra_token())
    assert response.json() == {"user": "aaaaaaaa-0000-1111-2222-bbbbbbbbbbbb"}


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param({"aud": "other-application"}, id="other application"),
        pytest.param({"aud": None}, id="no audience"),
        pytest.param({"iss": "https://evil.example.com"}, id="wrong issuer"),
        pytest.param({"exp": int(time.time()) - 60}, id="expired"),
        pytest.param({"exp": None}, id="never expires"),
        pytest.param({"oid": None}, id="no user id"),
        pytest.param({"oid": ""}, id="empty user id"),
    ],
)
def test_unacceptable_token_is_rejected(
    provider: Any, claims: dict[str, Any]
) -> None:
    """Ensure a signed token is still rejected for any of these reasons."""
    response = _get(_entra(provider), provider.entra_token(**claims))
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("claims", "reason"),
    [
        pytest.param({"aud": "other"}, "audience", id="audience"),
        pytest.param({"iss": "https://evil.example.com"}, "issuer", id="iss"),
        pytest.param({"exp": int(time.time()) - 60}, "expired", id="expired"),
    ],
)
def test_rejected_token_is_logged_with_the_reason(
    provider: Any,
    caplog: pytest.LogCaptureFixture,
    claims: dict[str, Any],
    reason: str,
) -> None:
    """Ensure an operator can see why a token was rejected."""
    with caplog.at_level("INFO", logger="app.auth"):
        _get(_entra(provider), provider.entra_token(**claims))
    assert reason in caplog.text


def test_token_signed_with_another_key_is_rejected(provider: Any) -> None:
    """Ensure only the provider's own keys are trusted."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    claims = {
        "iss": provider.keycloak,
        "aud": "quartermaster",
        "sub": "mallory",
    }
    response = _get(_keycloak(provider), provider.sign(claims, key))
    assert response.status_code == 401


def test_metadata_of_another_issuer_is_not_trusted(provider: Any) -> None:
    """Ensure keys are not taken from metadata naming another issuer."""
    path = "/realms/acme/.well-known/openid-configuration"
    provider.documents[path]["issuer"] = "https://evil.example.com"
    response = _get(_keycloak(provider), provider.keycloak_token())
    assert response.status_code == 503


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(
            "/realms/acme/.well-known/openid-configuration", id="metadata"
        ),
        pytest.param(
            "/realms/acme/protocol/openid-connect/certs", id="signing keys"
        ),
    ],
)
@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(None, id="error status"),
        pytest.param({"status": "maintenance"}, id="other document"),
    ],
)
def test_outage_answers_503_until_the_provider_is_back(
    provider: Any, path: str, answer: dict[str, Any] | None
) -> None:
    """Ensure an outage admits nobody but does not blame the token."""
    document = provider.documents[path]
    provider.documents[path] = answer
    client = _keycloak(provider)
    response = _get(client, provider.keycloak_token())
    assert response.status_code == 503
    assert "WWW-Authenticate" not in response.headers

    provider.documents[path] = document
    assert _get(client, provider.keycloak_token()).status_code == 200


def test_token_with_an_unknown_key_id_is_rejected(provider: Any) -> None:
    """Ensure a key the provider does not publish is the token's fault."""
    token = jwt.encode(
        {"iss": provider.keycloak, "aud": "quartermaster", "sub": "mallory"},
        rsa.generate_private_key(public_exponent=65537, key_size=2048),
        algorithm="RS256",
        headers={"kid": "key-2"},
    )
    assert _get(_keycloak(provider), token).status_code == 401


def test_challenge_names_the_scopes_to_request(provider: Any) -> None:
    """Ensure MCP clients learn the scope Entra needs for a usable token."""
    client = _entra(provider, oauth_scopes=["openid", "api://qm/access"])
    challenge = client.get("/api/whoami").headers["WWW-Authenticate"]
    assert 'scope="openid api://qm/access"' in challenge


def _fixed_headers(client: TestClient) -> Any:
    return client.get(
        "/api/whoami",
        headers={"X-Client-Id": "copilot", "X-Client-Secret": "s3cret"},
    )


def test_fixed_headers_send_the_configured_scope(provider: Any) -> None:
    """Ensure Entra gets the scope it requires for client credentials."""
    provider.token_response = (200, {"access_token": provider.entra_token()})
    client = _entra(
        provider, copilot_auth_enabled=True, copilot_auth_scope="api://qm/all"
    )
    assert _fixed_headers(client).json() == {"user": "copilot"}
    assert "scope=api%3A%2F%2Fqm%2Fall" in provider.token_requests[0]


def test_fixed_headers_of_another_application_are_rejected(
    provider: Any,
) -> None:
    """Ensure a client whose token is not for this server gets no access."""
    token = provider.keycloak_token(aud="other-application")
    provider.token_response = (200, {"access_token": token})
    client = _keycloak(provider, copilot_auth_enabled=True)
    assert _fixed_headers(client).status_code == 401


def test_fixed_headers_get_503_without_signing_keys(provider: Any) -> None:
    """Ensure the issued token is not rejected when it cannot be checked."""
    provider.token_response = (200, {"access_token": provider.keycloak_token()})
    del provider.documents["/realms/acme/protocol/openid-connect/certs"]
    client = _keycloak(provider, copilot_auth_enabled=True)
    assert _fixed_headers(client).status_code == 503


@pytest.fixture
def server(
    provider: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> TestClient:
    """Build the full application against the Entra-shaped provider."""
    monkeypatch.setenv("QM_OIDC_ISSUER", provider.entra)
    monkeypatch.setenv("QM_OIDC_AUDIENCE", ENTRA_AUDIENCE)
    monkeypatch.setenv("QM_OAUTH_SCOPES", f"openid api://{ENTRA_AUDIENCE}/use")
    monkeypatch.setenv("QM_WEBUI_DIST", str(tmp_path))
    get_settings.cache_clear()
    from app.main import create_app

    yield TestClient(create_app())
    get_settings.cache_clear()


def test_oauth_metadata_comes_from_discovery(
    provider: Any, server: TestClient
) -> None:
    """Ensure clients are sent to the endpoints the provider publishes."""
    body = server.get("/.well-known/oauth-authorization-server").json()
    assert body["token_endpoint"].endswith("/oauth2/v2.0/token")
    assert "registration_endpoint" not in body
    resource = server.get("/.well-known/oauth-protected-resource/kits/mcp")
    assert resource.json()["authorization_servers"] == [provider.entra]


def test_oauth_metadata_reports_an_outage(
    provider: Any, server: TestClient
) -> None:
    """Ensure the document answers 503 while the provider is unreachable."""
    provider.documents.clear()
    response = server.get("/.well-known/oauth-authorization-server")
    assert response.status_code == 503


def test_health_is_degraded_while_the_provider_is_unreachable(
    provider: Any, server: TestClient
) -> None:
    """Ensure an unreachable provider degrades health without failing it."""
    assert server.get("/healthz").json()["status"] == "ok"
    provider.documents.clear()
    response = server.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
