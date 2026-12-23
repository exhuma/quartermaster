"""
Tests for who sees which kit, and under which address.

``test_hidden_kits`` checks that no surface shows more than this.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastmcp import Client

from app import retrieval_index, session_ledger
from app.authz import AccessDeniedError
from app.catalog.layering import PRIVATE_LAYER_NAME
from app.config import get_settings
from app.domains import load_registry
from app.kits import KitLayerNotFoundError, read_kit, visible_catalog
from app.main import mcp
from app.private_kits import private_root_for
from app.resolver import resolve_kits
from app.services import kit_access, kit_service
from app.skills import catalog as skills_catalog
from app.visibility import Caller, VisibleCatalog
from tests.team_catalogs import (
    EDITOR,
    configure_layers,
    signed_in,
    write_kit,
    write_rules,
)

DESIGN = frozenset({"r-design"})
EVENTS = frozenset({"r-events"})
BOTH = DESIGN | EVENTS


@pytest.fixture()
def layers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[dict[str, Path]]:
    """Two company-wide layers with two teams' layers around them."""
    yield configure_layers(
        monkeypatch,
        tmp_path,
        {
            "events": "r-events",
            "base": None,
            "design": "r-design",
            "overlay": None,
            "programming": "r-programming",
        },
    )
    skills_catalog.clear_cache()
    retrieval_index.clear_caches()
    session_ledger.reset_for_tests()
    get_settings.cache_clear()


def _owner(catalog: VisibleCatalog, address: str) -> str | None:
    """Return the layer an address leads to."""
    kit = catalog.find(address)
    return None if kit is None else kit.layer.name


def _listing(catalog: VisibleCatalog) -> dict[str, str]:
    """Return the owning layer by listed address."""
    listing = {kit.address: kit.layer.name for kit in catalog.kits}
    assert len(listing) == len(catalog.kits)
    return listing


def test_the_bare_name_goes_to_the_first_holder(
    layers: dict[str, Path],
) -> None:
    """Ensure private comes before company-wide, own teams in config order
    and subscribed kits, each kit is listed once and the others stay reachable
    as ``team/name``."""
    write_kit(layers["programming"], "tone", "programming")
    write_rules(layers["programming"], offer=["tone"])
    write_rules(layers["design"], subscribe={"programming/tone": "v1"})
    write_kit(layers["design"], "tone", "design")
    write_kit(layers["events"], "tone", "events")

    assert _listing(visible_catalog(Caller(None, DESIGN))) == {
        "tone": "design",
        "programming/tone": "programming",
    }
    both = visible_catalog(Caller(None, BOTH))
    assert _listing(both) == {
        "tone": "events",
        "design/tone": "design",
        "programming/tone": "programming",
    }
    assert _owner(both, "events/tone") == "events"

    write_kit(layers["base"], "tone", "base")
    write_kit(layers["overlay"], "tone", "overlay")
    everything = {
        "tone": "overlay",
        "events/tone": "events",
        "design/tone": "design",
        "programming/tone": "programming",
    }
    assert _listing(visible_catalog(Caller(None, BOTH))) == everything

    write_kit(private_root_for("ada"), "tone", "private")
    mine = _listing(visible_catalog(Caller("ada", BOTH)))
    assert mine == {**everything, "tone": PRIVATE_LAYER_NAME}
    assert _owner(visible_catalog(Caller("bob")), "tone") == "overlay"


@pytest.mark.parametrize(
    "address",
    [
        "",
        "/",
        "/tone",
        "design/",
        "design/tone/v1",
        "design/../base/tone",
        "../design/tone",
        "base/tone",
        "Design/tone",
        "programming/tone",
        "nobody/tone",
    ],
)
def test_other_addresses_lead_nowhere(
    layers: dict[str, Path], address: str
) -> None:
    """Ensure malformed addresses, company-wide layers in place of a team
    and teams the caller is not in are no kit."""
    for layer in layers.values():
        write_kit(layer, "tone", "anything")
    assert visible_catalog(Caller(None, DESIGN)).find(address) is None


def test_a_team_kit_takes_nothing_from_a_company_kit_of_its_name(
    layers: dict[str, Path],
) -> None:
    """Ensure binding sections reach the company-wide overlay but never a
    team's kit."""
    for layer in ("base", "overlay", "design"):
        write_kit(layers[layer], "tone", layer)
    index = Path("tone/v1/instructions/index.toml")
    both = (layers["base"] / index).read_text()
    (layers["base"] / index).write_text(f"{both}binding = true\n")
    first = both[: both.rindex("[[sections]]")]
    (layers["overlay"] / index).write_text(first)
    text = {
        name: read_kit(name, subject=Caller(None, DESIGN))
        for name in ("tone", "design/tone")
    }
    assert "Always overlay" in text["tone"]
    assert "Sometimes base" in text["tone"]
    assert "Always design" in text["design/tone"]
    assert "base" not in text["design/tone"]
    assert "overlay" not in text["design/tone"]


def test_a_team_gets_another_teams_kit_by_offer_and_subscription_only(
    layers: dict[str, Path],
) -> None:
    """Ensure neither an offer nor a subscription alone gives a team a kit,
    both together give that team that one kit read-only, and it is gone when
    either ends, broken rules included."""
    write_kit(layers["programming"], "review", "review")
    write_kit(layers["programming"], "secret", "keep secrets")

    def listed(roles: frozenset[str]) -> set[str]:
        return set(_listing(visible_catalog(Caller(None, roles))))

    write_rules(layers["programming"], offer=["review"])
    assert listed(DESIGN) == set()
    wanted = {"programming/review": "v1", "programming/secret": "v1"}
    write_rules(layers["design"], subscribe=wanted)
    assert listed(DESIGN) == {"review"}
    assert listed(EVENTS) == set()
    with signed_in("r-design", EDITOR):
        assert kit_access.readable_kit("programming", "review")
        with pytest.raises(AccessDeniedError):
            kit_access.writable_kit("review")
        for refused in (kit_access.readable_layer, kit_access.writable_layer):
            with pytest.raises(KitLayerNotFoundError):
                refused("programming")

    write_rules(layers["programming"])
    assert listed(DESIGN) == set()
    write_rules(layers["programming"], offer=["review"])
    assert listed(DESIGN) == {"review"}
    (layers["design"] / "catalog.toml").write_text("[subscribe\n")
    assert listed(DESIGN) == set()


def test_a_subscription_follows_its_major(layers: dict[str, Path]) -> None:
    """Ensure a team is served the major it subscribes to when a newer one
    appears, a member of two teams gets the newest of theirs, and a major that
    is gone gives nothing."""
    write_kit(layers["programming"], "review", "review", ("v1", "v2", "v3"))
    write_rules(layers["programming"], offer=["review"])
    write_rules(layers["design"], subscribe={"programming/review": "v1"})
    write_rules(layers["events"], subscribe={"programming/review": "v2"})

    found = visible_catalog(Caller(None, DESIGN)).find("review")
    assert found is not None and list(found.versions) == ["v1"]
    both = visible_catalog(Caller(None, BOTH)).find("review")
    assert both is not None and list(both.versions) == ["v1", "v2"]

    write_rules(layers["design"], subscribe={"programming/review": "v9"})
    assert visible_catalog(Caller(None, DESIGN)).kits == ()


def test_only_somebody_who_browses_sees_an_offer(
    layers: dict[str, Path],
) -> None:
    """Ensure an offer without subscription is found under its full address in
    all its majors by a browsing caller, never by its bare name, and what is
    not offered stays hidden."""
    write_kit(layers["programming"], "review", "review", ("v1", "v2"))
    write_kit(layers["programming"], "secret", "keep secrets")
    write_rules(layers["programming"], offer=["review"])

    browsing = visible_catalog(Caller(None, DESIGN, browsing=True))
    assert _listing(browsing) == {"programming/review": "programming"}
    assert browsing.find("review") is None
    offered = browsing.find("programming/review")
    assert offered is not None
    assert (offered.relation, offered.latest) == ("offered", "v2")

    write_rules(layers["design"], subscribe={"programming/review": "v1"})
    browsing = visible_catalog(Caller(None, DESIGN, browsing=True))
    followed = browsing.find("review")
    assert followed is not None
    assert (followed.relation, followed.latest) == ("subscribed", "v1")
    assert list(followed.versions) == ["v1", "v2"]


def test_broken_rules_and_kits_are_the_owning_teams_business(
    layers: dict[str, Path],
) -> None:
    """Ensure problems name a layer only to those who see all of it."""
    write_kit(layers["programming"], "review", "review")
    write_kit(layers["programming"], "broken", "broken")
    broken = layers["programming"] / "broken/v1/instructions/index.toml"
    broken.write_text("nonsense")
    write_rules(
        layers["programming"],
        offer=["review", "broken", "missing"],
        subscribe={"programming/review": "v1"},
    )
    write_rules(
        layers["design"],
        subscribe={
            "programming/review": "v1",
            "programming/broken": "v1",
            "programming/missing": "v1",
        },
    )

    (unknown_kit, own_kit) = sorted(
        visible_catalog(Caller(None, frozenset({"r-programming"}))).problems
    )
    assert "'missing'" in unknown_kit and "no such kit" in unknown_kit
    assert "'programming/review'" in own_kit and "its own" in own_kit
    design = visible_catalog(Caller(None, DESIGN))
    assert design.problems == []
    assert _listing(design) == {"review": "programming"}


def _domains(layer: Path, **descriptions: str) -> None:
    with (layer / "catalog.toml").open("a") as file:
        for domain_id, description in descriptions.items():
            file.write(
                f'[domains.{domain_id}]\ndescription = "{description}"\n'
            )


def test_a_subscribed_kit_brings_its_own_domains_and_changes_no_other(
    layers: dict[str, Path],
) -> None:
    """Ensure a team's offered kit adds only the domains the kit is
    tagged with, never replaces one the subscriber has, and that of two such
    teams the first in config order counts."""

    def tagged_kit(layer: str, name: str, *domains: str) -> None:
        write_kit(layers[layer], name, layer)
        index = layers[layer] / name / "v1" / "instructions" / "index.toml"
        index.write_text(f"domains = {list(domains)}\n{index.read_text()}")

    _domains(layers["base"], software="base", travel="base")
    _domains(layers["overlay"], travel="overlay")
    owners = ("events", "programming")
    write_rules(
        layers["design"], subscribe={f"{owner}/tone": "v1" for owner in owners}
    )
    _domains(layers["design"], colours="design")
    for owner in owners:
        tagged_kit(owner, "tone", "software", "travel", "colours", "music")
        write_rules(layers[owner], offer=["tone"])
        texts = dict.fromkeys(("software", "travel", "colours"), owner)
        _domains(layers[owner], music=owner, secret=owner, **texts)

    def registry(*roles: str) -> dict[str, str]:
        found, _ = load_registry(Caller(None, frozenset(roles)))
        return {d.id: d.description for d in found.values()}

    company_wide = {"software": "base", "travel": "overlay"}
    assert registry() == company_wide
    assert registry("r-design") == {
        **company_wide,
        "colours": "design",
        "music": "events",
    }
    # A team may give a company-wide domain another meaning for its members.
    # Layer order decides: "events" is below both company-wide layers.
    assert registry("r-programming")["software"] == "programming"
    assert registry("r-events")["software"] == "base"

    write_rules(layers["events"])
    assert registry("r-design")["music"] == "programming"


def test_callers_do_not_get_each_others_kits_from_a_cache(
    layers: dict[str, Path],
) -> None:
    """Ensure two teams with a kit of one name each keep getting their own,
    also in one MCP session and when the other was served just before."""
    for team in ("design", "events"):
        write_kit(layers[team], "tone", f"tune the {team} orchestra")

    def served(team: str) -> list[str]:
        async def ask() -> list[str]:
            async with Client(mcp) as client:
                read = await client.read_resource("skill://v1/tone/SKILL.md")
                found = await client.call_tool(
                    "search_kit_content", {"query": "tune the orchestra"}
                )
            return [read[0].text, str(found.data)]

        with signed_in(f"r-{team}", sub=team):
            offered = resolve_kits(
                task="tune the orchestra", session_id="one-session"
            )
            delivered.append(offered["kits"][0].get("already_delivered", []))
            return [str(offered), *asyncio.run(ask())]

    delivered: list[list[str]] = []
    for _ in range(2):
        for team, other in (("design", "events"), ("events", "design")):
            for text in served(team):
                assert f"tune the {team} orchestra" in text
                assert other not in text
    # Only a caller's own second request finds the section delivered.
    assert [bool(ids) for ids in delivered] == [False, False, True, True]


def test_a_private_kit_does_not_stand_in_for_the_shared_one(
    layers: dict[str, Path],
) -> None:
    """Ensure the shared-kit services read and write past a private kit."""
    write_kit(layers["base"], "tone", "sing together")
    private = private_root_for("ada")
    write_kit(private, "tone", "sing alone")
    with signed_in("ai-skill-admin", sub="ada"):
        (listed,) = kit_service.list_kits()
        assert "sing together" in str(listed)
        assert kit_access.writable_kit_content("tone") == layers["base"]
        assert kit_access.writable_kit("tone") == layers["overlay"]
