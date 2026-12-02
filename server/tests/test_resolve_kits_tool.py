"""Tests for the ``resolve_kits`` MCP tool wrapper and its instructions.

The wrapper is async: it may elicit a clarification from the client, then
delegates the (synchronous) inference, selection and assembly to
:func:`app.resolver.resolve_kits` in a worker thread.
"""

from __future__ import annotations

import asyncio

import pytest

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
    sentinel = {"engine": "lexical", "kits": []}
    captured: dict = {}

    def _fake_resolve(**kwargs):
        captured.update(kwargs)
        return sentinel

    monkeypatch.setattr("app.main._resolve_kits", _fake_resolve)
    result = _run(tool.fn(task="add a FastAPI endpoint", limit=3))
    assert result is sentinel
    assert captured["task"] == "add a FastAPI endpoint"
    assert captured["limit"] == 3


def test_resolve_kits_wrapper_maps_value_error(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")

    def _raise(**kwargs):
        raise ValueError("task must not be empty")

    monkeypatch.setattr("app.main._resolve_kits", _raise)
    with pytest.raises(ValueError, match="task"):
        _run(tool.fn(task=""))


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
            "engine": "lexical",
            "kits": [],
            "confidence": "high",
            "broadening_recommended": False,
            "inferred_traits": {
                "languages": [],
                "frameworks": ["fastapi"],
                "capabilities": [],
                "contexts": [],
            },
        }

    monkeypatch.setattr("app.main._elicit_text", _fake_elicit)
    monkeypatch.setattr("app.main._resolve_kits", _fake_resolve)
    _run(tool.fn(task="   ", ctx=_FakeCtx(elicitation=True)))
    # The elicited task replaced the empty one.
    assert captured["task"] == "build a fastapi service"


def test_empty_task_raises_when_elicitation_unsupported(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")

    def _raise(**kwargs):
        raise ValueError("task must not be empty")

    monkeypatch.setattr("app.main._resolve_kits", _raise)
    # ctx present but client does not support elicitation → legacy behaviour.
    with pytest.raises(ValueError, match="task"):
        _run(tool.fn(task="", ctx=_FakeCtx(elicitation=False)))


def test_low_confidence_elicits_and_reresolves(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    calls: list[str] = []

    async def _fake_resolve_once(task, **kwargs):
        calls.append(task)
        if len(calls) == 1:
            return {
                "engine": "lexical",
                "kits": [],
                "confidence": "low",
                "broadening_recommended": True,
                "inferred_traits": {
                    "languages": [],
                    "frameworks": [],
                    "capabilities": [],
                    "contexts": [],
                },
            }
        return {
            "engine": "lexical",
            "kits": [{"name": "kit-alpha"}],
            "confidence": "high",
            "broadening_recommended": False,
            "inferred_traits": {
                "languages": ["python"],
                "frameworks": ["fastapi"],
                "capabilities": [],
                "contexts": [],
            },
        }

    async def _fake_elicit(ctx, message):
        return "it's a python fastapi backend"

    monkeypatch.setattr("app.main._resolve_once", _fake_resolve_once)
    monkeypatch.setattr("app.main._elicit_text", _fake_elicit)
    result = _run(tool.fn(task="do stuff", ctx=_FakeCtx(elicitation=True)))
    # Re-resolved once with the enriched task.
    assert len(calls) == 2
    assert "do stuff" in calls[1]
    assert "python fastapi" in calls[1]
    assert result["confidence"] == "high"


def test_low_confidence_no_reresolve_when_user_declines(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    calls: list[str] = []

    async def _fake_resolve_once(task, **kwargs):
        calls.append(task)
        return {
            "engine": "lexical",
            "kits": [],
            "confidence": "low",
            "broadening_recommended": True,
            "inferred_traits": {
                "languages": [],
                "frameworks": [],
                "capabilities": [],
                "contexts": [],
            },
        }

    async def _decline(ctx, message):
        return None  # user declined / cancelled

    monkeypatch.setattr("app.main._resolve_once", _fake_resolve_once)
    monkeypatch.setattr("app.main._elicit_text", _decline)
    result = _run(tool.fn(task="do stuff", ctx=_FakeCtx(elicitation=True)))
    # No second resolve: best-effort first result is returned.
    assert len(calls) == 1
    assert result["confidence"] == "low"


def _weak_but_inferred(confidence: str) -> dict:
    return {
        "engine": "lexical",
        "kits": [{"name": "kit-alpha"}],
        "confidence": confidence,
        "broadening_recommended": True,
        "inferred_traits": {
            "languages": ["python"],
            "frameworks": [],
            "capabilities": [],
            "contexts": [],
        },
    }


def test_low_label_with_traits_elicits(monkeypatch) -> None:
    """
    Ensure a "low" selection with inferred traits triggers clarification.
    """
    tool = _get_tool("resolve_kits")
    calls: list[str] = []
    prompts: list[str] = []

    async def _fake_resolve_once(task, **kwargs):
        calls.append(task)
        return _weak_but_inferred("low")

    async def _fake_elicit(ctx, message):
        prompts.append(message)
        return None

    monkeypatch.setattr("app.main._resolve_once", _fake_resolve_once)
    monkeypatch.setattr("app.main._elicit_text", _fake_elicit)
    _run(tool.fn(task="do stuff", ctx=_FakeCtx(elicitation=True)))
    assert len(prompts) == 1


def test_medium_label_with_traits_does_not_elicit(monkeypatch) -> None:
    """
    Ensure a "medium" selection is returned without clarifying.

    The selector reports confidence as a label; comparing it against a
    numeric threshold used to raise ``TypeError`` on this path.
    """
    tool = _get_tool("resolve_kits")
    prompts: list[str] = []

    async def _fake_resolve_once(task, **kwargs):
        return _weak_but_inferred("medium")

    async def _fake_elicit(ctx, message):
        prompts.append(message)
        return None

    monkeypatch.setattr("app.main._resolve_once", _fake_resolve_once)
    monkeypatch.setattr("app.main._elicit_text", _fake_elicit)
    result = _run(tool.fn(task="do stuff", ctx=_FakeCtx(elicitation=True)))
    assert prompts == []
    assert result["confidence"] == "medium"


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


def _full_result() -> dict:
    return {
        "engine": "llm",
        "inferred_traits": {
            "languages": ["python"],
            "frameworks": ["fastapi"],
            "capabilities": ["authentication"],
            "contexts": [],
            "provenance": [
                {
                    "category": "capabilities",
                    "value": "authentication",
                    "source": "llm",
                }
            ],
        },
        "confidence": 0.82,
        "coverage": 0.75,
        "broadening_recommended": False,
        "kits": [
            {
                "name": "module-auth-oidc",
                "version": "v1",
                "score": 92,
                "confidence": "high",
                "reasons": ["match:capabilities"],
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
    assert diag["engine"] == "llm"
    assert diag["coverage"] == 0.75
    assert diag["selection_confidence"] == 0.82
    assert diag["clarification_used"] is False
    assert diag["trait_provenance"] == [
        {
            "category": "capabilities",
            "value": "authentication",
            "source": "llm",
        }
    ]
    assert diag["kit_scores"] == [
        {
            "name": "module-auth-oidc",
            "score": 92,
            "confidence": "high",
            "reasons": ["match:capabilities"],
        }
    ]
    assert "Quartermaster Insights" in diag["report_instruction"]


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
    assert "provenance" not in result["inferred_traits"]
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
    assert result["inferred_traits"]["languages"] == ["python"]
    assert result["confidence"] == 0.82
    assert result["broadening_recommended"] is False


def test_include_diagnostics_keeps_full_detail(monkeypatch) -> None:
    tool = _get_tool("resolve_kits")
    monkeypatch.setattr("app.main._resolve_kits", lambda **k: _full_result())

    result = _run(tool.fn(task="add JWT auth", include_diagnostics=True))

    # Nothing is stripped when diagnostics are requested.
    assert result["engine"] == "llm"
    assert result["coverage"] == 0.75
    assert result["inferred_traits"]["provenance"]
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
                "broadening_recommended": True,
                "inferred_traits": {
                    "languages": [],
                    "frameworks": [],
                    "capabilities": [],
                    "contexts": [],
                    "provenance": [],
                },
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
    from app.main import _slim_payload

    result = {
        "engine": "lexical",
        "coverage": 1.0,
        "requires_tools": ["mail.send"],
        "kits": [
            {"name": "k", "score": 1, "requires_tools": ["mail.send"]},
        ],
    }
    slim = _slim_payload(result)
    assert slim["requires_tools"] == ["mail.send"]
    assert slim["kits"][0]["requires_tools"] == ["mail.send"]
    assert "score" not in slim["kits"][0]
