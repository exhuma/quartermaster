"""Tests for the server-level MCP usage instructions."""

from __future__ import annotations

from app.main import MCP_INSTRUCTIONS, mcp


def test_server_ships_instructions() -> None:
    assert mcp.instructions == MCP_INSTRUCTIONS
    assert MCP_INSTRUCTIONS.strip()


def test_instructions_describe_per_task_reflection() -> None:
    text = MCP_INSTRUCTIONS.lower()
    # The intended workflow: per-task reflection, not a hard-coded list.
    assert "per task" in text
    assert "claude.md" in text  # discourages hard-coding a fixed kit list
    # The discovery and loading tools.
    for tool in ("resolve_kits", "get_kit", "search_kit_content"):
        assert tool in MCP_INSTRUCTIONS
    assert "traits" not in text


def test_instructions_lead_with_one_shot_tool() -> None:
    """`resolve_kits` is presented as the default, ahead of the other tools.

    Agents follow the first concrete instruction they are given; if another
    tool comes first they never reach the one-shot tool (the real failure mode
    we observed). The default path must be introduced before the fallback.
    """
    text = MCP_INSTRUCTIONS
    assert "resolve_kits" in text
    assert text.index("resolve_kits") < text.index("get_kit")
    assert text.index("resolve_kits") < text.index("search_kit_content")


def test_instructions_say_how_to_retry_when_nothing_matches() -> None:
    """The description tells agents to add detail before giving up, and
    what low confidence means."""
    text = " ".join(MCP_INSTRUCTIONS.split())
    assert "When nothing matches, say more." in text
    assert "`confidence` `low`" in text


def test_instructions_point_to_bootstrap_prompt_registry() -> None:
    """The description points at the prompt registry for the full routine.

    It references the discovery tools generically rather than hard-coding a
    single fixed prompt name, so the bootstrap artifact can evolve.
    """
    assert "list_prompts" in MCP_INSTRUCTIONS
    assert "get_prompt" in MCP_INSTRUCTIONS


def test_instructions_cover_version_pinning() -> None:
    """The description tells agents how to pass and record kit pins."""
    text = MCP_INSTRUCTIONS
    # Pins are tool arguments first; the repo file is one place to keep them.
    assert "pins={" in text
    assert 'pin="' in text
    assert ".quartermaster.toml" in text
    assert "version_report" in text
    # Points at the canonical pin-file prompt for the file's schema.
    assert "quartermaster_pin_file" in text


def test_instructions_cover_open_questions() -> None:
    """
    Ensure the description tells unattended agents how to opt out of being
    asked and where open questions come back instead.
    """
    text = MCP_INSTRUCTIONS
    terms = ("interactive=false", "needs_clarification")
    assert all(term in text for term in terms)


def test_instructions_cover_context() -> None:
    """The description tells agents to pass a context and what no_context
    means."""
    text = " ".join(MCP_INSTRUCTIONS.split())
    assert 'context="' in text
    assert "`Context:` line" in text
    assert "`no_context`" in text
    assert "once per conversation" in text


def test_instructions_name_the_conversation_early() -> None:
    """Ensure clients that cut the text at 4096 characters keep what makes
    agents open kits and pass their session_id."""
    start = MCP_INSTRUCTIONS[:4096]
    assert "`next_step`" in start
    assert "`session_id`" in start
