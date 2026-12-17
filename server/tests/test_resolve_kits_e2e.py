"""
End-to-end tests of ``resolve_kits`` over a real FastMCP connection.

Drives the actual MCP wire protocol with an in-memory client, proving the
deterministic keyword selection, elicitation and per-session dedup work through
FastMCP (not just the unit-level fakes). Both protocol eras are covered: the
handshake era (``mode="legacy"``), which has sessions and a back-channel, and
the sessionless modern era (``2026-07-28``), which a default client negotiates
and which has neither.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from mcp_types.version import MODERN_PROTOCOL_VERSIONS

from app import resolver
from app.config import ContextProfile
from app.identity import reset_identity, set_identity
from app.main import mcp
from app.session_ledger import SessionDeliveryLedger

_VAGUE_TASK = "make it better somehow"


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def kit_root(tmp_path: Path) -> Path:
    instr = tmp_path / "kit-alpha" / "v1" / "instructions"
    instr.mkdir(parents=True)
    (instr / "invariant.md").write_text(
        "## Invariants\n\nKeep it layered.\n", encoding="utf-8"
    )
    (instr / "index.toml").write_text(
        'summary = "FastAPI backend guidance."\n\n'
        '[[sections]]\nfile = "invariant.md"\n'
        'title = "Inv"\ngloss = "g"\nalways_load = true\n',
        encoding="utf-8",
    )
    (tmp_path / "kit-alpha" / "applicability.json").write_text(
        json.dumps({}),
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture(autouse=True)
def _use_kit_root(kit_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.kits.get_settings",
        lambda: type("S", (), {"kits_root": kit_root})(),
    )
    # No embeddings / configured LLM: selection runs on keywords only.
    monkeypatch.setattr(resolver, "_settings_or_none", lambda: None)


@pytest.fixture()
def session_ids(monkeypatch: pytest.MonkeyPatch) -> list[str | None]:
    """
    Enable dedup with a private ledger and record the session id of each
    resolve, as the resolver sees it.
    """
    fresh = SessionDeliveryLedger(ttl_seconds=3600, max_sessions=16)
    seen: list[str | None] = []

    def _ledger(sid: str | None) -> SessionDeliveryLedger | None:
        seen.append(sid)
        return fresh if sid else None

    monkeypatch.setattr(resolver, "_dedup_ledger", _ledger)
    return seen


async def _resolve_twice(client: Client, task: str) -> tuple[dict, dict]:
    """Call ``resolve_kits`` twice on one connection; return both payloads."""
    async with client:
        first = await client.call_tool("resolve_kits", {"task": task})
        second = await client.call_tool("resolve_kits", {"task": task})
    return first.data, second.data


def _alpha(payload: dict) -> dict:
    return {k["name"]: k for k in payload["kits"]}["kit-alpha"]


def test_resolve_kits_selects_by_keyword() -> None:
    async def _go():
        client = Client(mcp)
        async with client:
            return await client.call_tool(
                "resolve_kits",
                {
                    "task": "add a fastapi endpoint",
                    "include_diagnostics": True,
                },
            )

    data = _run(_go()).data
    # No LLM or embeddings configured: keyword retrieval alone selects
    # (engine is diagnostics-only).
    assert data["engine"] == "bm25"
    assert [k["name"] for k in data["kits"]] == ["kit-alpha"]


def test_default_client_negotiates_the_modern_protocol() -> None:
    """
    Ensure the default client speaks the sessionless era.

    The modern-era tests below rely on this default.
    """

    async def _go():
        async with Client(mcp) as client:
            return client.protocol_version

    assert _run(_go()) in MODERN_PROTOCOL_VERSIONS


def test_resolve_kits_elicits_on_no_match_on_legacy() -> None:
    # A task that matches no kit → low confidence →
    # the server elicits clarification; the handler supplies "fastapi", which
    # the re-resolve matches kit-alpha by keyword.
    async def _elicit(message, response_type, params, context):
        return {"value": "it uses fastapi"}

    async def _go():
        client = Client(mcp, mode="legacy", elicitation_handler=_elicit)
        async with client:
            return await client.call_tool(
                "resolve_kits", {"task": _VAGUE_TASK, "context": "A shop."}
            )

    data = _run(_go()).data
    assert [k["name"] for k in data["kits"]] == ["kit-alpha"]
    assert {k["name"] for k in data["kits"]} == {"kit-alpha"}
    assert data["needs_clarification"] is None


def test_resolve_kits_returns_best_effort_when_user_declines() -> None:
    async def _decline(message, response_type, params, context):
        return ElicitResult(action="decline")

    async def _go():
        client = Client(mcp, mode="legacy", elicitation_handler=_decline)
        async with client:
            return await client.call_tool("resolve_kits", {"task": _VAGUE_TASK})

    data = _run(_go()).data
    # No clarification → the best-effort (empty) result and the question.
    assert data["kits"] == []
    assert data["needs_clarification"]["reason"] == "no_match"


def test_resolve_kits_never_elicits_on_modern_protocol() -> None:
    """
    Ensure a modern-era request is never sent an elicitation.

    The client offers an elicitation handler, but the sessionless protocol
    has no back-channel, so the server must return its best-effort result
    without asking.
    """
    asked: list[str] = []

    async def _elicit(message, response_type, params, context):
        asked.append(message)
        return {"value": "it uses fastapi"}

    async def _go():
        client = Client(mcp, elicitation_handler=_elicit)
        async with client:
            return await client.call_tool("resolve_kits", {"task": _VAGUE_TASK})

    data = _run(_go()).data
    assert (asked, data["kits"]) == ([], [])


def test_resolve_kits_does_not_attempt_elicitation_on_modern_protocol(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    Ensure the server does not even try to elicit on a modern-era request.

    FastMCP refuses ``ctx.elicit`` there; attempting it anyway would log a
    failed elicitation on every vague resolve.
    """

    async def _elicit(message, response_type, params, context):
        return {"value": "it uses fastapi"}

    async def _go():
        client = Client(mcp, elicitation_handler=_elicit)
        async with client:
            await client.call_tool("resolve_kits", {"task": _VAGUE_TASK})

    with caplog.at_level(logging.WARNING, logger="app.main"):
        _run(_go())

    assert "elicitation failed" not in caplog.text


def _never_asked() -> tuple[list[str], object]:
    """Return a list that records every elicitation, and its handler."""
    asked: list[str] = []

    async def _elicit(message, response_type, params, context):
        asked.append(message)
        return {"value": "it uses fastapi"}

    return asked, _elicit


@pytest.mark.parametrize("task", [_VAGUE_TASK, ""])
def test_non_interactive_call_never_elicits_on_legacy(task: str) -> None:
    """
    Ensure ``interactive=False`` never sends an elicitation request, even to
    a session-based client that can answer one, and reports the open
    question instead.
    """
    asked, handler = _never_asked()

    async def _go():
        client = Client(mcp, mode="legacy", elicitation_handler=handler)
        async with client:
            return await client.call_tool(
                "resolve_kits", {"task": task, "interactive": False}
            )

    data = _run(_go()).data
    reason = "no_match" if task else "empty_task"
    assert (asked, data["needs_clarification"]["reason"]) == ([], reason)


def test_disabled_deployment_never_elicits_on_legacy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Ensure a deployment with elicitation disabled never asks a capable
    client, whatever the call's ``interactive`` argument.
    """
    asked, handler = _never_asked()
    monkeypatch.setattr(
        "app.main._settings_or_none",
        lambda: type("S", (), {"elicitation_enabled": False})(),
    )

    async def _go():
        client = Client(mcp, mode="legacy", elicitation_handler=handler)
        async with client:
            return await client.call_tool(
                "resolve_kits", {"task": _VAGUE_TASK, "interactive": True}
            )

    data = _run(_go()).data
    assert (asked, data["needs_clarification"]["reason"]) == (
        [],
        "no_match",
    )


def test_empty_task_on_modern_protocol_needs_clarification() -> None:
    """
    Ensure an empty task on the sessionless protocol is a normal response
    asking for the task.
    """

    async def _go():
        async with Client(mcp) as client:
            return await client.call_tool("resolve_kits", {"task": ""})

    data = _run(_go()).data
    assert (data["kits"], data["needs_clarification"]["reason"]) == (
        [],
        "empty_task",
    )


def test_dedup_omits_already_delivered_sections_on_legacy(
    session_ids: list[str | None],
) -> None:
    """
    Ensure a repeat resolve in one legacy session skips delivered sections.
    """
    client = Client(mcp, mode="legacy")
    _first, second = _run(_resolve_twice(client, "add a fastapi endpoint"))

    assert _alpha(second)["already_delivered"] == ["invariant"]


def test_dedup_is_scoped_to_one_legacy_session(
    session_ids: list[str | None],
) -> None:
    """
    Ensure a new legacy session gets the always-load content again.
    """
    _run(_resolve_twice(Client(mcp, mode="legacy"), "add a fastapi endpoint"))
    fresh, _second = _run(
        _resolve_twice(Client(mcp, mode="legacy"), "add a fastapi endpoint")
    )

    assert "Keep it layered." in _alpha(fresh)["always_load_markdown"]


def test_modern_protocol_resolves_without_a_session_id(
    session_ids: list[str | None],
) -> None:
    """
    Ensure sessionless requests reach the resolver with no session id.

    FastMCP mints a fresh id for every modern-era request; passing it on
    would fill the dedup ledger with one-request "sessions".
    """
    _run(_resolve_twice(Client(mcp), "add a fastapi endpoint"))

    assert session_ids == [None, None]


def test_modern_protocol_inlines_everything_on_every_call(
    session_ids: list[str | None],
) -> None:
    """
    Ensure sessionless requests are never deduplicated.

    Without a session there is no conversation to dedup within, so every
    resolve inlines the always-load content in full.
    """
    _first, second = _run(_resolve_twice(Client(mcp), "add a fastapi endpoint"))

    assert "Keep it layered." in _alpha(second)["always_load_markdown"]


# ---------------------------------------------------------------------------
# The no_context hint
# ---------------------------------------------------------------------------


async def _reasons(client: Client, *calls: dict) -> list[str | None]:
    """Return the ``needs_clarification`` reason of each call."""
    reasons: list[str | None] = []
    async with client:
        for args in calls:
            data = (await client.call_tool("resolve_kits", args)).data
            hint = data["needs_clarification"]
            reasons.append(hint["reason"] if hint else None)
    return reasons


def test_no_context_is_sent_once_per_legacy_session(
    session_ids: list[str | None],
) -> None:
    """Ensure the hint comes once, and a context call never gets it."""
    task = {"task": "add a fastapi endpoint"}
    with_context = {**task, "context": "A shop."}
    assert _run(
        _reasons(Client(mcp, mode="legacy"), task, task, with_context)
    ) == ["no_context", None, None]
    # A new session is told again.
    assert _run(_reasons(Client(mcp, mode="legacy"), task)) == ["no_context"]


def test_no_context_is_not_used_up_by_a_higher_precedence_reason(
    session_ids: list[str | None],
) -> None:
    """Ensure empty_task wins and leaves the hint for the next call."""
    assert _run(
        _reasons(
            Client(mcp, mode="legacy"),
            {"task": ""},
            {"task": "add a fastapi endpoint"},
        )
    ) == ["empty_task", "no_context"]


def test_no_context_is_not_sent_when_a_profile_supplies_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure a caller whose profile supplies a context is not asked for one."""
    profile = ContextProfile.model_validate(
        {
            "name": "p",
            "match": {"claim": "groups", "value": "g"},
            "context": "Platform team.",
        }
    )
    monkeypatch.setattr(
        "app.context.get_settings",
        lambda: SimpleNamespace(context_profiles=[profile]),
    )
    task = {"task": "add a fastapi endpoint"}
    tokens = set_identity("u", "u", {"groups": ["g"]})
    try:
        assert _run(_reasons(Client(mcp), task)) == [None]
    finally:
        reset_identity(tokens)


def test_no_context_repeats_without_a_session() -> None:
    """Ensure a sessionless caller is told on every call without context."""
    task = {"task": "add a fastapi endpoint"}
    assert _run(
        _reasons(Client(mcp), task, task, {**task, "context": "A shop."})
    ) == ["no_context", "no_context", None]
