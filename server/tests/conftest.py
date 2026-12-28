"""Shared pytest fixtures and test-session environment setup."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import prepare_database
from tests.space_people import Person

# The kit catalog is external and QM_KITS_ROOT is required (no in-repo
# fallback). app.main builds the app, which
# needs QM_KITS_ROOT, at import time, so provide a throwaway catalog dir for
# the whole session before any test module imports the app. Individual
# tests still override QM_KITS_ROOT via monkeypatch as needed.
os.environ.setdefault(
    "QM_KITS_ROOT", tempfile.mkdtemp(prefix="quartermaster-test-kits-")
)
# create_app() refuses to start on invalid settings, so the session needs a
# minimal valid configuration (placeholder IdP; nothing contacts it).
os.environ.setdefault("QM_OIDC_ISSUER", "https://auth.example.test")
os.environ.setdefault("QM_OIDC_AUDIENCE", "test")
os.environ.setdefault("QM_OIDC_CLIENT_ID", "quartermaster-web")
os.environ.setdefault("QM_OIDC_CLIENT_SECRET", "s3cret")
os.environ.setdefault(
    "QM_ENCRYPTION_KEY", base64.urlsafe_b64encode(bytes(32)).decode()
)
os.environ.setdefault(
    "QM_DATABASE_PATH", f"{tempfile.mkdtemp(prefix='quartermaster-test-')}/db"
)
os.environ.setdefault("QM_RESOURCE_BASE_URL", "http://localhost:8000")
# It is a process of its own, and asks a port that no test serves.
os.environ.setdefault("QM_BUILT_IN_RUNNER", "false")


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
        # What the next request for tokens gets.
        self.tokens: dict[str, str] = {}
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

    def person(self, client: TestClient, **claims: Any) -> dict[str, str]:
        """
        Sign a user in at the application, as their browser would.

        :param client: A client of the application.
        :param claims: Claims of their token, as for :meth:`keycloak_token`.
        :returns: The headers their browser sends from then on.
        """
        login = client.get("/auth/login", follow_redirects=False)
        asked = parse_qs(urlsplit(login.headers["location"]).query)
        own = {"aud": asked["client_id"][0], "nonce": asked["nonce"][0]}
        self.tokens = {
            "access_token": self.keycloak_token(**claims),
            "id_token": self.keycloak_token(**{**claims, **own}),
            "refresh_token": "refresh",
        }
        back = client.get(
            "/auth/callback",
            params={"code": "code", "state": asked["state"][0]},
            headers={"Cookie": login.headers["set-cookie"].partition(";")[0]},
        )
        assert back.status_code == 200, back.text
        cookie = back.headers["set-cookie"].partition(";")[0]
        return {"Cookie": cookie, "X-CSRF-Protection": "1"}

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
def provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[FakeProvider]:
    """
    Run a :class:`FakeProvider` on a local port, with an empty database.

    The application creates the database when it starts to serve, which a
    ``TestClient`` outside of a ``with`` block never does.
    """
    database = tmp_path / "database" / "quartermaster.db"
    monkeypatch.setenv("QM_DATABASE_PATH", str(database))
    prepare_database(database)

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
            self.rfile.read(length)
            self._send(200, idp.tokens)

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
    (tmp_path / "prompts").mkdir()
    for key, value in {
        "OIDC_ISSUER": provider.keycloak,
        "OIDC_AUDIENCE": "quartermaster",
        "KITS_ROOT": str(tmp_path / "kits"),
        "PRIVATE_KITS_ROOT": str(tmp_path / "private-kits"),
        "PROMPTS_ROOT": str(tmp_path / "prompts"),
        "PRIVATE_PROMPTS_ROOT": str(tmp_path / "private-prompts"),
        "METRICS_LOCAL_DB_PATH": str(tmp_path / "metrics.db"),
        "EMBEDDINGS_ENABLED": "false",
        "WEBUI_DIST": "/nonexistent",
    }.items():
        monkeypatch.setenv(f"QM_{key}", value)
    from app.config import get_settings
    from app.main import create_app

    get_settings.cache_clear()
    yield create_app()
    get_settings.cache_clear()


@pytest.fixture()
def person(full_app: FastAPI, provider: Any) -> Callable[..., Person]:
    """``person(name, *roles)`` signs somebody in."""
    return lambda name, *roles: Person(full_app, provider, name, *roles)
