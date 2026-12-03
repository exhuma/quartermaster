"""Unit tests for the MCP protocol-era probes in :mod:`app.mcp_protocol`."""

from types import SimpleNamespace

from app.mcp_protocol import (
    client_supports_elicitation,
    is_modern_protocol,
    mcp_session_id,
)


class _NoSession:
    """A context outside any request: FastMCP raises on ``session_id``."""

    request_context = None

    @property
    def session_id(self) -> str:
        raise RuntimeError("no session")

    @property
    def session(self) -> object:
        raise RuntimeError("no session")


def _ctx(protocol_version: str, *, elicitation: bool = True) -> object:
    session = SimpleNamespace(
        check_client_capability=lambda capability: elicitation
    )
    return SimpleNamespace(
        request_context=SimpleNamespace(protocol_version=protocol_version),
        session=session,
        session_id="sess-1",
    )


def test_modern_protocol_is_detected() -> None:
    """
    Ensure the 2026-07-28 protocol counts as the sessionless era.
    """
    assert is_modern_protocol(_ctx("2026-07-28")) is True


def test_handshake_protocol_is_not_modern() -> None:
    """
    Ensure a handshake-era version is not treated as sessionless.
    """
    assert is_modern_protocol(_ctx("2025-11-25")) is False


def test_session_id_is_returned_on_handshake_era() -> None:
    """
    Ensure a handshake-era request exposes its session id.
    """
    assert mcp_session_id(_ctx("2025-11-25")) == "sess-1"


def test_session_id_is_none_on_modern_protocol() -> None:
    """
    Ensure a sessionless request reports no session id.
    """
    assert mcp_session_id(_ctx("2026-07-28")) is None


def test_session_id_is_none_without_a_session() -> None:
    """
    Ensure a context outside any request yields ``None`` instead of raising.
    """
    assert mcp_session_id(_NoSession()) is None


def test_elicitation_needs_the_client_capability() -> None:
    """
    Ensure a client that did not advertise elicitation is never asked.
    """
    ctx = _ctx("2025-11-25", elicitation=False)
    assert client_supports_elicitation(ctx) is False


def test_elicitation_is_unavailable_on_modern_protocol() -> None:
    """
    Ensure elicitation is off on the sessionless protocol.

    Even a client advertising the capability cannot be asked there.
    """
    assert client_supports_elicitation(_ctx("2026-07-28")) is False


def test_elicitation_probe_failure_means_unsupported() -> None:
    """
    Ensure a failing capability probe reads as "unsupported".
    """
    assert client_supports_elicitation(_NoSession()) is False
