"""Tests for context profiles and the effective context of a call.

A deployment can map a token claim to a default context; the agent's own
``context`` adds to it. These tests cover the profiles file, the first-match
rule and how both texts combine.
"""

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import ContextProfile, Settings, load_context_profiles_from_toml
from app.context import effective_context
from app.identity import reset_identity, set_identity


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "context-profiles.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _profile(name: str, group: str, context: str) -> ContextProfile:
    return ContextProfile.model_validate(
        {
            "name": name,
            "match": {"claim": "groups", "value": group},
            "context": context,
        }
    )


def test_load_parses_profiles_in_order(tmp_path: Path) -> None:
    """Ensure profiles keep file order and the context is trimmed."""
    path = _write(
        tmp_path,
        "[[profiles]]\n"
        'name = "platform"\n'
        'match = { claim = "groups", value = "platform" }\n'
        'context = "  Platform team.  "\n'
        "\n[[profiles]]\n"
        'name = "web"\n'
        'match = { claim = "azp", value = "web" }\n'
        'context = "Web team."\n',
    )
    profiles = load_context_profiles_from_toml(path)
    assert [p.name for p in profiles] == ["platform", "web"]
    assert profiles[0].context == "Platform team."


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[[profiles]\n", "not valid TOML"),
        ('[kits]\nx = "v1"\n', "unknown top-level keys"),
        ('[[profiles]]\nname = "p"\ncontext = "c"\n', "#0 is invalid"),
        (
            '[[profiles]]\nname = "p"\n'
            'match = { claim = "azp", value = "x" }\ncontext = "  "\n',
            "#0 is invalid",
        ),
        (
            '[[profiles]]\nname = "p"\n'
            'match = { claim = "azp", value = "x" }\ncontext = "c"\n'
            "extra = 1\n",
            "#0 is invalid",
        ),
        (
            '[[profiles]]\nname = "p"\n'
            'match = { claim = "azp", value = "x" }\ncontext = "c"\n'
            '[[profiles]]\nname = "p"\n'
            'match = { claim = "azp", value = "y" }\ncontext = "d"\n',
            "duplicate profile name 'p'",
        ),
    ],
)
def test_load_rejects_malformed_files(
    tmp_path: Path, text: str, message: str
) -> None:
    """Ensure a broken file fails loudly instead of being skipped."""
    with pytest.raises(ValueError, match=message):
        load_context_profiles_from_toml(_write(tmp_path, text))


def test_settings_reject_broken_file_at_startup(tmp_path: Path) -> None:
    """Ensure a broken file stops startup rather than being ignored."""
    with pytest.raises(ValueError, match="not valid TOML"):
        Settings(
            context_profiles_file=_write(tmp_path, "[[profiles]\n"),
        )  # type: ignore[call-arg]


@pytest.fixture()
def _profiles(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = SimpleNamespace(
        context_profiles=[
            _profile("platform", "platform", "Platform team."),
            _profile("also-platform", "platform", "Never used."),
        ]
    )
    monkeypatch.setattr("app.context.get_settings", lambda: settings)


@pytest.fixture()
def platform_caller() -> Iterator[None]:
    tokens = set_identity("u", "u", {"groups": ["platform", "x"]})
    try:
        yield
    finally:
        reset_identity(tokens)


@pytest.mark.usefixtures("_profiles", "platform_caller")
def test_profile_comes_first_and_both_are_reported() -> None:
    """Ensure the profile text leads and the first match wins."""
    assert effective_context("Pays invoices.") == (
        "Platform team.\n\nPays invoices.",
        "both",
    )
    assert effective_context("  ") == ("Platform team.", "profile")


@pytest.mark.usefixtures("_profiles")
def test_agent_context_alone_and_none() -> None:
    """Ensure a caller outside every profile gets only its own text."""
    assert effective_context(" Pays invoices. ") == (
        "Pays invoices.",
        "agent",
    )
    assert effective_context(None) == (None, "none")
