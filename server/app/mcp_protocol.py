"""
What the connected MCP client and its protocol allow a tool to do.

Tools receive a request-scoped FastMCP ``Context``. What that request can do
depends on the protocol era the client negotiated:

- **Handshake era** (protocol versions up to ``2025-11-25``, the
  ``initialize`` handshake): a connection is a session with a stable id, and
  the server can send requests back to the client (elicitation) when the
  client advertised the capability.
- **Modern era** (``2026-07-28``): every request is sessionless and carries
  no back-channel. There is no session id that outlives the request, and
  server-initiated requests such as elicitation are impossible.

These helpers answer those questions defensively: any failure while probing
is treated as "not available", so a probe can never break a tool.
"""

import logging
from typing import Any

import mcp.types as mcp_types
from mcp_types.version import MODERN_PROTOCOL_VERSIONS

logger = logging.getLogger(__name__)


def is_modern_protocol(ctx: Any) -> bool:
    """
    Return whether the request uses the sessionless modern protocol.

    :param ctx: The FastMCP request ``Context``.
    :returns: ``True`` when the negotiated protocol version belongs to the
        sessionless era. ``False`` when there is no request context to read
        the version from.
    """
    try:
        request_context = ctx.request_context
        version = getattr(request_context, "protocol_version", None)
    except Exception as exc:  # probing must never break a tool
        logger.debug("protocol version probe failed: %s", exc)
        return False
    return version in MODERN_PROTOCOL_VERSIONS


def client_supports_elicitation(ctx: Any) -> bool:
    """
    Return whether the server may send ``ctx.elicit`` to this client.

    Elicitation needs both the client's capability and a back-channel, which
    only the handshake era has.

    :param ctx: The FastMCP request ``Context``.
    :returns: ``True`` on a handshake-era request whose client advertised
        the elicitation capability.
    """
    if is_modern_protocol(ctx):
        return False
    capability = mcp_types.ClientCapabilities(
        elicitation=mcp_types.ElicitationCapability()
    )
    try:
        return bool(ctx.session.check_client_capability(capability))
    except Exception as exc:  # capability probing must never break a tool
        logger.debug("client capability probe failed: %s", exc)
        return False


def mcp_session_id(ctx: Any) -> str | None:
    """
    Return the id of the MCP session the request belongs to, if any.

    On a handshake-era request this is the session id, stable for the whole
    MCP session (the ``Mcp-Session-Id`` over streamable HTTP). A modern-era
    request belongs to no session: FastMCP would hand out a fresh id for
    every request, which must not be mistaken for a conversation, so this
    returns ``None`` instead.

    :param ctx: The FastMCP request ``Context``, or ``None``.
    :returns: The session id, or ``None`` when there is no session.
    """
    if ctx is None or is_modern_protocol(ctx):
        return None
    try:
        session_id = ctx.session_id
    except Exception as exc:  # no active request context
        logger.debug("session id probe failed: %s", exc)
        return None
    return str(session_id) if session_id else None


__all__ = [
    "client_supports_elicitation",
    "is_modern_protocol",
    "mcp_session_id",
]
