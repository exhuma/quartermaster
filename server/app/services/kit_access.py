"""
What a REST caller may read and change in the kit layers.

The routers ask here for the place a request works on, before any service
function runs. Everything goes by the caller's *shared* view
(:func:`app.visibility.shared_view`): a private kit never stands in for the
shared one, on reads or on writes.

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
from app.visibility import VisibleCatalog, shared_view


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
    return kits_mod.visible_catalog(shared_view())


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

    Of another team's layer the caller sees only the kits their teams
    subscribe to; for any other name the layer does not exist.

    :param layer_id: Layer name.
    :param name: Kit name, not checked for a layer visible as a whole.
    :raises KitLayerNotFoundError: If there is no such layer to see.
    """
    catalog = _catalog()
    layer = catalog.layer(layer_id)
    if layer is not None:
        return KitPlace(name, layer.path)
    shared = catalog.find(f"{layer_id}/{name}")
    if shared is None:
        raise _layer_not_found(layer_id)
    return KitPlace(f"{layer_id}/{name}", None)


def _may_write(layer: KitLayerConfig) -> Path:
    """Return the root of *layer* if the caller may change it over REST."""
    if not authz.may_edit_layer(current_roles(), layer):
        raise authz.layer_right_required(layer)
    if layer.rest_readonly:
        raise kits_mod.KitLayerReadonlyError(layer.name)
    return layer.path


def writable_layer(layer_id: str) -> Path:
    """
    Return the root of a layer the caller may change.

    :param layer_id: Layer name.
    :raises KitLayerNotFoundError: If there is no such layer to see.
    :raises AccessDeniedError: If the caller lacks the right to change it.
    :raises KitLayerReadonlyError: If the layer is read-only over REST.
    """
    layer = _catalog().layer(layer_id)
    if layer is None:
        raise _layer_not_found(layer_id)
    return _may_write(layer)


def writable_kit_layer(layer_id: str, name: str) -> Path:
    """
    Return the root of the layer to change kit *name* in.

    :param layer_id: Layer name.
    :param name: Kit name; it need not exist.
    :raises KitLayerNotFoundError: If there is no such layer to see.
    :raises AccessDeniedError: If the caller lacks the right, as for a kit
        that is only shared with them.
    :raises KitLayerReadonlyError: If the layer is read-only over REST.
    """
    catalog = _catalog()
    if catalog.layer(layer_id) is None:
        if catalog.find(f"{layer_id}/{name}") is not None:
            raise authz.foreign_kit_unchangeable()
        raise _layer_not_found(layer_id)
    return writable_layer(layer_id)


def default_write_root() -> Path:
    """
    Return the root of the last company-wide layer REST may write.

    Where a kit goes that is created without naming a layer: never into a
    team's.

    :raises AccessDeniedError: If the caller is no admin.
    :raises KitLayerReadonlyError: If every company-wide layer is read-only.
    """
    authz.require_admin()
    company = _catalog().company
    for layer in reversed(company):
        if not layer.rest_readonly:
            return layer.path
    raise kits_mod.KitLayerReadonlyError(
        company[-1].name if company else "company-wide"
    )


def writable_kit(name: str) -> Path:
    """
    Return the root to change the kit at a bare *name* in.

    :param name: Bare kit name. When a team's kit holds it, that team's
        layer; otherwise :func:`default_write_root`, whether or not there is
        such a kit.
    :raises AccessDeniedError: If the caller lacks the right.
    :raises KitLayerReadonlyError: If the layer is read-only over REST.
    """
    kit = _catalog().find(name)
    if kit is None or kit.team is None:
        return default_write_root()
    if kit.foreign:
        raise authz.foreign_kit_unchangeable()
    return _may_write(kit.layer)


def writable_kit_content(name: str) -> Path:
    """
    Return the root to change the sections of the kit at a bare *name* in.

    Like :func:`writable_kit`, but a company-wide kit is changed in the layer
    that owns it.

    :raises KitNotFoundError: If an admin names no kit.
    """
    kit = _catalog().find(name)
    if kit is not None and kit.team is None:
        return _may_write(kit.layer)
    root = writable_kit(name)
    if kit is None:
        raise kits_mod.KitNotFoundError(name)
    return root
