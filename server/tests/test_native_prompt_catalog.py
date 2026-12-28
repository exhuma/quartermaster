"""Tests for the dynamic prompts-catalog native MCP ``Provider``.

Confirms changed files are visible through
``mcp.list_prompts()``/``mcp.get_prompt()`` on the very next call (no
caching, no restart needed — mirrors "kit reads are uncached"), per-caller
private visibility, and that a canned prompt wins over a catalog prompt of
the same name.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import KitLayerConfig
from app.main import mcp
from app.private_prompts import private_root_for
from tests.callers import reset_identity, set_identity


@pytest.fixture()
def prompt_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shared = tmp_path / "prompts"
    shared.mkdir()
    layers = [KitLayerConfig(name="default", path=shared, readonly=False)]
    settings = SimpleNamespace(
        effective_prompt_layers=layers,
        private_prompts_root=tmp_path / "private-prompts",
    )
    monkeypatch.setattr("app.prompt_catalog.get_settings", lambda: settings)
    monkeypatch.setattr("app.private_prompts.get_settings", lambda: settings)
    return shared


def _prompt_names() -> set[str]:
    prompts = asyncio.run(mcp.list_prompts())
    return {p.name for p in prompts}


def _render(name: str) -> str:
    prompt = asyncio.run(mcp.get_prompt(name))
    rendered = asyncio.run(prompt.render({}))
    return "".join(
        msg.content.text
        for msg in rendered.messages
        if hasattr(msg.content, "text")
    )


def test_new_file_is_visible_without_restart(prompt_settings: Path) -> None:
    assert "live-prompt" not in _prompt_names()
    file = prompt_settings / "live-prompt.md"
    file.write_text("---\ntitle: Live\n---\nLive body.")
    assert "live-prompt" in _prompt_names()
    assert _render("live-prompt") == "Live body."

    file.unlink()
    assert "live-prompt" not in _prompt_names()


def test_edit_is_visible_immediately(prompt_settings: Path) -> None:
    file = prompt_settings / "editable.md"
    file.write_text("v1")
    assert _render("editable") == "v1"
    file.write_text("v2")
    assert _render("editable") == "v2"


def test_private_overlay_visible_only_to_owner(prompt_settings: Path) -> None:
    root = private_root_for("alice-sub")
    root.mkdir(parents=True)
    (root / "alice-secret.md").write_text("Secret.")

    assert "alice-secret" not in _prompt_names()  # no identity bound

    tokens = set_identity("alice-sub", "Alice")
    try:
        assert "alice-secret" in _prompt_names()
        assert _render("alice-secret") == "Secret."
    finally:
        reset_identity(tokens)

    tokens = set_identity("bob-sub", "Bob")
    try:
        assert "alice-secret" not in _prompt_names()
    finally:
        reset_identity(tokens)


def test_static_prompt_still_wins_over_provider(prompt_settings: Path) -> None:
    """The canned "greet" prompt must still be served (FastMCP precedence),
    also when a file of the catalog has its name."""
    from app.prompts import get_canned_prompt

    (prompt_settings / "greet.md").write_text("Not the canned one.")

    assert _render("greet") == get_canned_prompt("greet")["prompt_template"]
