"""The canonical AGENTS.md block has one source: the bundled asset."""

from __future__ import annotations

from pathlib import Path

from app.templating import load_asset

_ROOT = Path(__file__).resolve().parents[2]


def test_readme_shows_the_canonical_block() -> None:
    """The README copy (GitHub cannot include the asset) stays in step."""
    block = load_asset("text", "agents-md-block.md").rstrip("\n")
    assert block in (_ROOT / "README.md").read_text(encoding="utf-8")
