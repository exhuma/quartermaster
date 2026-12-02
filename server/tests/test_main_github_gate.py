"""Tests for conditional registration of the gap-filing MCP tools."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.main import (
    InstructionsFileError,
    _build_mcp_instructions,
    _gap_tools_enabled,
    build_mcp_instructions,
)


def _fake_settings(
    *,
    owner: str | None = "o",
    repo: str | None = "r",
    token: str | None = "t",
    issue_backend: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        issue_backend=issue_backend,
        github_owner=owner,
        github_repo=repo,
        github_token=token,
        github_default_assignee=None,
    )


def test_gap_tools_enabled_when_github_fully_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.main.get_settings", lambda: _fake_settings())
    assert _gap_tools_enabled() is True


@pytest.mark.parametrize("missing", ["owner", "repo", "token"])
def test_gap_tools_disabled_when_any_github_field_missing(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    settings = _fake_settings(**{missing: None})
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    assert _gap_tools_enabled() is False


def test_gap_tools_disabled_when_blank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.main.get_settings", lambda: _fake_settings(token="   ")
    )
    assert _gap_tools_enabled() is False


def test_gap_tools_disabled_when_settings_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raise() -> SimpleNamespace:
        raise ValidationError.from_exception_data("Settings", [])

    monkeypatch.setattr("app.main.get_settings", _raise)
    assert _gap_tools_enabled() is False


def test_gap_tools_enabled_when_gitlab_selected_and_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.main.get_settings",
        lambda: SimpleNamespace(
            issue_backend="gitlab",
            github_owner=None,
            github_repo=None,
            github_token=None,
            github_default_assignee=None,
            gitlab_base_url="https://gitlab.example.com",
            gitlab_project_id="42",
            gitlab_token="glpat-token",
            gitlab_default_assignee_id=None,
        ),
    )
    assert _gap_tools_enabled() is True


def test_gap_tools_disabled_when_backend_explicitly_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.main.get_settings",
        lambda: _fake_settings(issue_backend="none"),
    )
    assert _gap_tools_enabled() is False


def test_instructions_include_gap_tools_when_enabled() -> None:
    text = _build_mcp_instructions(gap_enabled=True)
    assert "check_existing_gap_issue" in text
    assert "request_clarification_or_addition" in text
    assert "Hard-coding kits" in text


def test_instructions_omit_gap_tools_when_disabled() -> None:
    text = _build_mcp_instructions(gap_enabled=False)
    assert "check_existing_gap_issue" not in text
    assert "request_clarification_or_addition" not in text
    # The (backend-independent) closing guidance still survives.
    assert "Hard-coding kits" in text


def test_instructions_keep_core_loop_in_both_modes() -> None:
    for enabled in (True, False):
        text = _build_mcp_instructions(gap_enabled=enabled)
        for tool in ("list_available_traits", "select_kits", "get_kit"):
            assert tool in text
        assert "per task" in text.lower()


def test_build_instructions_default_uses_bundled_text() -> None:
    settings = SimpleNamespace(mcp_instructions_file=None)
    text = build_mcp_instructions(settings, gap_enabled=True)  # type: ignore[arg-type]
    assert text == _build_mcp_instructions(gap_enabled=True)


@pytest.mark.parametrize("enabled", [True, False])
def test_build_instructions_file_is_served_verbatim(
    tmp_path: Path, enabled: bool
) -> None:
    path = tmp_path / "instructions.md"
    path.write_text("Custom only.\n", encoding="utf-8")
    settings = SimpleNamespace(mcp_instructions_file=path)
    text = build_mcp_instructions(settings, gap_enabled=enabled)  # type: ignore[arg-type]
    assert text == "Custom only.\n"


@pytest.mark.parametrize(
    "content",
    [None, b"  \n", b"\xff\xfe\x00bad"],
    ids=["missing", "empty", "not-utf8"],
)
def test_build_instructions_bad_file_names_setting_and_path(
    tmp_path: Path, content: bytes | None
) -> None:
    path = tmp_path / "instructions.md"
    if content is not None:
        path.write_bytes(content)
    settings = SimpleNamespace(mcp_instructions_file=path)
    with pytest.raises(InstructionsFileError) as info:
        build_mcp_instructions(settings, gap_enabled=True)  # type: ignore[arg-type]
    assert "QM_MCP_INSTRUCTIONS_FILE" in str(info.value)
    assert str(path) in str(info.value)
