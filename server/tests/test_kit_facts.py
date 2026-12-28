"""What the kit list and the kit page tell each caller about a kit."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.config import get_settings
from app.services import kit_service as svc
from tests.callers import ADMIN
from tests.team_catalogs import (
    configure_layers,
    signed_in,
    write_kit,
    write_rules,
)


@pytest.fixture()
def layers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[dict[str, Path]]:
    """A company-wide layer, and a design team that offers one kit, which
    the programming team subscribes to."""
    found = configure_layers(
        monkeypatch,
        tmp_path,
        {
            "company": None,
            "design": "r-design",
            "programming": "r-programming",
        },
        extras={
            "design": 'title = "Design studio"\n',
            "programming": 'title = "Programming"\n',
        },
    )
    (found["company"] / "catalog.toml").write_text('mandatory = ["tone"]\n')
    (found["design"] / "catalog.toml").write_text(
        'mandatory = ["brand"]\n[offer]\nux = 2026-12-01\n'
    )
    write_rules(found["programming"], subscribe={"design/ux": "v1"})
    write_kit(found["company"], "tone", "answer letters")
    write_kit(found["design"], "brand", "paint walls")
    write_kit(found["design"], "ux", "lay out screens")
    write_kit(found["programming"], "checks", "check programs")
    yield found
    get_settings.cache_clear()


def facts(*roles: str) -> dict[str, dict[str, Any]]:
    """Return the kit list of a caller holding *roles*, by kit address."""
    with signed_in(*roles):
        return {kit["name"]: kit for kit in svc.list_kits()}


def test_a_member_sees_the_source_of_a_kit_and_who_makes_it_mandatory(
    layers: dict[str, Path],
) -> None:
    """Ensure a kit names the team it comes from, also one it offers, and
    the team or company that makes it mandatory."""
    kits = facts("r-design")

    ux = kits["ux"]
    assert ux["source"] == {
        "kind": "team",
        "team": "design",
        "title": "Design studio",
    }
    brand = kits["brand"]
    assert brand["mandatory"] is True
    assert brand["mandatory_by"] == [
        {"scope": "team", "team": "design", "title": "Design studio"}
    ]
    tone = kits["tone"]
    assert tone["source"]["kind"] == "company-wide"
    assert tone["mandatory_by"] == [
        {"scope": "company-wide", "team": None, "title": None}
    ]


def test_a_subscribed_kit_names_its_team(layers: dict[str, Path]) -> None:
    """Ensure the subscribing team sees whose kit it is."""
    kits = facts("r-programming")

    assert set(kits) == {"tone", "checks", "ux"}
    ux = kits["ux"]
    assert ux["source"]["kind"] == "subscribed"
    assert ux["source"]["team"] == "design"


def test_an_admin_who_is_no_member_sees_company_wide_kits_only(
    layers: dict[str, Path],
) -> None:
    """Ensure the admin role alone shows no team's kits."""
    assert set(facts(ADMIN)) == {"tone"}


def test_the_kit_page_carries_the_same_facts_as_the_list(
    layers: dict[str, Path],
) -> None:
    """Ensure the kit detail of a served kit and of a layer kit say the same
    as the list."""
    with signed_in("r-design"):
        merged = svc.get_kit_detail("brand")
        in_layer = svc.get_kit_detail("brand", root=layers["design"])
        listed = {k["name"]: k for k in svc.list_kits()}["brand"]

    for key in ("source", "mandatory", "mandatory_by"):
        assert merged[key] == listed[key] == in_layer[key]
