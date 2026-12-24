"""Tests for the server-level MCP usage instructions and the guide they name."""

from __future__ import annotations

import asyncio
import re

import pytest
from fastmcp import Client

from app.main import MCP_INSTRUCTIONS, _build_mcp_instructions, mcp
from app.prompts import get_canned_prompt, list_canned_prompts

GUIDE_URI = "skill://using-quartermaster/SKILL.md"
GUIDE = get_canned_prompt("using_quartermaster")["prompt_template"]


def test_server_ships_instructions() -> None:
    assert mcp.instructions == MCP_INSTRUCTIONS
    assert MCP_INSTRUCTIONS.strip()


@pytest.mark.parametrize("gap_enabled", [True, False])
def test_no_client_cuts_the_instructions(gap_enabled: bool) -> None:
    """Ensure an agent in Claude Code, which cuts server instructions after
    4096 characters, gets all of them."""
    assert len(_build_mcp_instructions(gap_enabled=gap_enabled)) < 4096


@pytest.mark.parametrize(
    "term",
    [
        'context="',
        "`Context:` line",
        "`next_step`",
        "`session_id`",
        "compacted",
        "`confidence` `low`",
        "`left_out_by_context`",
        "`unsure_by_context`",
        "`no_context`",
        "interactive=false",
        "search_kit_content",
        "pins={",
        "CLAUDE.md",
    ],
)
def test_instructions_hold_the_whole_routine(term: str) -> None:
    """Ensure an agent can work with the server from the instructions alone,
    without a section in the repository."""
    assert term in " ".join(MCP_INSTRUCTIONS.split())


def test_instructions_lead_with_one_shot_tool() -> None:
    """`resolve_kits` is presented as the default, ahead of the other tools.

    Agents follow the first concrete instruction they are given; if another
    tool comes first they never reach the one-shot tool (the real failure mode
    we observed). The default path must be introduced before the fallback.
    """
    text = MCP_INSTRUCTIONS
    assert text.index("resolve_kits") < text.index("get_kit")
    assert text.index("resolve_kits") < text.index("search_kit_content")


@pytest.mark.parametrize(
    "term",
    ["already_delivered", "version_report", ".quartermaster.toml", 'pin="'],
)
def test_guide_covers_what_the_instructions_leave_out(term: str) -> None:
    assert term in GUIDE


@pytest.mark.parametrize("text", [MCP_INSTRUCTIONS, GUIDE])
def test_every_prompt_they_name_exists(text: str) -> None:
    """Ensure an agent never follows a pointer to a missing prompt."""
    named = set(re.findall(r'get_prompt\("(\w+)"\)', text))
    assert named
    assert named <= {prompt["name"] for prompt in list_canned_prompts()}


def test_the_guide_is_readable_with_and_without_resources() -> None:
    """Ensure agents get the same guide at the address the instructions name
    and from the `get_prompt` tool."""

    async def read() -> tuple[str, str]:
        async with Client(mcp) as client:
            contents = await client.read_resource(GUIDE_URI)
            prompt = await client.call_tool(
                "get_prompt", {"name": "using_quartermaster"}
            )
        return contents[0].text, prompt.data["prompt_template"]  # type: ignore

    skill, prompt = asyncio.run(read())
    assert GUIDE_URI in MCP_INSTRUCTIONS
    assert prompt.strip() in skill
