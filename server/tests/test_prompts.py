"""Tests for canned prompt definitions."""

from __future__ import annotations

import pytest

from app.prompts import get_canned_prompt, list_canned_prompts
from app.templating import render_asset


def test_list_canned_prompts_has_expected_entries() -> None:
    prompts = list_canned_prompts()
    names = {prompt["name"] for prompt in prompts}
    assert names == {
        "greet",
        "using_quartermaster",
        "integrate_project",
        "legacy_assessment",
        "bootstrap_sequence",
        "capability_extension",
        "tech_debt_modernization",
        "bootstrap_project_skills",
        "audit_project_skills",
        "maintain_project_skills",
        "quartermaster_pin_file",
        "catalog_evaluation",
    }


def test_pin_file_prompt_documents_schema_and_workflow() -> None:
    body = get_canned_prompt("quartermaster_pin_file")["prompt_template"]
    assert ".quartermaster.toml" in body
    assert "[kits]" in body
    assert "version_report" in body
    # The server never writes the repo file; the agent does.
    assert "never writes" in body.lower()


def test_prompt_bodies_load_from_bundled_markdown() -> None:
    """Every prompt's body is sourced (non-empty) from its bundled markdown."""
    for prompt in list_canned_prompts():
        assert prompt["prompt_template"].strip()


def test_render_asset_loads_bundled_prompt() -> None:
    """The templating loader resolves a bundled prompt asset by path."""
    body = render_asset("prompts", "audit-project-skills.md")
    assert "Audit Project Skills" in body


def test_no_prompt_mentions_traits() -> None:
    """Ensure no canned prompt still teaches the removed trait vocabulary.

    ``integrate_project`` is exempt: it names the old vocabulary only to
    recognise and replace past versions of the Quartermaster section.
    """
    for prompt in list_canned_prompts():
        if prompt["name"] == "integrate_project":
            continue
        assert "trait" not in prompt["prompt_template"].lower(), prompt["name"]


def test_get_canned_prompt_returns_prompt() -> None:
    prompt = get_canned_prompt("legacy_assessment")
    assert prompt["title"] == "Legacy Project Diagnostic"
    assert "prompt_template" in prompt


def test_get_canned_prompt_unknown_raises_keyerror() -> None:
    with pytest.raises(KeyError):
        get_canned_prompt("missing")


def test_catalog_evaluation_leads_with_docker_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The eval runbook must drive docker (no local Python assumed), and its
    image tag must default to the published alpha channel."""
    monkeypatch.delenv("QM_APP_CHANNEL", raising=False)
    body = get_canned_prompt("catalog_evaluation")["prompt_template"]
    assert "ghcr.io/exhuma/quartermaster:alpha" in body
    # No leftover placeholder, and docker precedes the bare-python fallback.
    assert "<quartermaster-image>" not in body
    assert body.index("docker run") < body.index(
        "QM_KITS_ROOT=<catalog-root> python -m app.eval"
    )


def test_catalog_evaluation_image_tracks_build_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A non-alpha build hands out its own channel's image tag."""
    monkeypatch.setenv("QM_APP_CHANNEL", "beta")
    body = get_canned_prompt("catalog_evaluation")["prompt_template"]
    assert "ghcr.io/exhuma/quartermaster:beta" in body
    assert "ghcr.io/exhuma/quartermaster:alpha" not in body
