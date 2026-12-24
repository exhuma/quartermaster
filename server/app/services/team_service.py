"""
What the team pages show: the teams of the caller, what agents get from each
of them, which kits of other teams they subscribe to, what they offer, and the
picker for a mandatory kit.

Everything is decided for the caller of the request and goes through
:class:`~app.visibility.VisibleCatalog`. What agents get is read as a member
of *that team only* would (``VisibleCatalog.for_audience_of``), not as the
caller, who may belong to several teams. Changes are in
:mod:`app.services.team_rules_service`.

The company-wide catalog has the same shape as a team (``id`` is ``None``).
With several company-wide layers its mandatory list is the union of their
lists; a change goes to the last layer that is not read-only
(:func:`app.services.kit_access.writable_company_layer`).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

from app import authz
from app import kits as kits_mod
from app.catalog_rules import CATALOG_FILENAME
from app.config import KitLayerConfig
from app.identity import current_roles
from app.mandatory import mandatory_layers, unseen_entries
from app.services import kit_facts as facts
from app.visibility import (
    VisibleCatalog,
    VisibleKit,
    shared_view,
    split_address,
)

#: Title of the company-wide catalog.
COMPANY_TITLE = "Company-wide"


def _catalog() -> VisibleCatalog:
    return kits_mod.visible_catalog(shared_view())


def _git(layers: list[KitLayerConfig]) -> dict[str, Any] | None:
    """Where a catalog that is managed in git comes from, ``None`` for one
    that can be edited here."""
    if not layers or any(not x.rest_readonly for x in layers):
        return None
    return {"source_url": layers[-1].source_url, "rules_file": CATALOG_FILENAME}


def _team_summary(layer: KitLayerConfig) -> dict[str, Any]:
    return {
        "id": layer.name,
        "title": facts.team_title(layer),
        "may_edit": authz.may_edit_layer(current_roles(), layer),
        "editable_here": not layer.rest_readonly,
        "git": _git([layer]),
    }


def list_teams() -> list[dict[str, Any]]:
    """
    List the caller's own teams.

    :returns: ``[{id, title, may_edit, editable_here, git}]`` in config
        order. *may_edit*: the caller holds the editor role (they are a
        member by being listed). *editable_here*: the catalog is not
        read-only over REST. *git*: ``None``, or ``{source_url, rules_file}``
        for a catalog managed in git (*source_url* may be ``None``).
    """
    return [_team_summary(layer) for layer in _catalog().teams]


def get_team(layer: KitLayerConfig) -> dict[str, Any]:
    """
    Return one team's page.

    :param layer: The layer of a team of the caller
        (:func:`app.services.kit_access.visible_team`).
    :returns: The summary of :func:`list_teams` plus *agents_get*,
        *subscriptions*, *offers* and *problems*, see :func:`_agents_get`,
        :func:`_team_subscriptions`, :func:`_team_offers`.
    """
    catalog = _catalog()
    audience = catalog.for_audience_of(layer)
    return {
        **_team_summary(layer),
        "agents_get": _agents_get(
            catalog, audience, lambda made_by: layer.name in made_by, layer
        ),
        "subscriptions": _team_subscriptions(catalog, layer),
        "offers": _team_offers(catalog, layer),
        "problems": catalog.problems_of(layer),
    }


def get_company() -> dict[str, Any]:
    """
    Return the page of the company-wide catalog.

    :returns: The shape of :func:`get_team` with ``id`` ``None``;
        *subscriptions* and *offers* are always empty, and *unseen* is filled
        for an admin only (it names what only they could fix).
    """
    catalog = _catalog()
    company = list(catalog.company)
    admin = authz.is_admin(current_roles())
    by_name = {x.name: x for x in company}

    def removable(made_by: tuple[str, ...]) -> bool:
        return admin and all(not by_name[n].rest_readonly for n in made_by)

    agents = _agents_get(catalog, catalog.for_everybody(), removable)
    agents["unseen"] = (
        [u for layer in company for u in _unseen(catalog, layer)]
        if admin
        else []
    )
    return {
        "id": None,
        "title": COMPANY_TITLE,
        "may_edit": admin,
        "editable_here": any(not x.rest_readonly for x in company),
        "git": _git(company),
        "agents_get": agents,
        "subscriptions": [],
        "offers": [],
        "problems": [p for x in company for p in catalog.problems_of(x)],
    }


def _agents_get(
    catalog: VisibleCatalog,
    audience: VisibleCatalog,
    removable: Callable[[tuple[str, ...]], bool],
    team: KitLayerConfig | None = None,
) -> dict[str, Any]:
    """
    Describe what the audience of a catalog gets.

    :param removable: Whether the caller may remove an entry made by the
        given layers.
    :param team: The team whose list this is, its own entries come first.
    :returns: ``{mandatory, unseen, other_kits}``. *mandatory*: one entry per
        kit: ``{address, description, broken, source, mandatory_by,
        removable}``. *unseen*: entries of the team's list its audience can
        no longer see, ``{address, team, team_title}`` (*team* is the team
        the address names, if any). *other_kits*: how many more kits the
        audience gets when they match the task.
    """
    made = mandatory_layers(audience)
    own = team.name if team is not None else None
    ordered = sorted(made.items(), key=lambda item: own not in item[1])
    return {
        "mandatory": [
            _entry(catalog, audience, a, names, removable(names))
            for a, names in ordered
        ],
        "unseen": [] if team is None else _unseen(catalog, team),
        "other_kits": len(audience.kits) - len(made),
    }


def _entry(
    catalog: VisibleCatalog,
    audience: VisibleCatalog,
    address: str,
    made_by: tuple[str, ...],
    removable: bool,
) -> dict[str, Any]:
    kit = audience.find(address)
    assert kit is not None  # mandatory_layers only names kits it found
    info = kits_mod.kit_info(kit)
    return {
        "address": address,
        "description": info.description,
        "broken": info.broken,
        "source": facts.source_of_kit(kit),
        "mandatory_by": facts.makers_of(catalog, made_by),
        "removable": removable,
    }


def _unseen(
    catalog: VisibleCatalog, layer: KitLayerConfig
) -> list[dict[str, Any]]:
    found = []
    for entry in unseen_entries(catalog, layer):
        parts = split_address(entry)
        team = parts[0] if parts else None
        owner = facts.layer_named(catalog, team)
        found.append(
            {
                "address": entry,
                "team": team,
                "team_title": facts.team_title(owner) if owner else None,
            }
        )
    return found


def _team_subscriptions(
    catalog: VisibleCatalog, layer: KitLayerConfig
) -> list[dict[str, Any]]:
    """
    Describe what a team subscribes to: ``[{address, team, description,
    version, latest_version, available}]`` in file order. *team* is the owner,
    ``{id, title}``; *version* the major followed. *available*: the owner
    offers the kit in that major, so the team's agents get it. Otherwise the
    entry has no effect until it does again. *latest_version* is ``None`` when
    the kit is not offered at all.
    """
    offers = {o.address: o for o in catalog.offers if o.versions}
    found = []
    for address, version in catalog.rules(layer).subscribe.items():
        owner = address.partition("/")[0]
        if owner == layer.name:
            continue  # without effect: one of the problems
        offer = offers.get(address)
        found.append(
            {
                "address": address,
                "team": facts.team_ref(catalog, owner),
                "description": kits_mod.offer_info(offer).description
                if offer
                else "",
                "version": version,
                "latest_version": list(offer.versions)[-1] if offer else None,
                "available": offer is not None and version in offer.versions,
            }
        )
    return found


def _team_offers(
    catalog: VisibleCatalog, layer: KitLayerConfig
) -> list[dict[str, Any]]:
    """
    Describe what a team offers: ``[{kit, description, since, missing,
    subscribers}]`` in file order. *subscribers* names the teams that
    subscribe, ``[{id, title}]``. *missing*: the team has no such kit that
    can be loaded (any more), so nobody gets it.
    """
    return [
        {
            "kit": offer.name,
            "description": kits_mod.offer_info(offer).description
            if offer.versions
            else "",
            "since": offer.since.isoformat(),
            "missing": not offer.versions,
            "subscribers": [
                facts.team_ref(catalog, team)
                for team in catalog.subscribers(offer.address)
            ],
        }
        for offer in catalog.offers
        if offer.layer.name == layer.name
    ]


def _has(text: str, words: list[str]) -> bool:
    lowered = text.lower()
    return all(word in lowered for word in words)


def team_candidates(
    layer: KitLayerConfig, query: str, limit: int
) -> list[dict[str, Any]]:
    """Search the kits a team may still make mandatory, see
    :func:`_candidates`."""
    return _candidates(_catalog().for_audience_of(layer), query, limit)


def company_candidates(query: str, limit: int) -> list[dict[str, Any]]:
    """Search the kits that may still be made mandatory for everybody, see
    :func:`_candidates`."""
    return _candidates(_catalog().for_everybody(), query, limit)


def _candidates(
    audience: VisibleCatalog, query: str, limit: int
) -> list[dict[str, Any]]:
    """
    Search the kits that may be made mandatory for an audience.

    These are the kits the audience sees that are not mandatory for it yet.
    Kits with a broken index are left out. Matches in the address come
    first; descriptions are read only until *limit* kits are found, so it
    stays quick with hundreds of kits.

    :param audience: What the audience sees.
    :param query: Words that all occur in the address or description, any
        case; empty for all.
    :param limit: Most results.
    :returns: ``[{address, description, source}]``, best first.
    """
    made = mandatory_layers(audience)
    words = query.lower().split()
    pool = [k for k in audience.kits if k.address not in made]
    found = []
    for kit, by_address in _ranked(pool, words):
        info = kits_mod.kit_info(kit)
        if info.broken or not (
            by_address or _has(f"{kit.address} {info.description}", words)
        ):
            continue
        found.append(
            {
                "address": kit.address,
                "description": info.description,
                "source": facts.source_of_kit(kit),
            }
        )
        if len(found) == limit:
            break
    return found


def _ranked(
    pool: list[VisibleKit], words: list[str]
) -> Iterator[tuple[VisibleKit, bool]]:
    """Yield the kits whose address has all *words* first, then the rest."""
    named = {k.address for k in pool if _has(k.address, words)}
    yield from ((k, True) for k in pool if k.address in named)
    yield from ((k, False) for k in pool if k.address not in named)
