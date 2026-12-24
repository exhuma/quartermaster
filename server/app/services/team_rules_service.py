"""
Changes to the rules of a catalog: which kits are mandatory, which of its kits
a team offers to others, and which of theirs it subscribes to.

The caller's right to change the catalog is settled before these run
(:mod:`app.services.kit_access`). Writes go through
:func:`app.catalog_rules.update_rules`; a file it refuses becomes a clear
conflict, a failure of its own check a fixed message with the cause in the log.
Every change is idempotent and answers with the refreshed page
(:mod:`app.services.team_service`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from typing import Any

from app import catalog_rules as rules_mod
from app import kits as kits_mod
from app.catalog_rules import CatalogRules
from app.config import KitLayerConfig
from app.services import team_service
from app.visibility import VisibleCatalog, shared_view

logger = logging.getLogger(__name__)


def _catalog() -> VisibleCatalog:
    return kits_mod.visible_catalog(shared_view())


def _update(
    layer: KitLayerConfig, change: Callable[[CatalogRules], CatalogRules]
) -> CatalogRules:
    try:
        return rules_mod.update_rules(layer.path, change)
    except ValueError as exc:
        raise kits_mod.KitConflictError(str(exc)) from exc
    except RuntimeError as exc:
        logger.error("catalog.toml of %r not changed: %s", layer.name, exc)
        raise kits_mod.CatalogRulesWriteError from exc


def _page(layer: KitLayerConfig) -> dict[str, Any]:
    if layer.company_wide:
        return team_service.get_company()
    return team_service.get_team(layer)


def add_mandatory(
    layer: KitLayerConfig, address: str
) -> tuple[dict[str, Any], bool]:
    """
    Make a kit mandatory for the audience of a catalog.

    Nothing changes when the kit already is on the list, however it is
    spelled there.

    :param layer: The team's layer, or the company-wide layer to write.
    :param address: A kit as the audience sees it (``name`` or
        ``team/name``).
    :returns: ``(page, created)``: the refreshed page, and whether the list
        changed.
    :raises KitNotFoundError: If the audience sees no such kit. The error is
        the same for a kit that does not exist.
    :raises KitConflictError: If ``catalog.toml`` is malformed.
    """
    audience = _catalog().for_audience_of(layer)
    kit = audience.find(address)
    if kit is None:
        raise kits_mod.KitNotFoundError(address)
    # With its team's name the entry still says whose kit it was once the
    # subscription ends, and never comes to mean another kit of the same name.
    entry = kit.key if kit.foreign else kit.address
    created = False

    def change(rules: CatalogRules) -> CatalogRules:
        nonlocal created
        if any(_means(audience, e, kit.key) for e in rules.mandatory):
            return rules
        created = True
        return rules_mod.add_mandatory(rules, entry)

    _update(layer, change)
    return _page(layer), created


def _means(audience: VisibleCatalog, entry: str, key: str) -> bool:
    found = audience.find(entry)
    return found is not None and found.key == key


def remove_mandatory(layer: KitLayerConfig, address: str) -> dict[str, Any]:
    """
    Stop a kit from being mandatory.

    Every entry that names the kit goes, however it is spelled. An entry the
    audience can no longer see goes by its exact text.

    :param layer: The team's layer, or any company-wide layer: the entry goes
        from all of those.
    :param address: The kit, as the audience sees it, or the text of an entry.
    :returns: The refreshed page.
    :raises KitLayerReadonlyError: If a read-only company-wide layer holds
        the entry; nothing is changed then.
    :raises KitConflictError: If ``catalog.toml`` is malformed.
    """
    catalog = _catalog()
    audience = catalog.for_audience_of(layer)
    target = audience.find(address)
    key = target.key if target is not None else None

    def goes(entry: str) -> bool:
        return entry == address or (
            key is not None and _means(audience, entry, key)
        )

    holders = [
        x
        for x in (catalog.company if layer.company_wide else (layer,))
        if any(goes(e) for e in catalog.rules(x).mandatory)
    ]
    for holder in holders:
        if holder.rest_readonly:
            raise kits_mod.KitLayerReadonlyError(holder.name)

    def change(rules: CatalogRules) -> CatalogRules:
        for entry in [e for e in rules.mandatory if goes(e)]:
            rules = rules_mod.remove_mandatory(rules, entry)
        return rules

    for holder in holders:
        _update(holder, change)
    return _page(layer)


def offer(layer: KitLayerConfig, kit: str) -> tuple[dict[str, Any], bool]:
    """
    Offer one of a team's kits to the other teams.

    Nobody gets the kit by this: other teams see the offer and subscribe.

    :param layer: The team's layer.
    :param kit: The name of one of its own kits.
    :returns: ``(page, created)``: the refreshed page, and whether the kit
        was not offered before. An offer keeps the day it was made.
    :raises KitNotFoundError: If the team has no such kit.
    :raises KitConflictError: If ``catalog.toml`` is malformed.
    """
    if kit not in kits_mod._kit_version_paths(layer.path):
        raise kits_mod.KitNotFoundError(kit)
    created = False

    def change(rules: CatalogRules) -> CatalogRules:
        nonlocal created
        created = kit not in rules.offer
        return (
            rules_mod.set_offer(rules, kit, date.today()) if created else rules
        )

    _update(layer, change)
    return _page(layer), created


def withdraw_offer(layer: KitLayerConfig, kit: str) -> dict[str, Any]:
    """
    Stop offering a kit: the teams that subscribe to it lose it.

    Their subscriptions stay, without effect, and count again if the kit is
    offered again.

    :param layer: The team's layer.
    :param kit: The kit's name; it need not exist any more.
    :returns: The refreshed page.
    :raises KitConflictError: If ``catalog.toml`` is malformed.
    """
    if kit in _catalog().rules(layer).offer:
        _update(layer, lambda rules: rules_mod.set_offer(rules, kit, None))
    return _page(layer)


def subscribe(
    layer: KitLayerConfig, address: str, version: str
) -> tuple[dict[str, Any], bool]:
    """
    Subscribe a team to a kit another team offers, or follow another major.

    :param layer: The subscribing team's layer.
    :param address: The kit, ``team/name``.
    :param version: The major to follow. The owner's changes within it arrive
        by themselves, a new major does not.
    :returns: ``(page, created)``: the refreshed page, and whether the team
        did not subscribe before.
    :raises KitNotFoundError: If no other team offers such a kit. The error
        is the same for a kit that exists but is not offered.
    :raises KitVersionNotFoundError: If the offered kit has no such major.
    :raises KitConflictError: If ``catalog.toml`` is malformed.
    """
    offered = next((o for o in _catalog().offers if o.address == address), None)
    if offered is None or offered.layer.name == layer.name:
        raise kits_mod.KitNotFoundError(address)
    if version not in offered.versions:
        raise kits_mod.KitVersionNotFoundError(address, version)
    created = False

    def change(rules: CatalogRules) -> CatalogRules:
        nonlocal created
        created = address not in rules.subscribe
        return rules_mod.set_subscription(rules, address, version)

    _update(layer, change)
    return _page(layer), created


def unsubscribe(layer: KitLayerConfig, address: str) -> dict[str, Any]:
    """
    End a subscription. The kit is no longer mandatory for the team either.

    :param layer: The subscribing team's layer.
    :param address: The kit, ``team/name``; it need not be offered any more.
    :returns: The refreshed page.
    :raises KitConflictError: If ``catalog.toml`` is malformed.
    """
    catalog = _catalog()
    audience = catalog.for_audience_of(layer)

    def change(rules: CatalogRules) -> CatalogRules:
        for entry in rules.mandatory:
            if entry == address or _means(audience, entry, address):
                rules = rules_mod.remove_mandatory(rules, entry)
        return rules_mod.set_subscription(rules, address, None)

    if address in catalog.rules(layer).subscribe:
        _update(layer, change)
    return _page(layer)
