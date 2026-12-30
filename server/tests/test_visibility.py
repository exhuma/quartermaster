"""
Tests for who sees which kit and prompt, and under which address.

``test_hidden_kits`` checks that no surface shows more than this, and
``test_names`` what the surfaces make of an ambiguous name.
"""

from __future__ import annotations

import asyncio

import pytest
from fastmcp import Client
from purveyor.spaces.models import RoleGrant, Space
from sqlalchemy import select

from app.catalog.errors import AmbiguousNameError
from app.identity import reset_caller, set_caller
from app.main import mcp
from app.resolver import resolve_kits
from app.visibility import VisibleCatalog, visible_catalog
from tests.callers import ADMIN
from tests.catalogs import (
    READER,
    Spaces,
    signed_in,
    transaction,
    write_kit,
    write_prompt,
)


def _seen(user: str = READER, *roles: str) -> VisibleCatalog:
    with signed_in(user, *roles):
        return visible_catalog()


def _kits(catalog: VisibleCatalog) -> dict[str, str]:
    """Return the space of each kit by the address the lists show."""
    listed = {kit.address: kit.space for kit in catalog.kits}
    assert len(listed) == len(catalog.kits)
    return listed


@pytest.fixture()
def two_spaces(spaces: Spaces) -> Spaces:
    """``design`` and ``events`` both have a kit and a prompt ``tone``."""
    for space in ("design", "events"):
        folder = spaces.folder(space)
        write_kit(folder, "tone", f"tune the {space} orchestra")
        write_prompt(folder, "tone", f"Tune for {space}.")
        write_kit(folder, f"{space}-only", space)
        spaces.sync(space)
    return spaces


def test_the_bare_name_works_while_one_visible_kit_has_it(
    two_spaces: Spaces,
) -> None:
    """Ensure lists show the shortest name that works, ``space/name`` always
    works, and an ambiguous name leads to the candidates the caller sees."""
    both = _seen()
    assert _kits(both) == {
        "design/tone": "design",
        "events/tone": "events",
        "design-only": "design",
        "events-only": "events",
    }
    for find in (both.find_kit, both.find_prompt):
        with pytest.raises(AmbiguousNameError) as failed:
            find("tone")
        assert failed.value.candidates == ("design/tone", "events/tone")
        found = find("events/tone")
        assert found is not None and found.space == "events"

    two_spaces.let("bob", "design", "read")
    one = _seen("bob")
    assert _kits(one) == {"tone": "design", "design-only": "design"}
    assert [p.address for p in one.prompts] == ["tone"]
    for find in (one.find_kit, one.find_prompt):
        for name in ("tone", "design/tone"):
            assert find(name) is not None
        for name in ("events/tone", "/tone", "design/", "x/design/tone", ""):
            assert find(name) is None


def test_only_the_permission_to_read_shows_anything(
    two_spaces: Spaces,
) -> None:
    """Ensure neither managing a space nor being an admin shows its kits, a
    role with ``read`` does, and what somebody loses is gone at once."""
    two_spaces.let("bob", "design", "manage")
    assert _seen("bob", ADMIN).spaces == {}

    with transaction() as session:
        space_id = session.scalar(
            select(Space.id).where(Space.slug == "events")
        )
        session.add(
            RoleGrant(space_id=space_id, role="crew", permissions=["read"])
        )
    assert set(_seen("bob", "crew").spaces) == {"events"}

    two_spaces.let("bob", "design", "read")
    assert set(_seen("bob").spaces) == {"design"}
    two_spaces.let("bob", "design")
    assert _seen("bob").spaces == {}
    with transaction() as session:
        session.delete(
            session.scalars(select(Space).where(Space.slug == "design")).one()
        )
    assert set(_seen().spaces) == {"events"}


def test_nobody_sees_nothing(two_spaces: Spaces) -> None:
    """Ensure code outside a request, which has no caller, gets no kits."""
    token = set_caller(None)
    try:
        assert visible_catalog().spaces == {}
    finally:
        reset_caller(token)


def test_the_first_source_wins(spaces: Spaces) -> None:
    """Ensure of two kits of one name in a space the one of the first source
    counts, and so do the rules of all sources."""
    for source in ("first", "second"):
        folder = spaces.folder("crew", source)
        write_kit(folder, "tone", source)
        write_prompt(folder, "tone", source)
        write_kit(folder, f"only-{source}", source)
        other = "second" if source == "first" else "first"
        (folder / "catalog.toml").write_text(f'mandatory = ["only-{other}"]')
        spaces.sync("crew", source)

    catalog = _seen()
    kit, prompt = catalog.find_kit("tone"), catalog.find_prompt("tone")
    assert kit is not None and prompt is not None
    assert kit.kit.index("v1").summary == "How to first, v1."
    assert prompt.prompt.text.description == "first"
    assert [k.name for k in catalog.kits if k.mandatory] == [
        "only-first",
        "only-second",
    ]


def test_a_space_decides_about_its_own_kits_only(spaces: Spaces) -> None:
    """Ensure neither the mandatory kits nor the domains of a space reach a
    kit of another one, and domains with one id are told apart."""
    rules = 'mandatory = ["tone"]\n[domains.music]\ndescription = "{}"\n'
    for space, text in {
        "design": rules.format("Songs."),
        "events": rules.format("Concerts.").replace("tone", "design/tone"),
        "legal": "[domains.law]\ndescription = 'Law.'",
    }.items():
        folder = spaces.folder(space)
        write_kit(folder, "tone", space, domains=["music", "law"])
        (folder / "catalog.toml").write_text(text)
        spaces.sync(space)

    catalog = _seen()
    assert [kit.address for kit in catalog.kits if kit.mandatory] == [
        "design/tone"
    ]
    assert {
        kit.space: [d.id for d in catalog.domains_of(kit, "v1")]
        for kit in catalog.kits
    } == {
        "design": ["design/music"],
        "events": ["events/music"],
        "legal": ["law"],
    }
    assert catalog.domains["events/music"].description == "Concerts."


def test_a_mandatory_kit_is_listed_past_the_limit(spaces: Spaces) -> None:
    """Ensure everybody who reads a space is pointed at its mandatory kits,
    whatever the task, without their text."""
    folder = spaces.folder()
    write_kit(folder, "bread", "bake bread")
    write_kit(folder, "tone", "answer letters")
    (folder / "catalog.toml").write_text('mandatory = ["tone"]')
    spaces.sync()

    bread, tone = resolve_kits(task="bake bread", limit=1)["kits"]
    assert (bread["name"], bread.get("mandatory")) == ("bread", None)
    assert (tone["name"], tone["mandatory"]) == ("tone", True)
    assert "always_load_markdown" not in tone


def test_callers_do_not_get_each_others_kits_from_a_cache(
    two_spaces: Spaces,
) -> None:
    """Ensure two people with a kit of one name each keep getting their own,
    also in one MCP session and when the other was served just before."""

    def served(space: str) -> list[str]:
        async def ask() -> list[str]:
            async with Client(mcp) as client:
                read = await client.read_resource("skill://v1/tone/SKILL.md")
                found = await client.call_tool(
                    "search_kit_content", {"query": "tune the orchestra"}
                )
            return [read[0].text, str(found.data)]

        with signed_in(space):
            offered = resolve_kits(
                task="tune the orchestra", session_id="one-session"
            )
            delivered.append(offered["kits"][0].get("already_delivered", []))
            return [str(offered), *asyncio.run(ask())]

    for space in ("design", "events"):
        two_spaces.let(space, space, "read")
    delivered: list[list[str]] = []
    for _ in range(2):
        for space, other in (("design", "events"), ("events", "design")):
            for text in served(space):
                assert f"tune the {space} orchestra" in text
                assert other not in text
    # Only a caller's own second request finds the section delivered.
    assert [bool(ids) for ids in delivered] == [False, False, True, True]
