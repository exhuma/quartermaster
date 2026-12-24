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
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from mcp_types.version import MODERN_PROTOCOL_VERSIONS

from app import resolver, session_ledger
from app.main import mcp
from tests.team_catalogs import signed_in, write_kit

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


@pytest.fixture(autouse=True)
def _no_conversations_yet() -> Iterator[None]:
    session_ledger.reset_for_tests()
    yield
    session_ledger.reset_for_tests()


async def _call(client: Client, tool: str, **arguments) -> Any:
    return (await client.call_tool(tool, arguments)).data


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


_ERAS = pytest.mark.parametrize("mode", ["legacy", "auto"])
_TASK = "add a fastapi endpoint"


@_ERAS
def test_a_conversation_gets_a_section_once(mode: str) -> None:
    """
    Ensure the returned session_id, passed back, leaves out what the
    conversation got, whether from resolve_kits or get_kit, and that calls
    without it, as those of a subagent, still get everything.
    """

    async def _go() -> list[dict]:
        async with Client(mcp, mode=mode) as client:
            first = await _call(client, "resolve_kits", task=_TASK)
            known = {"session_id": first["session_id"]}
            again = await _call(client, "resolve_kits", task=_TASK, **known)
            other = await _call(client, "resolve_kits", task=_TASK)
            opened = {"session_id": other["session_id"]}
            await _call(client, "get_kit", name="kit-alpha", **opened)
        return [first, again, other]

    first, again, other = _run(_go())
    assert again["session_id"] == first["session_id"] != other["session_id"]
    assert _alpha(again)["already_delivered"] == ["invariant"]
    for fresh in (first, other):
        assert "Keep it layered." in _alpha(fresh)["always_load_markdown"]


def test_only_the_callers_own_session_id_is_continued() -> None:
    """
    Ensure an id the server does not know, or gave to somebody else, starts a
    new conversation.
    """

    async def _resolve(**known: str) -> dict:
        async with Client(mcp) as client:
            return await _call(client, "resolve_kits", task=_TASK, **known)

    with signed_in(sub="alice"):
        hers = _run(_resolve())["session_id"]
    with signed_in(sub="bob"):
        for foreign in (hers, "made-up"):
            answer = _run(_resolve(session_id=foreign))
            assert answer["session_id"] != foreign
            assert "Keep it layered." in _alpha(answer)["always_load_markdown"]


def test_next_step_names_the_kits_not_loaded_yet(kit_root: Path) -> None:
    """
    Ensure next_step names the kits the agent has to open, mandatory ones
    apart, and drops each once it is opened in this conversation.
    """
    write_kit(kit_root, "kit-beta", "FastAPI endpoint naming.")
    write_kit(kit_root, "kit-rules", "House rules.")
    (kit_root / "catalog.toml").write_text('mandatory = ["kit-rules"]\n')

    async def _go() -> list[str]:
        steps = []
        async with Client(mcp) as client:
            known: dict[str, str] = {}
            for opened in (None, "kit-rules", "kit-alpha"):
                if opened:
                    await _call(client, "get_kit", name=opened, **known)
                answer = await _call(
                    client, "resolve_kits", task=_TASK, **known
                )
                known = {"session_id": answer["session_id"]}
                steps.append(answer["next_step"])
        return steps

    first, second, third = _run(_go())
    assert "kit-rules (mandatory, load now). kit-alpha (load if" in first
    assert "kit-beta" not in first  # came with its content
    assert "kit-rules" not in second
    assert "kit-alpha" in second
    assert "Not loaded yet" not in third
    assert "to every later resolve_kits and get_kit call" in third


# ---------------------------------------------------------------------------
# The no_context hint
# ---------------------------------------------------------------------------


async def _reasons(client: Client, *calls: dict) -> list[str | None]:
    """Return the ``needs_clarification`` reason of each call of one
    conversation."""
    reasons: list[str | None] = []
    known: dict[str, str] = {}
    async with client:
        for args in calls:
            data = await _call(client, "resolve_kits", **args, **known)
            known = {"session_id": data["session_id"]}
            hint = data["needs_clarification"]
            reasons.append(hint["reason"] if hint else None)
    return reasons


@_ERAS
def test_no_context_is_sent_once_per_conversation(mode: str) -> None:
    """Ensure the hint comes once, a context call never gets it, and
    empty_task wins without using it up."""
    task = {"task": _TASK}
    with_context = {**task, "context": "A shop."}
    for calls, reasons in (
        ([task, task, with_context], ["no_context", None, None]),
        ([{"task": ""}, task], ["empty_task", "no_context"]),
    ):
        assert _run(_reasons(Client(mcp, mode=mode), *calls)) == reasons
