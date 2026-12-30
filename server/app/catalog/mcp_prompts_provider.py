"""
Native FastMCP ``Provider`` exposing the prompts of spaces as MCP prompts.

MCP-spec prompts are *user-invoked* (clients surface them as slash commands
or a prompt gallery), distinct from the ``list_catalog_prompts`` /
``get_catalog_prompt`` MCP *tools* in ``app.main`` that an autonomous agent
calls itself. Both show what :mod:`app.visibility` gives the caller at this
moment.

Per FastMCP's precedence rule, statically decorator-registered prompts (the
canned templates in ``app.prompts``, registered via
``app.main._register_canned_prompts``) always win over a provider-sourced
prompt of the same name. A prompt with the name of a canned one is
therefore reachable as a native MCP prompt as ``space/name`` only.
"""

from __future__ import annotations

from collections.abc import Sequence

import anyio
from fastmcp.prompts import Prompt
from fastmcp.server.providers import Provider
from fastmcp.utilities.versions import VersionSpec
from mcp.shared.exceptions import MCPError
from mcp.types import INVALID_PARAMS

from app.catalog.errors import AmbiguousNameError
from app.prompt_catalog import PromptText
from app.visibility import visible_catalog


class PromptsCatalogProvider(Provider):
    """Sources MCP prompts dynamically from the caller's spaces."""

    async def _list_prompts(self) -> Sequence[Prompt]:
        """Return every visible prompt that can be read. The web UI shows
        what is wrong with the others."""
        catalog = await anyio.to_thread.run_sync(visible_catalog)
        return [
            _to_mcp_prompt(entry.address, entry.prompt.text)
            for entry in catalog.prompts
            if entry.prompt.error is None
        ]

    async def _get_prompt(
        self, name: str, version: VersionSpec | None = None
    ) -> Prompt | None:
        """Return a single prompt by name, or ``None`` when not found or
        broken, so that FastMCP asks its other providers."""
        catalog = await anyio.to_thread.run_sync(visible_catalog)
        try:
            entry = catalog.find_prompt(name)
        except AmbiguousNameError as exc:
            raise MCPError(INVALID_PARAMS, str(exc)) from exc
        if entry is None or entry.prompt.error is not None:
            return None
        return _to_mcp_prompt(name, entry.prompt.text)


def _to_mcp_prompt(address: str, text: PromptText) -> Prompt:
    def render() -> str:
        return text.body

    return Prompt.from_function(
        render,
        name=address,
        title=text.title or None,
        description=text.description or None,
    )
