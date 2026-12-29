"""
Tests for what a space gets from the kits that another one offers.

``test_hidden_kits`` checks that a subscriber sees nothing else of the other
space, on every surface.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
from purveyor.spaces.models import Space
from sqlalchemy import select

from app.kits import KitVersionNotFoundError, read_kit
from app.resolver import resolve_kits
from app.visibility import Through, VisibleCatalog, visible_catalog
from tests.catalogs import (
    READER,
    Spaces,
    signed_in,
    transaction,
    write_kit,
    write_prompt,
)
from tests.space_people import Person

Majors = dict[str, tuple[str, ...]]


def _catalog(user: str = "bob") -> VisibleCatalog:
    with signed_in(user):
        return visible_catalog()


def _majors(user: str = "bob") -> Majors:
    """Return the majors of each kit that *user* gets, by address."""
    return {kit.address: tuple(kit.kit.majors) for kit in _catalog(user).kits}


def _rules(folder: Path, text: str) -> None:
    (folder / "catalog.toml").write_text(text)


def _delete_space(slug: str) -> None:
    with transaction() as session:
        session.delete(
            session.scalars(select(Space).where(Space.slug == slug)).one()
        )


@pytest.fixture()
def shared(spaces: Spaces) -> Spaces:
    """``design`` offers the kits ``tone`` and ``grid`` and keeps ``draft``;
    ``crew``, which bob reads, has nothing but a kit ``own``."""
    folder = spaces.folder("design")
    write_kit(folder, "tone", "tune the orchestra", ("v1", "v2"))
    write_kit(folder, "grid", "align a page")
    write_kit(folder, "draft", "try something")
    write_prompt(folder, "tone")
    _rules(
        folder,
        'mandatory = ["grid", "draft"]\n'
        "[offer]\ntone = 2026-12-01\ngrid = 2026-12-01\n",
    )
    spaces.sync("design")
    write_kit(spaces.folder("crew"), "own")
    spaces.sync("crew")
    spaces.let("bob", "crew", "read")
    return spaces


# ---------------------------------------------------------------------------
# What reaches the readers
# ---------------------------------------------------------------------------


def test_everything_means_what_is_offered_now_and_later(
    shared: Spaces,
) -> None:
    """Ensure a whole subscription follows the offer in both directions,
    brings its mandatory kits, and gives nothing before and after."""
    assert _majors() == {"own": ("v1",)}
    shared.subscribe("crew", "design")
    assert _majors() == {"own": ("v1",), "tone": ("v1", "v2"), "grid": ("v1",)}
    catalog = _catalog()
    assert catalog.prompts == ()
    assert [k.address for k in catalog.kits if k.mandatory] == ["grid"]
    assert catalog.find_kit("design/tone") == catalog.find_kit("tone")
    assert catalog.find_kit("design/draft") is None

    folder = shared.folder("design")
    write_kit(folder, "late", "arrive late")
    _rules(folder, 'offer = "all"')
    shared.sync("design")
    assert set(_majors()) == {"own", "tone", "grid", "draft", "late"}

    _rules(folder, "[offer]\nlate = 2026-12-01\n")
    shared.sync("design")
    assert set(_majors()) == {"own", "late"}
    (folder / "catalog.toml").unlink()
    shared.sync("design")
    assert set(_majors()) == {"own"}


def test_a_single_kit_follows_new_majors_unless_it_is_held(
    shared: Spaces,
) -> None:
    """Ensure nothing but the chosen kit arrives, a held one has no other
    major, and it is gone, not replaced, when that major is."""
    shared.subscribe("crew", "design", {"tone": "v1"})
    assert _majors() == {"own": ("v1",), "tone": ("v1",)}
    shared.subscribe("crew", "design", {"tone": None})
    folder = shared.folder("design")
    write_kit(folder, "tone", "tune the orchestra", ("v3",))
    shared.sync("design")
    assert _majors()["tone"] == ("v1", "v2", "v3")

    shared.subscribe("crew", "design", {"tone": "v2"})
    assert _majors()["tone"] == ("v2",)
    shutil.rmtree(folder / "tone" / "v2")
    shared.sync("design")
    assert _majors() == {"own": ("v1",)}
    write_kit(folder, "tone", "tune the orchestra", ("v2",))
    shared.sync("design")
    assert _majors()["tone"] == ("v2",)


def test_the_held_major_wins_over_every_pin(shared: Spaces) -> None:
    """Ensure neither a pin nor an explicit version gets another major of a
    held kit, and the note says why the pin has no effect."""
    shared.subscribe("crew", "design", {"tone": "v1"})

    def resolved(pins: Mapping[str, str]) -> dict[str, Any]:
        found = resolve_kits(task="tune the orchestra", pins=dict(pins))
        return next(kit for kit in found["kits"] if kit["name"] == "tone")

    with signed_in("bob"):
        for pins in ({}, {"tone": "v1"}):
            kit = resolved(pins)
            assert kit["version"] == "v1"
            assert "version_note" not in kit
        kit = resolved({"design/tone": "v2"})
        assert kit["version"] == "v1"
        assert "pinned v2 is not available" in kit["version_note"]
        tone = visible_catalog().find_kit("tone")
        assert tone is not None
        with pytest.raises(KitVersionNotFoundError):
            read_kit(tone, "v2")


def test_several_ways_to_a_kit_add_up(shared: Spaces) -> None:
    """Ensure somebody in two subscribing spaces has the majors of both, one
    without a hold gives all, and so does the offering space itself."""
    write_kit(shared.folder("events"), "own")
    shared.sync("events")
    shared.let("bob", "events", "read")
    folder = shared.folder("design")
    write_kit(folder, "tone", "tune the orchestra", ("v3",))
    shared.sync("design")

    shared.subscribe("crew", "design", {"tone": "v1"})
    shared.subscribe("events", "design", {"tone": "v2"})
    assert _majors()["tone"] == ("v1", "v2")
    kit = _catalog().find_kit("tone")
    assert kit is not None
    assert kit.through == (Through("crew", "v1"), Through("events", "v2"))
    shutil.move(folder / "tone" / "v2", folder.parent / "v2")
    shared.sync("design")
    kit = _catalog().find_kit("tone")
    assert kit is not None and kit.through == (Through("crew", "v1"),)
    shutil.move(folder.parent / "v2", folder / "tone" / "v2")
    shared.sync("design")
    shared.subscribe("events", "design")
    assert _majors()["tone"] == ("v1", "v2", "v3")

    shared.subscribe("events", "design", {"grid": None})
    shared.let("bob", "design", "read")
    catalog = _catalog()
    tone = catalog.find_kit("tone")
    assert tone is not None
    assert (tuple(tone.kit.majors), tone.through) == (("v1", "v2", "v3"), ())
    assert catalog.find_kit("draft") is not None
    assert [p.name for p in catalog.prompts] == ["tone"]


def test_a_subscription_is_for_readers_and_does_not_chain(
    shared: Spaces,
) -> None:
    """Ensure managing the subscriber gives nothing, a space cannot pass on
    what it got, and its own rules say nothing about it."""
    crew = shared.folder("crew")
    _rules(crew, 'offer = "all"\nmandatory = ["tone"]\n')
    shared.sync("crew")
    shared.subscribe("crew", "design")
    write_kit(shared.folder("events"), "plan")
    shared.sync("events")
    shared.subscribe("events", "crew")
    shared.let("eve", "events", "read")
    shared.let("max", "crew", "manage")

    assert set(_majors("eve")) == {"plan", "own"}
    assert _majors("max") == {}
    tone = _catalog().find_kit("tone")
    assert tone is not None and not tone.mandatory


def test_deleting_a_space_ends_what_it_gave_and_took(shared: Spaces) -> None:
    """Ensure the readers of the subscriber keep their own kits only, and the
    offering space forgets a subscriber that is gone."""
    shared.subscribe("crew", "design")
    shared.let("bob", "design")
    _delete_space("design")
    assert _majors() == {"own": ("v1",)}
    _delete_space("crew")
    assert _majors() == {}


def test_only_a_taken_offer_makes_a_name_ambiguous(shared: Spaces) -> None:
    """Ensure an offer that nobody took changes no address; once taken, both
    kits need their full names."""
    crew = shared.folder("crew")
    write_kit(crew, "tone", "whisper")
    shared.sync("crew")
    shared.subscribe("crew", "design", {"grid": None})
    assert set(_majors()) == {"own", "tone", "grid"}
    assert _catalog().ambiguous(["tone"]) == {}
    shared.subscribe("crew", "design")
    assert set(_majors()) == {"own", "crew/tone", "design/tone", "grid"}
    names = {"tone": ("crew/tone", "design/tone")}
    assert _catalog().ambiguous(["tone"]) == names


# ---------------------------------------------------------------------------
# The REST API
# ---------------------------------------------------------------------------


@pytest.fixture()
def people(shared: Spaces, person: Callable[..., Person]) -> dict[str, Person]:
    """Ada manages and reads both spaces; bob reads ``crew``, max manages it
    only, and eve is in neither."""
    found = {name: person(name) for name in (READER, "bob", "max", "eve")}
    for space in ("crew", "design"):
        shared.let(found[READER].id, space, "read", "manage")
    shared.let(found["bob"].id, "crew", "read")
    shared.let(found["max"].id, "crew", "manage")
    return found


SUBSCRIPTION = "/spaces/crew/subscriptions/design"


def _taking(kits: dict[str, str | None], everything: bool = False) -> Any:
    return {"everything": everything, "kits": kits}


def test_managers_subscribe_and_readers_look(
    people: dict[str, Person],
) -> None:
    """Ensure who may change, see and find what; nobody but the managers of
    the offering space learns who subscribes, and they the name only."""
    body = _taking({"tone": "v1"})
    assert people["bob"].put(SUBSCRIPTION, body).status_code == 403
    assert people["eve"].put(SUBSCRIPTION, body).status_code == 404
    assert people["max"].agent().put(SUBSCRIPTION, body).status_code == 403
    assert people["max"].put(SUBSCRIPTION, body).status_code == 201
    assert people["max"].put(SUBSCRIPTION, body).status_code == 200

    path = "/spaces/crew/subscriptions"
    (taken,) = people["bob"].get(path).json()
    assert taken["provider_name"] == "design"
    assert not taken["everything"]
    (kit,) = taken["kits"]
    assert kit["name"] == "tone" and kit["held"] == "v1"
    assert kit["versions"] == ["v1", "v2"] and kit["state"] == "available"
    assert people["max"].get(path).json() == [taken]
    assert people["eve"].get(path).status_code == 404
    assert people["bob"].agent().get(path).status_code == 403

    path = "/spaces/design/subscribers"
    assert people[READER].get(path).json() == [{"name": "crew"}]
    assert people["bob"].get(path).status_code == 404
    path = "/spaces/crew/subscribers"
    assert people["bob"].get(path).status_code == 403

    assert people["bob"].delete(SUBSCRIPTION).status_code == 403
    assert people["max"].delete(SUBSCRIPTION).status_code == 204
    assert people["max"].delete(SUBSCRIPTION).status_code == 204
    assert people["bob"].get("/spaces/crew/subscriptions").json() == []


def test_people_read_an_offer_before_they_take_it(
    people: dict[str, Person],
) -> None:
    """Ensure every person finds the offers and reads these kits and no
    others, and an agent of the same person does neither."""
    eve = people["eve"]
    (offer,) = eve.get("/offers").json()
    assert (offer["space"], offer["space_name"]) == ("design", "design")
    kits = {kit["name"]: kit["mandatory"] for kit in offer["kits"]}
    assert kits == {"grid": True, "tone": False}

    read = "space=design&offered=true"
    assert eve.get(f"/kits/tone?{read}").json()["versions"] == ["v1", "v2"]
    text = eve.get(f"/kits/tone/versions/v1/sections/rules?{read}").json()
    assert "tune the orchestra" in str(text)
    assert eve.get(f"/kits/draft?{read}").status_code == 404
    assert eve.get("/kits/tone?space=design").status_code == 404
    agent = eve.agent()
    for path in ("/offers", f"/kits/tone?{read}"):
        assert agent.get(path).status_code == 403


@pytest.mark.parametrize(
    ("space", "body", "status", "says"),
    [
        ("design", _taking({"draft": None}), 422, "does not offer"),
        ("design", _taking({"tone": "v9"}), 422, "v9"),
        ("design", _taking({"design/tone": None}), 422, "does not offer"),
        ("design", _taking({}), 422, "at least one"),
        ("crew", _taking({}, everything=True), 422, "its own kits"),
        ("nowhere", _taking({}, everything=True), 404, "nowhere"),
    ],
)
def test_only_an_offer_can_be_taken(
    people: dict[str, Person], space: str, body: Any, status: int, says: str
) -> None:
    """Ensure a kit that is not offered answers like none at all."""
    path = f"/spaces/crew/subscriptions/{space}"
    refused = people["max"].put(path, body)
    assert refused.status_code == status
    assert says in refused.json()["detail"]
    assert people["max"].get("/spaces/crew/subscriptions").json() == []


def test_managers_see_what_stopped_arriving(
    shared: Spaces, people: dict[str, Person]
) -> None:
    """Ensure a subscription stays when its kits go away, says why, and can
    be changed without giving up the rest of it."""
    chosen: dict[str, str | None] = {"tone": "v2", "grid": None}
    people["max"].put(SUBSCRIPTION, _taking(chosen))

    def states() -> tuple[str | None, dict[str, str]]:
        (taken,) = people["max"].get("/spaces/crew/subscriptions").json()
        kits = {kit["name"]: kit["state"] for kit in taken["kits"]}
        return taken["provider_name"], kits

    folder = shared.folder("design")
    shutil.rmtree(folder / "tone" / "v2")
    _rules(folder, "[offer]\ntone = 2026-12-01\n")
    shared.sync("design")
    gone = {"tone": "version_missing", "grid": "not_offered"}
    assert states() == ("design", gone)
    changed = people["max"].put(
        SUBSCRIPTION, _taking({"tone": "v1", "grid": None})
    )
    assert changed.status_code == 200
    assert states()[1] == {"tone": "available", "grid": "not_offered"}

    _delete_space("design")
    nothing = {"tone": "not_offered", "grid": "not_offered"}
    assert states() == (None, nothing)
    assert people["max"].delete(SUBSCRIPTION).status_code == 204


def test_the_kit_says_where_it_comes_from(
    shared: Spaces, people: dict[str, Person]
) -> None:
    """Ensure the kit pages can name the subscribing space and the hold."""
    shared.subscribe("crew", "design", {"tone": "v1"})
    kit = people["bob"].get("/kits/tone?space=design").json()
    assert kit["subscriptions"] == [{"space": "crew", "held": "v1"}]
    assert people["bob"].get("/kits/own").json()["subscriptions"] == []
