"""Tests for which kits are mandatory for whom."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from app import retrieval_index
from app.config import get_settings
from app.kits import visible_catalog
from app.mandatory import mandatory_layers, unseen_entries
from app.private_kits import private_root_for
from app.resolver import resolve_kits
from tests.team_catalogs import configure_layers, signed_in, write_kit

#: ``catalog.toml`` of each layer. "checks" is a kit of both teams, "brand"
#: one of the design team only, "plan" one the events team keeps to itself.
RULES = {
    "company": 'mandatory = ["tone", "events/plan"]\n',
    "design": 'mandatory = ["brand"]\n',
    "events": 'mandatory = ["checks", "plan"]\n',
    "programming": (
        'mandatory = ["tone", "checks", "brand", "events/plan", "gone"]\n'
    ),
}


@pytest.fixture()
def layers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[dict[str, Path]]:
    """A company-wide layer and three teams that make kits mandatory."""
    found = configure_layers(
        monkeypatch,
        tmp_path,
        {
            "company": None,
            "design": "r-design",
            "events": "r-events",
            "programming": "r-programming",
        },
    )
    for layer, text in RULES.items():
        (found[layer] / "catalog.toml").write_text(text)
    write_kit(found["company"], "tone", "answer letters")
    write_kit(found["design"], "brand", "paint walls")
    write_kit(found["design"], "checks", "check colours")
    write_kit(found["events"], "plan", "plan parties")
    write_kit(found["programming"], "checks", "check programs")
    yield found
    retrieval_index.clear_caches()
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("roles", "expected"),
    [
        ((), {"tone": ("company",)}),
        (
            ("r-programming",),
            {"tone": ("company", "programming"), "checks": ("programming",)},
        ),
        (
            ("r-design", "r-programming"),
            {
                "tone": ("company", "programming"),
                "brand": ("design",),
                "programming/checks": ("programming",),
            },
        ),
    ],
    ids=["in-no-team", "in-one-team", "in-two-teams"],
)
def test_each_team_makes_the_kits_it_sees_mandatory_for_its_members(
    layers: dict[str, Path],
    roles: tuple[str, ...],
    expected: dict[str, tuple[str, ...]],
) -> None:
    """
    Ensure a caller must read what the company and their own teams say, each
    entry being the kit it names for a member of that team alone, and that
    each such kit is listed once, as a pointer, past the limit.
    """
    with signed_in(*roles):
        assert mandatory_layers(visible_catalog()) == expected
        kits = resolve_kits(task="bake bread and plan parties", limit=1)["kits"]
    listed = [kit["name"] for kit in kits if kit.get("mandatory")]
    assert sorted(listed) == sorted(expected)
    assert not any("always_load_markdown" in kit for kit in kits)


def test_a_private_kit_is_mandatory_in_place_of_the_one_it_hides(
    layers: dict[str, Path],
) -> None:
    """Ensure hiding a mandatory company-wide kit does not end the duty."""
    write_kit(private_root_for("ada"), "tone", "answer in rhyme")
    with signed_in(sub="ada"):
        (kit,) = resolve_kits(task="bake bread")["kits"]
    assert (kit["name"], kit["mandatory"]) == ("tone", True)
    assert "answer in rhyme" in kit["description"]


def test_a_layer_learns_which_entries_its_audience_cannot_see(
    layers: dict[str, Path],
) -> None:
    """
    Ensure an entry is reported when the team alone cannot see the kit, also
    to a member whose other teams show it to them, and only until the team
    subscribes to it.
    """
    with signed_in("r-design", "r-events", "r-programming"):
        catalog = visible_catalog()
        assert {x.name: unseen_entries(catalog, x) for x in catalog.layers} == {
            "company": ("events/plan",),
            "design": (),
            "events": ("checks",),
            "programming": ("brand", "events/plan", "gone"),
        }
        with (layers["events"] / "catalog.toml").open("a") as rules:
            rules.write("[offer]\nplan = 2026-12-01\n")
        with (layers["programming"] / "catalog.toml").open("a") as rules:
            rules.write('[subscribe]\n"events/plan" = "v1"\n')
        catalog = visible_catalog()
        assert unseen_entries(catalog, catalog.layer("programming")) == (
            "brand",
            "gone",
        )
        assert mandatory_layers(catalog)["plan"] == ("events", "programming")
