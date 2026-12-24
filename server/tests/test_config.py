"""Tests for Settings validation, focused on auth-less mode.

``QM_AUTH_DISABLED`` relaxes the otherwise-required identity provider settings
so a trusted deployment can run without an IdP. With auth on (the default),
missing settings are a loud startup error.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.fixture(autouse=True)
def _no_session_idp_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Drop conftest's session-wide IdP defaults; each test sets its own."""
    for name in ("QM_OIDC_ISSUER", "QM_OIDC_AUDIENCE"):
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


def test_auth_disabled_allows_missing_provider() -> None:
    """Ensure a trusted auth-less deployment needs no identity provider."""
    settings = _settings(auth_disabled=True)
    assert settings.oidc_issuer == ""


@pytest.mark.parametrize(
    "present",
    [
        {},
        {"oidc_issuer": "https://auth.example.com"},
        {"oidc_audience": "quartermaster"},
    ],
)
def test_auth_enabled_requires_issuer_and_audience(
    present: dict[str, str],
) -> None:
    """Ensure neither the issuer nor the audience can be left out."""
    with pytest.raises(ValidationError, match="QM_OIDC_ISSUER.*_AUDIENCE"):
        _settings(**present)


def test_old_keycloak_environment_names_the_new_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure a deployment with only the old variables fails with a hint."""
    monkeypatch.setenv("QM_KEYCLOAK_URL", "https://auth.example.com")
    monkeypatch.setenv("QM_KEYCLOAK_REALM", "master")
    with pytest.raises(ValidationError, match="QM_OIDC_ISSUER"):
        _settings()


def test_old_setting_in_env_file_names_the_new_one(tmp_path: Path) -> None:
    """Ensure an old key left in a ``.env`` file names its replacement."""
    env_file = tmp_path / ".env"
    env_file.write_text("QM_WEBUI_KEYCLOAK_CLIENT_ID=ui\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="QM_WEBUI_OIDC_CLIENT_ID"):
        _settings(_env_file=env_file)


@pytest.mark.parametrize("source", ["environment", "env file"])
@pytest.mark.parametrize(
    ("removed", "replacement"),
    [
        ("QM_INITIAL_EDITORS", "QM_ADMIN_ROLE"),
        ("QM_ROLE_STORE_PATH", "QM_ROLE_CLAIMS"),
    ],
)
def test_removed_role_setting_names_the_new_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    removed: str,
    replacement: str,
) -> None:
    """Ensure editors named the old way are not silently locked out."""
    env_file = tmp_path / ".env"
    env_file.touch()
    if source == "environment":
        monkeypatch.setenv(removed, "x")
    else:
        env_file.write_text(f"{removed}=x\n", encoding="utf-8")
    with pytest.raises(ValidationError, match=replacement):
        _settings(auth_disabled=True, _env_file=env_file)


@pytest.mark.parametrize(
    "value", ["openid api://qm/use", '["openid", "api://qm/use"]']
)
def test_oauth_scopes_accept_spaces_or_json(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """Ensure the documented space-separated form works, and JSON still does."""
    monkeypatch.setenv("QM_OAUTH_SCOPES", value)
    settings = _settings(auth_disabled=True)
    assert settings.oauth_scopes == ["openid", "api://qm/use"]


def test_auth_disabled_defaults_off() -> None:
    settings = _settings(
        oidc_issuer="https://auth.example.com/realms/master",
        oidc_audience="quartermaster",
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
