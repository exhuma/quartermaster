"""
What a kit entry tells one caller besides its name: where it comes from,
whether it is mandatory for them and whether they may change it.

The kit list, the kit detail and the private-kit list carry these facts, so
the web UI can show provenance and offer only what the caller may do. All
of it is decided for the caller of the request, from their
:class:`~app.visibility.VisibleCatalog`.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from app import authz
from app.catalog.layering import PRIVATE_LAYER_NAME
from app.config import KitLayerConfig
from app.identity import current_roles
from app.mandatory import mandatory_layers
from app.visibility import Relation, VisibleCatalog, VisibleKit

#: ``source.kind`` of a kit of a company-wide layer.
COMPANY_WIDE = "company-wide"


def layer_named(
    catalog: VisibleCatalog, name: str | None
) -> KitLayerConfig | None:
    """Return the configured layer *name*, whoever may see it; use it for
    names and titles only."""
    return next((x for x in catalog.configured if x.name == name), None)


def team_ref(catalog: VisibleCatalog, team_id: str) -> dict[str, Any]:
    """
    Return ``{id, title}`` of a team.

    :param catalog: Any catalog; it knows the configured layers.
    :param team_id: A layer name. A name that is no team keeps the id as
        its title.
    """
    layer = layer_named(catalog, team_id)
    title = team_title(layer) if layer is not None else team_id
    return {"id": team_id, "title": title}


def team_title(layer: KitLayerConfig) -> str:
    """Return the display name of a team's layer."""
    return layer.title or layer.name


def source_of(
    layer: KitLayerConfig, relation: Relation = "own"
) -> dict[str, Any]:
    """
    Return where a kit of *layer* comes from.

    :returns: ``{kind, team, title}``: *kind* is ``company-wide``, ``team``
        (a team of the caller), ``subscribed`` (another team's kit that a
        team of the caller subscribes to), ``offered`` (another team's that
        none does) or ``private``; *team* and *title* name the owning team,
        and are ``None`` otherwise.
    """
    if layer.name == PRIVATE_LAYER_NAME:
        return {"kind": "private", "team": None, "title": None}
    if layer.company_wide:
        return {"kind": COMPANY_WIDE, "team": None, "title": None}
    kind = "team" if relation == "own" else relation
    return {"kind": kind, "team": layer.name, "title": team_title(layer)}


def source_of_kit(kit: VisibleKit) -> dict[str, Any]:
    """Return where *kit* comes from, see :func:`source_of`."""
    return source_of(kit.layer, kit.relation)


def maker_of(layer: KitLayerConfig) -> dict[str, Any]:
    """Return who a layer's mandatory list speaks for: ``{scope, team,
    title}``, *scope* being ``company-wide`` or ``team``."""
    if layer.company_wide:
        return {"scope": COMPANY_WIDE, "team": None, "title": None}
    return {"scope": "team", "team": layer.name, "title": team_title(layer)}


def makers_of(
    catalog: VisibleCatalog, layers: Collection[str]
) -> list[dict[str, Any]]:
    """
    Return who makes a kit mandatory, each once.

    :param catalog: Any catalog; it knows the configured layers.
    :param layers: Names of the layers that do
        (:func:`app.mandatory.mandatory_layers`).
    :returns: One :func:`maker_of` per team, and one for all company-wide
        layers, in config order.
    """
    makers = [maker_of(x) for x in catalog.configured if x.name in layers]
    return [m for i, m in enumerate(makers) if m not in makers[:i]]


def kit_facts(
    catalog: VisibleCatalog,
    layer: KitLayerConfig,
    *,
    address: str | None,
    relation: Relation = "own",
    mandatory: Mapping[str, tuple[str, ...]] | None = None,
) -> dict[str, Any]:
    """
    Return the facts of one kit for the caller of *catalog*.

    :param catalog: The caller's catalog.
    :param layer: The layer holding the kit.
    :param address: How the caller addresses the kit, ``None`` when the
        caller is not served this one (a kit of a lower layer that another
        shadows), so that it is not mandatory.
    :param relation: How the caller comes to see it.
    :param mandatory: :func:`app.mandatory.mandatory_layers` of *catalog*;
        read from it when omitted.
    :returns: ``{source, mandatory, mandatory_by, editable, editable_here}``.
        *mandatory_by* lists the layers that make the kit mandatory for the
        caller (:func:`maker_of`). *editable* is whether this caller may
        change the kit now; *editable_here* whether it can be changed over
        REST at all (its layer is not read-only and no other team owns it),
        whoever asks.
    """
    if mandatory is None:
        mandatory = mandatory_layers(catalog)
    makers = makers_of(
        catalog, mandatory.get(address, ()) if address is not None else ()
    )
    private = layer.name == PRIVATE_LAYER_NAME
    here = private or not (relation != "own" or layer.rest_readonly)
    return {
        "source": source_of(layer, relation),
        "mandatory": bool(makers),
        "mandatory_by": makers,
        "editable_here": here,
        "editable": here
        and (private or authz.may_edit_layer(current_roles(), layer)),
    }
