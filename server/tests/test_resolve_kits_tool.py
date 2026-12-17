"""Tests for the ``resolve_kits`` MCP tool wrapper and its instructions.

The wrapper is async: it may elicit a clarification from the client, then
delegates the (synchronous) inference, selection and assembly to
:func:`app.resolver.resolve_kits` in a worker thread.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.clarification import EMPTY_TASK_QUESTION, NO_MATCH_QUESTION
from app.identity import reset_identity, set_identity
from app.main import MCP_INSTRUCTIONS, mcp


def _get_tool(name: str):
    return asyncio.run(mcp.get_tool(name))


def _run(coro):
    return asyncio.run(coro)


class _FakeSession:
    def __init__(self, *, elicitation: bool = False) -> None:
        self._elicitation = elicitation

    def check_client_capability(self, capability) -> bool:
        if capability.elicitation is not None:
            return self._elicitation
        return False


class _FakeCtx:
    """Minimal stand-in for the FastMCP Context in unit tests."""

    def __init__(self, *, elicitation: bool = False) -> None:
        self.session = _FakeSession(elicitation=elicitation)


def test_resolve_kits_tool_is_registered() -> None:
    tool = _get_tool("resolve_kits")
    assert tool is not None
    assert tool.fn is not None


def test_resolve_kits_without_ctx_delegates_to_resolver(
    monkeypatch,
) -> None:
    tool = _get_tool("resolve_kits")
    sentinel = {"engine": "hybrid", "kits": []}
    captured: dict = {}

    def _fake_resolve(**kwargs):
        captured.update(kwargs)
        return sentinel

    monkeypatch.setattr("app.main._resolve_kits", _fake_resolve)
    result = _run(tool.fn(task="add a FastAPI endpoint", limit=3))
    assert result["kits"] == []
    assert captured["task"] == "add a FastAPI endpoint"
    assert captured["limit"] == 3


def test_context_reaches_the_resolver_with_the_profile_default(
    monkeypatch,
) -> None:
    """Ensure agent and profile contexts arrive as one text."""
    from app.config import ContextProfile

    tool = _get_tool("resolve_kits")
    captured: list = []
    monkeypatch.setattr(
        "app.main._resolve_kits",
        lambda **kw: captured.append(kw["context"]) or {"kits": []},
    )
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
    tokens = set_identity("u", "u", {"groups": ["g"]})
    try:
        _run(tool.fn(task="add an endpoint", context=" Pays bills. "))
    finally:
        reset_identity(tokens)
    _run(tool.fn(task="add an endpoint", context=" Pays bills. "))
    assert captured == ["Platform team.\n\nPays bills.", "Pays bills."]


def test_resolve_kits_wrapper_maps_value_error(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")

    def _raise(**kwargs):
        raise ValueError("task must not be empty")

    monkeypatch.setattr("app.main._resolve_kits", _raise)
    with pytest.raises(ValueError, match="task"):
        _run(tool.fn(task="add a FastAPI endpoint"))


# ---------------------------------------------------------------------------
# Elicitation
# ---------------------------------------------------------------------------


def test_empty_task_elicits_when_supported(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    captured: dict = {}

    async def _fake_elicit(ctx, message):
        return "build a fastapi service"

    def _fake_resolve(**kwargs):
        captured.update(kwargs)
        return {
            "engine": "hybrid",
            "kits": [],
            "confidence": "high",
        }

    monkeypatch.setattr("app.main._elicit_text", _fake_elicit)
    monkeypatch.setattr("app.main._resolve_kits", _fake_resolve)
    _run(tool.fn(task="   ", ctx=_FakeCtx(elicitation=True)))
    # The elicited task replaced the empty one.
    assert captured["task"] == "build a fastapi service"


def test_empty_task_without_elicitation_needs_clarification(
    monkeypatch,
) -> None:
    """
    Ensure an empty task that cannot be clarified returns, not raises.
    """
    tool = _get_tool("resolve_kits")

    def _must_not_resolve(**kwargs):
        raise AssertionError("an empty task must not reach the resolver")

    monkeypatch.setattr("app.main._resolve_kits", _must_not_resolve)
    result = _run(tool.fn(task="  ", ctx=_FakeCtx(elicitation=False)))
    assert (result["kits"], result["needs_clarification"]["reason"]) == (
        [],
        "empty_task",
    )


def test_empty_task_declined_needs_clarification(monkeypatch) -> None:
    """
    Ensure a declined empty-task question returns the open question.
    """
    tool = _get_tool("resolve_kits")

    async def _decline(ctx, message):
        return None

    monkeypatch.setattr("app.main._elicit_text", _decline)
    result = _run(tool.fn(task="", ctx=_FakeCtx(elicitation=True)))
    assert result["needs_clarification"] == {
        "reason": "empty_task",
        "question": EMPTY_TASK_QUESTION,
    }


def test_non_interactive_call_never_elicits(monkeypatch) -> None:
    """
    Ensure ``interactive=False`` suppresses elicitation on a capable client.
    """
    tool = _get_tool("resolve_kits")
    prompts: list[str] = []

    async def _fake_resolve_once(task, **kwargs):
        return _weak_result("low")

    async def _fake_elicit(ctx, message):
        prompts.append(message)
        return "python"

    monkeypatch.setattr("app.main._resolve_once", _fake_resolve_once)
    monkeypatch.setattr("app.main._elicit_text", _fake_elicit)
    _run(
        tool.fn(
            task="do stuff",
            interactive=False,
            ctx=_FakeCtx(elicitation=True),
        )
    )
    assert prompts == []


def test_deployment_setting_overrides_interactive_call(monkeypatch) -> None:
    """
    Ensure a deployment with elicitation disabled never asks, even when the
    call asks to be interactive.
    """
    tool = _get_tool("resolve_kits")
    prompts: list[str] = []

    async def _fake_elicit(ctx, message):
        prompts.append(message)
        return "python"

    monkeypatch.setattr(
        "app.main._settings_or_none",
        lambda: SimpleNamespace(elicitation_enabled=False),
    )
    monkeypatch.setattr("app.main._elicit_text", _fake_elicit)
    result = _run(
        tool.fn(task="", interactive=True, ctx=_FakeCtx(elicitation=True))
    )
    assert (prompts, result["needs_clarification"]["reason"]) == (
        [],
        "empty_task",
    )


def test_no_match_without_elicitation_needs_clarification(
    monkeypatch,
) -> None:
    """
    Ensure a weak match nobody can be asked about reports the question.
    """
    tool = _get_tool("resolve_kits")

    async def _fake_resolve_once(task, **kwargs):
        return _weak_result("low")

    monkeypatch.setattr("app.main._resolve_once", _fake_resolve_once)
    result = _run(tool.fn(task="do stuff", interactive=False))
    assert result["needs_clarification"] == {
        "reason": "no_match",
        "question": NO_MATCH_QUESTION,
    }


def test_confident_result_needs_no_clarification(monkeypatch) -> None:
    """
    Ensure a confident match reports nothing open.
    """
    tool = _get_tool("resolve_kits")
    monkeypatch.setattr("app.main._resolve_kits", lambda **k: _full_result())

    result = _run(tool.fn(task="add JWT auth", context="A shop."))
    assert result["needs_clarification"] is None


def test_no_match_elicits_and_reresolves(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    calls: list[str] = []

    async def _fake_resolve_once(task, **kwargs):
        calls.append(task)
        if len(calls) == 1:
            return {
                "engine": "hybrid",
                "kits": [],
                "confidence": "low",
                "gap": {"detected": True},
            }
        return {
            "engine": "hybrid",
            "kits": [{"name": "kit-alpha"}],
            "confidence": "high",
        }

    async def _fake_elicit(ctx, message):
        return "it's a python fastapi backend"

    monkeypatch.setattr("app.main._resolve_once", _fake_resolve_once)
    monkeypatch.setattr("app.main._elicit_text", _fake_elicit)
    result = _run(
        tool.fn(
            task="do stuff", context="A shop.", ctx=_FakeCtx(elicitation=True)
        )
    )
    # Re-resolved once with the enriched task.
    assert len(calls) == 2
    assert "do stuff" in calls[1]
    assert "python fastapi" in calls[1]
    assert result["confidence"] == "high"
    assert result["needs_clarification"] is None


def test_no_match_no_reresolve_when_user_declines(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    calls: list[str] = []

    async def _fake_resolve_once(task, **kwargs):
        calls.append(task)
        return {
            "engine": "hybrid",
            "kits": [],
            "confidence": "low",
            "gap": {"detected": True},
        }

    async def _decline(ctx, message):
        return None  # user declined / cancelled

    monkeypatch.setattr("app.main._resolve_once", _fake_resolve_once)
    monkeypatch.setattr("app.main._elicit_text", _decline)
    result = _run(tool.fn(task="do stuff", ctx=_FakeCtx(elicitation=True)))
    # No second resolve: best-effort first result is returned, with the
    # question still open.
    assert len(calls) == 1
    assert result["confidence"] == "low"
    assert result["needs_clarification"]["reason"] == "no_match"


def _weak_result(confidence: str) -> dict:
    return {
        "engine": "hybrid",
        "kits": [] if confidence == "low" else [{"name": "kit-alpha"}],
        "confidence": confidence,
        "gap": {"detected": True} if confidence == "low" else None,
    }


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


def _full_result() -> dict:
    return {
        "engine": "hybrid+rerank",
        "confidence": "medium",
        "coverage": 1.0,
        "kits": [
            {
                "name": "module-auth-oidc",
                "version": "v1",
                "score": 92,
                "confidence": "high",
                "reasons": ["bm25:#1", "rerank:#1"],
                "summary": "OIDC auth",
                "sections": [],
                "always_load_markdown": "",
                "fetch_on_demand": [],
            }
        ],
        "warnings": [],
    }


def test_include_diagnostics_attaches_diagnostics_block(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    monkeypatch.setattr("app.main._resolve_kits", lambda **k: _full_result())

    result = _run(tool.fn(task="add JWT auth", include_diagnostics=True))

    diag = result["_diagnostics"]
    assert diag["engine"] == "hybrid+rerank"
    assert diag["coverage"] == 1.0
    assert diag["selection_confidence"] == "medium"
    assert diag["clarification_used"] is False
    assert diag["kit_scores"] == [
        {
            "name": "module-auth-oidc",
            "score": 92,
            "confidence": "high",
            "reasons": ["bm25:#1", "rerank:#1"],
        }
    ]
    assert "Quartermaster Insights" in diag["report_instruction"]


def test_diagnostics_report_context_source_and_domains_only_there(
    monkeypatch,
) -> None:
    """Ensure the matched domains and source stay out of the lean reply."""
    tool = _get_tool("resolve_kits")
    domains = [{"id": "finance", "score": 0.7}]
    monkeypatch.setattr(
        "app.main._resolve_kits",
        lambda **k: {**_full_result(), "domains": domains},
    )

    full = _run(tool.fn(task="x", context="A bank.", include_diagnostics=True))
    assert full["_diagnostics"]["context_source"] == "agent"
    assert full["_diagnostics"]["domains"] == domains

    lean = _run(tool.fn(task="x", context="A bank."))
    assert "domains" not in lean
    assert "context_source" not in lean


# ---------------------------------------------------------------------------
# Payload slimming
# ---------------------------------------------------------------------------


def test_default_payload_is_slim(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    monkeypatch.setattr("app.main._resolve_kits", lambda **k: _full_result())

    result = _run(tool.fn(task="add JWT auth"))

    # Diagnostics-only fields are stripped from the default response.
    assert "engine" not in result
    assert "coverage" not in result
    assert "_diagnostics" not in result
    kit = result["kits"][0]
    assert "score" not in kit
    assert "confidence" not in kit
    assert "reasons" not in kit
    # Decision-driving fields are kept.
    assert kit["name"] == "module-auth-oidc"
    assert kit["summary"] == "OIDC auth"
    assert "always_load_markdown" in kit
    assert "fetch_on_demand" in kit
    assert result["confidence"] == "medium"


def test_include_diagnostics_keeps_full_detail(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    monkeypatch.setattr("app.main._resolve_kits", lambda **k: _full_result())

    result = _run(tool.fn(task="add JWT auth", include_diagnostics=True))

    # Nothing is stripped when diagnostics are requested.
    assert result["engine"] == "hybrid+rerank"
    assert result["coverage"] == 1.0
    assert result["kits"][0]["score"] == 92
    assert "_diagnostics" in result


def test_ctx_without_session_id_inlines(monkeypatch) -> None:
    # A context lacking a session_id attribute must not break threading and
    # resolves with session_id=None (no dedup).
    tool = _get_tool("resolve_kits")
    captured: dict = {}

    def _fake_resolve(**kwargs):
        captured.update(kwargs)
        return _full_result()

    monkeypatch.setattr("app.main._resolve_kits", _fake_resolve)
    _run(tool.fn(task="add JWT auth", ctx=_FakeCtx()))
    assert captured["session_id"] is None


def test_ctx_session_id_is_threaded(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    captured: dict = {}

    def _fake_resolve(**kwargs):
        captured.update(kwargs)
        return _full_result()

    monkeypatch.setattr("app.main._resolve_kits", _fake_resolve)
    ctx = _FakeCtx()
    ctx.session_id = "mcp-session-abc"
    _run(tool.fn(task="add JWT auth", ctx=ctx))
    assert captured["session_id"] == "mcp-session-abc"


def test_diagnostics_absent_by_default(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    monkeypatch.setattr("app.main._resolve_kits", lambda **k: _full_result())

    result = _run(tool.fn(task="add JWT auth"))

    assert "_diagnostics" not in result


def test_diagnostics_reports_clarification_used(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    calls: list[str] = []

    async def _fake_resolve_once(task, **kwargs):
        calls.append(task)
        if len(calls) == 1:
            return {
                **_full_result(),
                "confidence": "low",
                "gap": {"detected": True},
            }
        return _full_result()

    async def _fake_elicit(ctx, message):
        return "python fastapi backend"

    monkeypatch.setattr("app.main._resolve_once", _fake_resolve_once)
    monkeypatch.setattr("app.main._elicit_text", _fake_elicit)

    result = _run(
        tool.fn(
            task="do stuff",
            include_diagnostics=True,
            ctx=_FakeCtx(elicitation=True),
        )
    )

    assert len(calls) == 2
    assert result["_diagnostics"]["clarification_used"] is True


def test_instructions_point_at_one_shot_tool() -> None:
    assert "resolve_kits" in MCP_INSTRUCTIONS


def test_slim_payload_keeps_requires_tools() -> None:
    """Required tools are not diagnostics, so the slim payload keeps them."""
    from app.resolver import slim_response

    result = {
        "engine": "hybrid",
        "coverage": 1.0,
        "requires_tools": ["mail.send"],
        "kits": [
            {"name": "k", "score": 1, "requires_tools": ["mail.send"]},
        ],
    }
    slim = slim_response(result)
    assert slim["requires_tools"] == ["mail.send"]
    assert slim["kits"][0]["requires_tools"] == ["mail.send"]
    assert "score" not in slim["kits"][0]


def test_slim_payload_keeps_open_questions() -> None:
    """
    Ensure the lean payload keeps what the caller must still decide.
    """
    from app.resolver import slim_response

    question = {"reason": "no_match", "question": "?"}
    slim = slim_response(
        {
            "engine": "hybrid",
            "kits": [],
            "needs_clarification": question,
            "version_report": "report",
        }
    )
    assert (slim["needs_clarification"], slim["version_report"]) == (
        question,
        "report",
    )


_REMOVED_TOOLS = (
    "list_kits",
    "list_available_traits",
    "select_kits",
    "explain_kit_candidate",
    "get_kit_outline",
    "list_kit_versions",
)


def test_kit_tools_are_the_final_set() -> None:
    """
    Ensure the kit tools are exactly the kept set and the superseded
    discovery tools are not registered.
    """
    names = {tool.name for tool in asyncio.run(mcp.list_tools())}
    kept = {
        "resolve_kits",
        "get_kit",
        "search_kit_content",
        "compare_kit_versions",
    }
    assert (kept - names, names & set(_REMOVED_TOOLS)) == (set(), set())


def test_instructions_name_no_removed_tool() -> None:
    """
    Ensure the bundled instructions never point at a removed tool.
    """
    assert [t for t in _REMOVED_TOOLS if t in MCP_INSTRUCTIONS] == []
