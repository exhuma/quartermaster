"""
Tests for the ``readOnlyHint`` annotation of the MCP tools.

Clients run a tool marked read-only without asking first (Claude Code's
plan mode asks before every other MCP tool), so exactly the tools that
change nothing may carry it. Checked over the MCP wire, in both protocol
eras.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastmcp import Client

from app.main import mcp

_READ_ONLY_TOOLS = {
    "resolve_kits",
    "get_kit",
    "search_kit_content",
    "compare_kit_versions",
    "evaluate_catalog",
    "list_prompts",
    "get_prompt",
    "list_catalog_prompts",
    "get_catalog_prompt",
    "check_existing_gap_issue",
}
_WRITING_TOOLS = {
    "create_catalog_prompt",
    "update_catalog_prompt",
    "delete_catalog_prompt",
    "request_clarification_or_addition",
}


def _read_only_hints(client: Client) -> dict[str, Any]:
    """Return each listed tool's ``readOnlyHint`` (``None`` when unset)."""

    async def _list() -> dict[str, Any]:
        async with client:
            tools = await client.list_tools()
        return {
            tool.name: getattr(tool.annotations, "read_only_hint", None)
            for tool in tools
        }

    return asyncio.run(_list())


@pytest.fixture(params=["legacy", "modern"])
def hints(request: pytest.FixtureRequest) -> dict[str, Any]:
    """Each tool's hint, listed in the handshake or the sessionless era."""
    if request.param == "legacy":
        return _read_only_hints(Client(mcp, mode="legacy"))
    return _read_only_hints(Client(mcp))


def test_tools_that_change_nothing_are_read_only(hints: dict[str, Any]) -> None:
    """
    Ensure every registered read-only tool says so on the wire.
    """
    listed = _READ_ONLY_TOOLS & hints.keys()

    assert {name: hints[name] for name in listed} == dict.fromkeys(listed, True)


def test_tools_that_write_are_not_read_only(hints: dict[str, Any]) -> None:
    """
    Ensure no tool that creates, changes or deletes anything is read-only.
    """
    marked = {name for name in _WRITING_TOOLS & hints.keys() if hints[name]}

    assert marked == set()


def test_every_tool_is_classified(hints: dict[str, Any]) -> None:
    """
    Ensure a new tool is sorted into one of the sets above, so whether it
    is read-only is a decision and not an accident.
    """
    assert set(hints) - _READ_ONLY_TOOLS - _WRITING_TOOLS == set()
