"""
Which of a caller's kits are mandatory, and who made them so.

The ``mandatory`` list in a layer's ``catalog.toml``
(:mod:`app.catalog_rules`) names kits the layer's audience must always be
pointed at: everybody for a company-wide layer, the members for a team's.
A caller therefore gets the entries of the company-wide layers and of their
own teams, and never learns what another team made mandatory.

An entry is a kit address *as the layer's audience sees it*: a bare name in
a team's file is the kit that name means to somebody who is in that team
only, also for a caller whose other teams give the name another meaning. An
entry that audience can no longer see (deleted, no longer offered by its team,
or not subscribed to any more) has no effect; :func:`unseen_entries` reports
it.
"""

from collections.abc import Mapping

from app.config import KitLayerConfig
from app.visibility import VisibleCatalog


def mandatory_layers(catalog: VisibleCatalog) -> Mapping[str, tuple[str, ...]]:
    """
    Return the caller's mandatory kits and the layers that make them so.

    A caller's private kit that hides a mandatory company-wide one is
    mandatory in its place.

    :param catalog: The caller's catalog.
    :returns: Names of company-wide layers and of the caller's teams, in
        config order, by the kit's address for the caller. Only mandatory
        kits are in it.
    """
    made_by: dict[str, list[str]] = {}
    for layer in catalog.layers:
        audience = catalog.for_audience_of(layer)
        for entry in catalog.rules(layer).mandatory:
            meant = audience.find(entry)
            kit = None if meant is None else catalog.find(meant.key)
            if kit is None:
                continue
            names = made_by.setdefault(kit.address, [])
            if layer.name not in names:
                names.append(layer.name)
    return {address: tuple(names) for address, names in made_by.items()}


def unseen_entries(
    catalog: VisibleCatalog, layer: KitLayerConfig
) -> tuple[str, ...]:
    """
    Return the ``mandatory`` entries of *layer* its audience cannot see.

    An entry may name a kit that is hidden from the audience, so show them
    to those who may read the layer's file only: the members of a team, and
    for a company-wide layer those who may edit it.

    :param catalog: The catalog of a caller who sees *layer*.
    :param layer: A company-wide layer or one of the caller's teams.
    :returns: The entries without effect, in file order.
    """
    audience = catalog.for_audience_of(layer)
    return tuple(
        entry
        for entry in catalog.rules(layer).mandatory
        if audience.find(entry) is None
    )


__all__ = ["mandatory_layers", "unseen_entries"]
