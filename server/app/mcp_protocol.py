"""
What the connected MCP client and its protocol allow a tool to do.

Tools receive a request-scoped FastMCP ``Context``. Whether that request can
carry a server-initiated round-trip (elicitation) depends on what the client
advertised. These helpers answer that question defensively: any failure while
probing is treated as "not available", so a probe can never break a tool.
"""

import logging
from typing import Any

import mcp.types as mcp_types

logger = logging.getLogger(__name__)


def client_supports_elicitation(ctx: Any) -> bool:
    """
    Return whether the client can answer ``ctx.elicit`` requests.

    :param ctx: The FastMCP request ``Context``.
    :returns: ``True`` when the client advertised the elicitation capability.
    """
    capability = mcp_types.ClientCapabilities(
        elicitation=mcp_types.ElicitationCapability()
    )
    try:
        return bool(ctx.session.check_client_capability(capability))
    except Exception as exc:  # capability probing must never break a tool
        logger.debug("client capability probe failed: %s", exc)
        return False


__all__ = ["client_supports_elicitation"]
