"""Shared pytest fixtures and test-session environment setup."""

from __future__ import annotations

import json
import os
import tempfile
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI

# The kit catalog is external and QM_KITS_ROOT is required (no in-repo
# fallback). app.main builds the app — including the /dav mount, which
# reads QM_KITS_ROOT — at import time, so provide a throwaway catalog dir for
# the whole session before any test module imports the app. Individual
# tests still override QM_KITS_ROOT via monkeypatch as needed.
os.environ.setdefault(
    "QM_KITS_ROOT", tempfile.mkdtemp(prefix="quartermaster-test-kits-")
)
# create_app() refuses to start on invalid settings, so the session needs a
# minimal valid configuration (placeholder IdP; nothing contacts it).
os.environ.setdefault("QM_OIDC_ISSUER", "https://auth.example.test")
os.environ.setdefault("QM_OIDC_AUDIENCE", "test")
os.environ.setdefault("QM_RESOURCE_BASE_URL", "http://localhost:8000")


_SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
TENANT = "72f988bf-86f1-41af-91ab-2d7cd011db47"


class FakeProvider:
    """
    A local identity provider serving discovery documents, keys and tokens.

    ``entra`` and ``keycloak`` are issuers whose metadata and tokens have the
    layout those products use. Set ``documents[path]`` to change a response.
    """

    def __init__(self, origin: str) -> None:
        self.entra = f"{origin}/{TENANT}/v2.0"
        self.keycloak = f"{origin}/realms/acme"
        jwk = json.loads(
            jwt.algorithms.RSAAlgorithm.to_jwk(_SIGNING_KEY.public_key())
        )
        keys = {"keys": [{**jwk, "use": "sig", "kid": "key-1"}]}
        oauth = f"{origin}/{TENANT}/oauth2/v2.0"
        connect = f"{self.keycloak}/protocol/openid-connect"
        # What the next client_credentials request gets: status and body.
        self.token_response: tuple[int, dict[str, Any]] = (401, {})
        self.token_requests: list[str] = []
        self.documents: dict[str, dict[str, Any]] = {
            f"/{TENANT}/v2.0/.well-known/openid-configuration": {
                "issuer": self.entra,
                "authorization_endpoint": f"{oauth}/authorize",
                "token_endpoint": f"{oauth}/token",
                "jwks_uri": f"{origin}/{TENANT}/discovery/v2.0/keys",
                "subject_types_supported": ["pairwise"],
            },
            f"/{TENANT}/discovery/v2.0/keys": keys,
            "/realms/acme/.well-known/openid-configuration": {
                "issuer": self.keycloak,
                "authorization_endpoint": f"{connect}/auth",
                "token_endpoint": f"{connect}/token",
                "jwks_uri": f"{connect}/certs",
                "code_challenge_methods_supported": ["plain", "S256"],
            },
            "/realms/acme/protocol/openid-connect/certs": keys,
        }

    @staticmethod
    def sign(claims: dict[str, Any], key: Any = _SIGNING_KEY) -> str:
        """Sign *claims* as an RS256 access token valid for five minutes."""
        now = int(time.time())
        return jwt.encode(
            {"iat": now, "exp": now + 300, **claims},
            key,
            algorithm="RS256",
            headers={"kid": "key-1"},
        )

    def entra_token(self, **claims: Any) -> str:
        """Return an access token with the claims of an Entra v2.0 token."""
        return self.sign(
            {
                "iss": self.entra,
                "aud": "11111111-aaaa-bbbb-cccc-222222222222",
                "azp": "33333333-aaaa-bbbb-cccc-444444444444",
                "oid": "aaaaaaaa-0000-1111-2222-bbbbbbbbbbbb",
                "sub": "pairwise-subject-of-this-app",
                "preferred_username": "ada@example.com",
                "scp": "access",
                "tid": TENANT,
                "ver": "2.0",
                **claims,
            }
        )

    def keycloak_token(self, **claims: Any) -> str:
        """Return an access token with the claims of a Keycloak token."""
        return self.sign(
            {
                "iss": self.keycloak,
                "aud": ["quartermaster", "account"],
                "azp": "quartermaster-webui",
                "sub": "5f0d2f0e-9c3f-4f5e-8f43-0c6b0f2f9a11",
                "typ": "Bearer",
                "preferred_username": "ada",
                "scope": "openid profile email",
                **claims,
            }
        )


@pytest.fixture
def provider() -> Iterator[FakeProvider]:
    """Run a :class:`FakeProvider` on a local port."""

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: dict[str, Any]) -> None:
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self) -> None:
            body = idp.documents.get(self.path)
            self._send(200 if body else 404, body or {})

        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            idp.token_requests.append(self.rfile.read(length).decode())
            self._send(*idp.token_response)

        def log_message(self, *_args: object) -> None:
            """Keep the test output clean."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    idp = FakeProvider(f"http://127.0.0.1:{server.server_port}")
    Thread(target=server.serve_forever, daemon=True).start()
    yield idp
    server.shutdown()
    server.server_close()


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
    from app.config import get_settings
    from app.main import create_app

    get_settings.cache_clear()
    yield create_app()
    get_settings.cache_clear()
