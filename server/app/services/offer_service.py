"""
The kits teams offer to each other, as people see them in the web UI.

An offer gives no agent anything: a team gets the kit when one of its editors
subscribes to it (:mod:`app.services.team_rules_service`). Until then only
people hear of it, here: everybody signed in sees every offer, reads the kit
(:func:`app.visibility.browsing_view`) and finds the offers that fit a task.
"""

from __future__ import annotations

from typing import Any

from app import kits as kits_mod
from app.resolver import _settings_or_none
from app.retrieval import retrieve_fitting
from app.services import kit_facts as facts
from app.visibility import Offer, VisibleCatalog, browsing_view

#: Most offers :func:`offers_for_task` returns.
FITTING_LIMIT = 5


def list_offers() -> list[dict[str, Any]]:
    """
    Return every kit a team offers, the latest offers first.

    :returns: See :func:`offer_entry`. An offer whose kit is gone or cannot
        be loaded is left out: it is the owning team's to fix.
    """
    catalog = kits_mod.visible_catalog(browsing_view())
    entries = [offer_entry(catalog, o) for o in catalog.offers if o.versions]
    entries.sort(key=lambda entry: entry["address"])
    entries.sort(key=lambda entry: entry["since"], reverse=True)
    return entries


def offer_entry(catalog: VisibleCatalog, offer: Offer) -> dict[str, Any]:
    """
    Describe one offer to the caller of *catalog*.

    :param offer: An offer with at least one major.
    :returns: ``{address, team, description, since, latest_version,
        subscribers, subscribed_by}``. *team* is the owner, ``{id, title}``.
        *subscribers* counts the teams that subscribe; *subscribed_by* names
        those of them the caller is in, with the major each follows:
        ``[{id, title, version}]``.
    """
    subscribers = catalog.subscribers(offer.address)
    own = {team.name for team in catalog.teams}
    return {
        "address": offer.address,
        "team": facts.team_ref(catalog, offer.layer.name),
        "description": kits_mod.offer_info(offer).description,
        "since": offer.since.isoformat(),
        "latest_version": list(offer.versions)[-1],
        "subscribers": len(subscribers),
        "subscribed_by": [
            {**facts.team_ref(catalog, team), "version": major}
            for team, major in subscribers.items()
            if team in own
        ],
    }


def offer_of(catalog: VisibleCatalog, address: str) -> dict[str, Any] | None:
    """
    Return the offer of one kit, see :func:`offer_entry`.

    :param address: The kit, ``team/name``.
    :returns: ``None`` when the kit is not offered.
    """
    return next(
        (
            offer_entry(catalog, offer)
            for offer in catalog.offers
            if offer.address == address and offer.versions
        ),
        None,
    )


def offers_for_task(task: str, context: str | None) -> list[dict[str, Any]]:
    """
    Return the offers that fit a task and that the caller's agents miss.

    :param task: The work to be done.
    :param context: What the work is about; ``None`` for none.
    :returns: At most :data:`FITTING_LIMIT`, best first, see
        :func:`offer_entry`. The kits of the caller's own teams and those they
        subscribe to are not among them: their agents have those already.
    """
    catalog = kits_mod.visible_catalog(browsing_view())
    missed = {k.key for k in catalog.kits if k.relation == "offered"}
    if not missed:
        return []
    names = retrieve_fitting(
        task, catalog, missed, context=context, settings=_settings_or_none()
    )
    by_address = {offer.address: offer for offer in catalog.offers}
    return [
        offer_entry(catalog, by_address[name]) for name in names[:FITTING_LIMIT]
    ]


__all__ = ["list_offers", "offer_entry", "offer_of", "offers_for_task"]
