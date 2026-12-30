"""Tests for the prompts of spaces: their files and how agents get them."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app import main
from app.prompt_catalog import (
    PromptText,
    PromptValidationError,
    _parse_frontmatter,
)
from app.prompts import get_canned_prompt
from app.visibility import folder_catalog
from tests.catalogs import Spaces, write_prompt


@pytest.mark.parametrize(
    "text",
    [
        "---\nauthor: bob\n---\nBody\n",
        "---\njust some text\n---\nBody\n",
        "---\ntitle: X\nBody without closing\n",
    ],
    ids=["unknown key", "no colon", "not closed"],
)
def test_malformed_frontmatter_is_refused(text: str) -> None:
    """Ensure nothing an author wrote is dropped in silence."""
    with pytest.raises(PromptValidationError):
        _parse_frontmatter(text)


def test_frontmatter_is_optional() -> None:
    """Ensure it is taken off the body, and a colon may be in a value."""
    assert _parse_frontmatter("Just\na body.\n") == ({}, "Just\na body.\n")
    meta, body = _parse_frontmatter("---\ntitle: A: b\n---\nBody.\nMore.")
    assert meta == {"title": "A: b"}
    assert body == "Body.\nMore."


def test_prompts_lie_in_any_prompts_folder(tmp_path: Path) -> None:
    """Ensure other Markdown files are no prompts, and a broken one is found
    with its error."""
    write_prompt(tmp_path, "top", "Do it.")
    write_prompt(tmp_path / "team" / "docs", "deep")
    write_prompt(tmp_path, "README")
    (tmp_path / "top.md").write_text("Not in the folder.")
    (tmp_path / "prompts" / "bad.md").write_text("---\nauthor: x\n---\n")
    found = {
        prompt.name: prompt.prompt
        for prompt in folder_catalog(tmp_path).prompts
    }
    assert set(found) == {"top", "deep", "bad"}
    assert "author" in str(found["bad"].error)
    assert found["top"].text == PromptText("Top", "Do it.", "\nDo it.\n")


def _listed() -> set[str]:
    return {prompt.name for prompt in asyncio.run(main.mcp.list_prompts())}


def _rendered(name: str) -> str:
    async def render() -> str:
        prompt = await main.mcp.get_prompt(name)
        assert prompt is not None
        messages = (await prompt.render({})).messages
        return "".join(message.content.text for message in messages)

    return asyncio.run(render())


def test_agents_get_the_prompts_of_the_present_sync(spaces: Spaces) -> None:
    """Ensure the tools and MCP's own prompts follow each sync, leave broken
    prompts out of the way, and the server's own prompts come first."""
    folder = spaces.folder()
    file = write_prompt(folder, "notes", "First.")
    write_prompt(folder, "greet", "Not the server's own.")
    (folder / "prompts" / "bad.md").write_text("---\nauthor: x\n---\n")
    spaces.sync()

    assert "notes" in _listed()
    assert _rendered("notes") == "\nFirst.\n"
    assert _rendered("greet") == get_canned_prompt("greet")["prompt_template"]
    assert main.get_catalog_prompt("notes") == {
        "name": "notes",
        "title": "Notes",
        "description": "First.",
        "body": "\nFirst.\n",
    }
    with pytest.raises(ValueError, match="author"):
        main.get_catalog_prompt("bad")

    write_prompt(folder, "notes", "Second.")
    spaces.sync()
    assert _rendered("notes") == "\nSecond.\n"

    file.unlink()
    spaces.sync()
    assert "notes" not in _listed()
    listed = {prompt["name"] for prompt in main.list_catalog_prompts()}
    assert "notes" not in listed and "greet" in listed
    with pytest.raises(ValueError, match="not found"):
        main.get_catalog_prompt("notes")
