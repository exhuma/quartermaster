"""
What a REST caller may read in the kit layers, and whose rules they may
change.

The routers ask here for the place a request works on, before any service
function runs. Everything goes by what a person may see of the shared kits
(:func:`app.visibility.browsing_view`): a private kit never stands in for the
shared one, and what other teams offer can be read.

The order of the answers matters. What the caller may not see is not found
(404), with the same message as for a made-up name; only then does a missing
right (403) or a read-only layer (403) show.

The functions take path parameters by their route names, so a router can use
them as dependencies.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from app import authz
from app import kits as kits_mod
from app.config import KitLayerConfig
from app.identity import current_roles
from app.services.catalog_service import last_writable
from app.visibility import VisibleCatalog, browsing_view


class KitPlace(NamedTuple):
    """
    Where a kit is read from, as arguments for the service functions.

    :param name: The kit's name, or its address when *root* is ``None``.
    :param root: The layer root to read exactly, or ``None`` for the kit as
        it is served to the caller.
    """

    name: str
    root: Path | None


def _catalog() -> VisibleCatalog:
    return kits_mod.visible_catalog(browsing_view())


def _layer_not_found(layer_id: str) -> kits_mod.KitLayerNotFoundError:
    return kits_mod.KitLayerNotFoundError(layer_id)


def readable_layer(layer_id: str) -> Path:
    """
    Return the root of a layer the caller may see as a whole.

    :param layer_id: Layer name.
    :raises KitLayerNotFoundError: If there is no such layer to see.
    """
    layer = _catalog().layer(layer_id)
    if layer is None:
        raise _layer_not_found(layer_id)
    return layer.path


def readable_kit(layer_id: str, name: str) -> KitPlace:
    """
    Return where to read kit *name* of a layer from.

    Of another team's layer the caller sees only the kits it offers; for any
    other name the layer does not exist.

    :param layer_id: Layer name.
    :param name: Kit name, not checked for a layer visible as a whole.
    :raises KitLayerNotFoundError: If there is no such layer to see.
    """
    catalog = _catalog()
    layer = catalog.layer(layer_id)
    if layer is not None:
        return KitPlace(name, layer.path)
    if catalog.find(f"{layer_id}/{name}") is None:
        raise _layer_not_found(layer_id)
    return KitPlace(f"{layer_id}/{name}", None)


def _check_write(layer: KitLayerConfig) -> KitLayerConfig:
    """Return *layer* if the caller may change its rules over REST."""
    if not authz.may_edit_layer(current_roles(), layer):
        raise authz.layer_right_required(layer)
    if layer.rest_readonly:
        raise kits_mod.KitLayerReadonlyError(layer.name)
    return layer


def visible_team(team_id: str) -> KitLayerConfig:
    """
    Return the layer of one of the caller's own teams.

    :param team_id: Team id (layer name).
    :raises TeamNotFoundError: If the caller is in no such team. The answer
        is the same for a team that does not exist.
    """
    layer = next((x for x in _catalog().teams if x.name == team_id), None)
    if layer is None:
        raise kits_mod.TeamNotFoundError(team_id)
    return layer


def writable_team(team_id: str) -> KitLayerConfig:
    """
    Return the layer of one of the caller's own teams whose rules they may
    change.

    :param team_id: Team id (layer name).
    :raises TeamNotFoundError: If the caller is in no such team.
    :raises AccessDeniedError: If the caller lacks the editor role.
    :raises KitLayerReadonlyError: If the catalog is managed in git.
    """
    return _check_write(visible_team(team_id))


def writable_company_layer() -> KitLayerConfig:
    """
    Return the company-wide layer whose rules REST writes.

    The last one that is not read-only: where a new entry goes when several
    company-wide layers exist.

    :raises AccessDeniedError: If the caller is no admin.
    :raises KitLayerReadonlyError: If every company-wide layer is read-only.
    """
    authz.require_admin()
    company = _catalog().company
    layer = last_writable(company)
    if layer is None:
        raise kits_mod.KitLayerReadonlyError(
            company[-1].name if company else "company-wide"
        )
    return layer
