"""Tests for Settings validation, focused on auth-less mode.

``QM_AUTH_DISABLED`` relaxes the otherwise-required Keycloak configuration so a
trusted deployment can run without an IdP. These tests pin that contract: with
auth off, Keycloak may be absent and the computed Keycloak URLs collapse to
empty strings; with auth on (the default), missing Keycloak config is a loud
startup error.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.fixture(autouse=True)
def _no_session_idp_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Drop conftest's session-wide IdP defaults; each test sets its own."""
    for name in ("QM_KEYCLOAK_URL", "QM_KEYCLOAK_REALM"):
        monkeypatch.delenv(name, raising=False)


def _settings(**overrides: object) -> Settings:
    """Build Settings ignoring the repo ``.env`` so the test env is explicit."""
    base: dict[str, object] = {
        "_env_file": None,
        "resource_base_url": "http://localhost:8000",
        "kits_root": Path("/tmp"),
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_auth_disabled_allows_missing_keycloak() -> None:
    settings = _settings(auth_disabled=True)
    assert settings.auth_disabled is True
    assert settings.keycloak_url is None
    assert settings.keycloak_realm is None
    # Computed Keycloak URLs degrade to empty strings, never build from None.
    assert settings.jwks_url == ""
    assert settings.keycloak_issuer == ""
    assert settings.authorization_endpoint == ""
    assert settings.token_endpoint == ""


def test_auth_enabled_requires_keycloak() -> None:
    with pytest.raises(ValidationError) as excinfo:
        _settings(auth_disabled=False)
    assert "QM_KEYCLOAK_URL" in str(excinfo.value)


def test_auth_enabled_with_keycloak_builds_urls() -> None:
    settings = _settings(
        auth_disabled=False,
        keycloak_url="https://auth.example.com",
        keycloak_realm="master",
    )
    assert settings.jwks_url.startswith(
        "https://auth.example.com/realms/master"
    )
    assert settings.keycloak_issuer == "https://auth.example.com/realms/master"


def test_auth_disabled_defaults_off() -> None:
    settings = _settings(
        keycloak_url="https://auth.example.com",
        keycloak_realm="master",
    )
    assert settings.auth_disabled is False


@pytest.mark.parametrize(
    "field",
    [
        "pin_profiles_file",
        "version_policy_file",
        "mcp_instructions_file",
        "known_tools_file",
    ],
)
def test_blank_optional_path_is_unset(field: str) -> None:
    """Ensure an empty ``QM_*_FILE=`` value means unset, not the cwd."""
    settings = _settings(auth_disabled=True, **{field: ""})
    assert getattr(settings, field) is None


def test_known_tools_file_is_parsed_at_startup(tmp_path: Path) -> None:
    """Ensure the known-tools file lists IDs, skipping comments and blanks."""
    path = tmp_path / "tools.txt"
    path.write_text("# mail\nmail.send\n\n  files/read  \n", encoding="utf-8")
    settings = _settings(auth_disabled=True, known_tools_file=path)
    assert settings.known_tools == frozenset({"mail.send", "files/read"})


def test_known_tools_is_none_when_unset() -> None:
    """Ensure no file means no check."""
    assert _settings(auth_disabled=True).known_tools is None


def test_missing_known_tools_file_stops_startup(tmp_path: Path) -> None:
    """Ensure a missing known-tools file fails settings validation."""
    with pytest.raises(ValueError, match="QM_KNOWN_TOOLS_FILE"):
        _settings(auth_disabled=True, known_tools_file=tmp_path / "nope.txt")
