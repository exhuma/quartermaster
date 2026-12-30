"""Tests for the validation of the settings."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings


def _settings(**overrides: object) -> Settings:
    """Build Settings ignoring the repo ``.env`` so the test env is explicit."""
    base: dict[str, object] = {
        "_env_file": None,
        "resource_base_url": "http://localhost:8000",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_an_old_environment_names_all_removed_settings_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure one failed start shows what to remove, and no values."""
    monkeypatch.setenv("QM_KEYCLOAK_URL", "https://auth.example.com")
    monkeypatch.setenv("QM_DAV_REQUIRE_TLS", "true")
    with pytest.raises(ValidationError) as failure:
        _settings()
    message = str(failure.value)
    assert "QM_KEYCLOAK_URL (use QM_OIDC_ISSUER)" in message
    assert "QM_DAV_REQUIRE_TLS" in message
    assert "input_value" not in message


def test_a_list_without_names_is_a_mistake(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure a leftover comma does not let everybody in."""
    monkeypatch.setenv("QM_SIGN_IN_ROLES", " , ")
    with pytest.raises(ValidationError, match="names nothing"):
        _settings()


@pytest.mark.parametrize("source", ["environment", "env file"])
@pytest.mark.parametrize(
    ("removed", "replacement"),
    [
        ("QM_INITIAL_EDITORS", "QM_ADMIN_ROLE"),
        ("QM_ROLE_STORE_PATH", "QM_ROLE_CLAIMS"),
        ("QM_TLS_INSECURE_SKIP_VERIFY", "QM_EXTRA_CA_CERTS"),
        ("QM_KIT_LAYERS_FILE", "sources of a space"),
        ("QM_PROMPTS_ROOT", "sources of a space"),
        ("QM_PROMPT_LAYERS_FILE", "sources of a space"),
    ],
)
def test_a_removed_setting_names_what_replaces_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    removed: str,
    replacement: str,
) -> None:
    """Ensure nobody loses rights or kits in silence."""
    env_file = tmp_path / ".env"
    env_file.touch()
    if source == "environment":
        monkeypatch.setenv(removed, "x")
    else:
        env_file.write_text(f"{removed}=x\n", encoding="utf-8")
    with pytest.raises(ValidationError, match=replacement):
        _settings(_env_file=env_file)


@pytest.mark.parametrize(
    "value", ["openid api://qm/use", '["openid", "api://qm/use"]']
)
def test_oauth_scopes_accept_spaces_or_json(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """Ensure the documented space-separated form works, and JSON still does."""
    monkeypatch.setenv("QM_OAUTH_SCOPES", value)
    settings = _settings()
    assert settings.oauth_scopes == ["openid", "api://qm/use"]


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
    settings = _settings(**{field: ""})
    assert getattr(settings, field) is None


def test_known_tools_file_is_parsed_at_startup(tmp_path: Path) -> None:
    """Ensure the known-tools file lists IDs, skipping comments and blanks."""
    path = tmp_path / "tools.txt"
    path.write_text("# mail\nmail.send\n\n  files/read  \n", encoding="utf-8")
    settings = _settings(known_tools_file=path)
    assert settings.known_tools == frozenset({"mail.send", "files/read"})


def test_known_tools_is_none_when_unset() -> None:
    """Ensure no file means no check."""
    assert _settings().known_tools is None


def test_missing_known_tools_file_stops_startup(tmp_path: Path) -> None:
    """Ensure a missing known-tools file fails settings validation."""
    with pytest.raises(ValueError, match="QM_KNOWN_TOOLS_FILE"):
        _settings(known_tools_file=tmp_path / "nope.txt")


@pytest.mark.parametrize("value", ["", "a.pem, b.pem"])
def test_missing_ca_certificates_stop_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """Ensure a wrong path is named, and an empty value means none."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.pem").touch()
    monkeypatch.setenv("QM_EXTRA_CA_CERTS", value)
    if value:
        with pytest.raises(ValidationError, match="does not exist: b.pem"):
            _settings()
    else:
        assert _settings().extra_ca_certs == ()
