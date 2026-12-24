"""What the kit list and the kit page tell each caller about a kit."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.config import get_settings
from app.services import kit_service as svc
from tests.team_catalogs import (
    ADMIN,
    EDITOR,
    configure_layers,
    signed_in,
    write_kit,
    write_rules,
)


@pytest.fixture()
def layers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[dict[str, Path]]:
    """A company-wide layer, a design team that offers one kit, which
    the programming team subscribes to, and an events team whose catalog is
    kept in git."""
    found = configure_layers(
        monkeypatch,
        tmp_path,
        {
            "company": None,
            "design": "r-design",
            "programming": "r-programming",
            "events": "r-events",
        },
        extras={
            "design": 'title = "Design studio"\n',
            "programming": 'title = "Programming"\n',
            "events": "readonly = true\n",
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
    write_kit(found["events"], "plan", "plan parties")
    yield found
    get_settings.cache_clear()


def facts(*roles: str) -> dict[str, dict[str, Any]]:
    """Return the kit list of a caller holding *roles*, by kit address."""
    with signed_in(*roles):
        return {kit["name"]: kit for kit in svc.list_kits()}


def test_an_editor_of_the_owning_team_may_edit(
    layers: dict[str, Path],
) -> None:
    """
    Ensure a team editor may edit their team's kits, also one it offers,
    while company-wide kits stay closed to them.
    """
    kits = facts("r-design", EDITOR)

    ux = kits["ux"]
    assert ux["source"] == {
        "kind": "team",
        "team": "design",
        "title": "Design studio",
    }
    assert ux["editable"] is True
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
    assert (tone["editable"], tone["editable_here"]) == (False, True)


def test_a_member_without_the_editor_role_may_not_edit(
    layers: dict[str, Path],
) -> None:
    """Ensure holding a team's role alone does not make a kit editable."""
    kits = facts("r-design")

    assert kits["brand"]["editable"] is False
    assert kits["brand"]["editable_here"] is True


def test_a_kit_of_another_team_is_not_editable(
    layers: dict[str, Path],
) -> None:
    """Ensure the subscribing team sees whose kit it is and may not edit it,
    even as an editor."""
    kits = facts("r-programming", EDITOR)

    assert set(kits) == {"tone", "checks", "ux"}
    ux = kits["ux"]
    assert ux["source"]["kind"] == "subscribed"
    assert ux["source"]["team"] == "design"
    assert (ux["editable"], ux["editable_here"]) == (False, False)
    assert kits["checks"]["editable"] is True


def test_an_admin_who_is_no_member_edits_company_wide_kits_only(
    layers: dict[str, Path],
) -> None:
    """Ensure an admin may edit company-wide kits and sees no team's."""
    kits = facts(ADMIN)

    assert set(kits) == {"tone"}
    assert kits["tone"]["editable"] is True


def test_a_kit_in_a_git_managed_team_is_not_editable_here(
    layers: dict[str, Path],
) -> None:
    """Ensure an editor of a read-only team layer may not edit its kits."""
    plan = facts("r-events", EDITOR)["plan"]

    assert (plan["editable"], plan["editable_here"]) == (False, False)


def test_the_kit_page_carries_the_same_facts_as_the_list(
    layers: dict[str, Path],
) -> None:
    """Ensure the kit detail of a served kit and of a layer kit say the same
    as the list."""
    with signed_in("r-design", EDITOR):
        merged = svc.get_kit_detail("brand")
        in_layer = svc.get_kit_detail("brand", root=layers["design"])
        listed = {k["name"]: k for k in svc.list_kits()}["brand"]

    for key in ("source", "mandatory", "mandatory_by", "editable"):
        assert merged[key] == listed[key] == in_layer[key]
