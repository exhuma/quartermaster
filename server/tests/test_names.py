"""
Tests for what every surface makes of a name that several spaces use.

Which address means which kit is covered by ``test_visibility``.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.skills import SkillsClientExtension

from app.main import _register_exception_handlers, mcp
from app.media_types import VENDOR_MEDIA_TYPE
from app.resolver import pending_clarification, resolve_kits
from app.routers import kits_admin, prompts_admin
from tests.catalogs import Spaces, signed_in, write_kit, write_prompt

CANDIDATES = "design/tone, events/tone"


@pytest.fixture()
def tones(spaces: Spaces) -> Spaces:
    """Three spaces with a kit and a prompt ``tone``. ``ada`` reads them all;
    ``bob`` reads ``design`` and ``events``."""
    for space in ("design", "events", "hidden"):
        folder = spaces.folder(space)
        write_kit(folder, "tone", f"tune for {space}", ("v1", "v2"))
        write_prompt(folder, "tone", f"Tune for {space}.")
        spaces.sync(space)
    for space in ("design", "events"):
        spaces.let("bob", space, "read")
    return spaces


async def _refusal(call: Any) -> str:
    with pytest.raises(Exception) as failed:  # noqa: PT011 - each its own
        await call
    return str(failed.value)


def test_an_ambiguous_name_leads_to_the_visible_candidates(
    tones: Spaces,
) -> None:
    """Ensure tools, prompts, skills and resources all name the addresses to
    use instead, and never one of a space the caller does not read."""

    async def ask() -> dict[str, str]:
        async with Client(mcp, extensions=[SkillsClientExtension()]) as client:
            call = client.call_tool
            versions = {"from_version": "v1", "to_version": "v2"}
            uri = "skill://v1/tone/SKILL.md"
            return {
                "tool": await _refusal(call("get_kit", {"name": "tone"})),
                "compare": await _refusal(
                    call("compare_kit_versions", {"name": "tone", **versions})
                ),
                "prompt tool": await _refusal(
                    call("get_catalog_prompt", {"name": "tone"})
                ),
                "prompt": await _refusal(client.get_prompt("tone")),
                "resource": await _refusal(client.read_resource(uri)),
                "skill": await _refusal(client.get_skill_mcp(uri)),
            }

    with signed_in("bob"):
        answers = asyncio.run(ask())
    for surface, answer in answers.items():
        assert CANDIDATES in answer, surface
        assert "hidden" not in answer, surface


def test_the_rest_api_answers_409(tones: Spaces) -> None:
    """Ensure a page without the space gets the candidates, and with it the
    kit."""
    app = FastAPI()
    app.include_router(kits_admin.router)
    app.include_router(prompts_admin.router)
    _register_exception_handlers(app)
    client = TestClient(app, headers={"Accept": VENDOR_MEDIA_TYPE})
    with signed_in("bob"):
        for kind in ("kits", "prompts"):
            url = f"/api/{kind}/tone"
            refused = client.get(url)
            assert refused.status_code == 409
            assert CANDIDATES in refused.json()["detail"]
            assert "hidden" not in refused.text
            found = client.get(f"{url}?space=events").json()
            assert (found["space"], found["address"]) == (
                "events",
                "events/tone",
            )


def test_offers_and_pins_use_addresses(tones: Spaces) -> None:
    """Ensure an agent can load what it is offered, a pin with the space
    counts for that kit alone, and one that means no kit is explained."""
    with signed_in("bob"):
        offered = resolve_kits(
            task="tune for the orchestra",
            pins={"events/tone": "v1", "tone": "v1"},
        )
    kits = {kit["name"]: kit for kit in offered["kits"]}
    assert {name: kit["version"] for name, kit in kits.items()} == {
        "design/tone": "v2",
        "events/tone": "v1",
    }
    assert kits["events/tone"]["skill"] == "skill://v1/events/tone/SKILL.md"
    (warning,) = offered["warnings"]
    assert warning["kit"] == "tone" and CANDIDATES in warning["error"]
    assert "hidden" not in str(offered)


@pytest.mark.parametrize(
    ("spaces_of_user", "reason"),
    [((), "in no space yet"), (("empty",), "have no kits yet")],
)
def test_an_agent_learns_why_there_are_no_kits(
    tones: Spaces, spaces_of_user: tuple[str, ...], reason: str
) -> None:
    """Ensure somebody without kits hears what to do, once and with an
    address, instead of filing a gap; and who has kits hears nothing."""
    write_prompt(tones.folder("empty"), "only")
    tones.sync("empty")
    for space in spaces_of_user:
        tones.let("eve", space, "read")
    with signed_in("eve"):
        answer = resolve_kits(task="tune the orchestra")
    assert answer["kits"] == [] and answer["gap"] is None
    assert reason in answer["no_kits"]
    assert "http://localhost:8000/spaces" in answer["no_kits"]
    assert "hidden" not in str(answer)
    asked = {"task_given": True, "session_id": None, "context": None}
    assert pending_clarification(answer, **asked) is None
    assert "no_kits" not in resolve_kits(task="tune the orchestra")
