"""
Tests for the ``list_catalog_prompts`` / ``get_catalog_prompt`` MCP tools in
``app.main``.

These are distinct from the pre-existing ``list_prompts``/``get_prompt``
tools (canned onboarding templates, ``app.prompts``) — not touched here.
Mirrors ``tests/test_memory_tools.py``'s style: call the tool functions
directly, with identity bound via the contextvar.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app import main as main_module
from app.private_prompts import private_root_for
from tests.callers import reset_identity, set_identity


@pytest.fixture()
def prompt_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shared = tmp_path / "prompts"
    shared.mkdir()
    from app.config import KitLayerConfig

    layers = [KitLayerConfig(name="default", path=shared, readonly=False)]
    settings = SimpleNamespace(
        effective_prompt_layers=layers,
        private_prompts_root=tmp_path / "private-prompts",
    )
    monkeypatch.setattr("app.prompt_catalog.get_settings", lambda: settings)
    monkeypatch.setattr("app.private_prompts.get_settings", lambda: settings)
    return shared


def _as_alice():
    return set_identity("alice-sub", "Alice")


def _add_private_prompt(sub: str, name: str, text: str) -> None:
    root = private_root_for(sub)
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{name}.md").write_text(text, encoding="utf-8")


def test_get_catalog_prompt_returns_metadata_and_body(
    prompt_settings: Path,
) -> None:
    (prompt_settings / "notes.md").write_text(
        "---\ntitle: Notes\ndescription: Ours.\n---\nThe body.",
        encoding="utf-8",
    )

    assert main_module.get_catalog_prompt("notes") == {
        "name": "notes",
        "title": "Notes",
        "description": "Ours.",
        "body": "The body.",
    }


def test_other_user_cannot_see_someone_elses_private_prompt(
    prompt_settings: Path,
) -> None:
    _add_private_prompt("alice-sub", "alice-only", "Body.")

    tokens = set_identity("bob-sub", "Bob")
    try:
        names = {p["name"] for p in main_module.list_catalog_prompts()}
        assert "alice-only" not in names
        with pytest.raises(ValueError):
            main_module.get_catalog_prompt("alice-only")
    finally:
        reset_identity(tokens)

    tokens = _as_alice()
    try:
        assert main_module.get_catalog_prompt("alice-only")["body"] == "Body."
    finally:
        reset_identity(tokens)


def test_list_catalog_prompts_merges_shared_and_private(
    prompt_settings: Path,
) -> None:
    (prompt_settings / "shared-one.md").write_text(
        "Shared body.", encoding="utf-8"
    )
    _add_private_prompt("alice-sub", "alice-notes", "Notes.")
    tokens = _as_alice()
    try:
        names = {p["name"] for p in main_module.list_catalog_prompts()}
        assert names == {"shared-one", "alice-notes"}
    finally:
        reset_identity(tokens)

    # Public/unauthenticated view sees only the shared entry.
    assert {p["name"] for p in main_module.list_catalog_prompts()} == {
        "shared-one"
    }
