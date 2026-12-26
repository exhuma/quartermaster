"""
Generic layer helpers for a layered directory catalog.

The functions work on a sequence of :class:`~app.config.KitLayerConfig` and
know neither kits nor prompts.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from app.catalog.errors import CatalogLayerNotFoundError
from app.config import KitLayerConfig


def last_writable(layers: Sequence[KitLayerConfig]) -> KitLayerConfig | None:
    """
    Return the last layer whose rules REST may write.

    :param layers: Layers, base → overlay.
    :returns: The layer, or ``None`` when all are read-only.
    """
    return next((x for x in reversed(layers) if not x.rest_readonly), None)


def layer_path(layers: list[KitLayerConfig], layer_id: str) -> Path:
    """
    Return the path for a named layer.

    :param layers: Configured layers, base → overlay.
    :param layer_id: Layer name to look up.
    :returns: The layer's root path.
    :raises CatalogLayerNotFoundError: If no such layer is configured.
    """
    for layer in layers:
        if layer.name == layer_id:
            return layer.path
    raise CatalogLayerNotFoundError(layer_id)


def list_layers(layers: list[KitLayerConfig]) -> list[dict[str, Any]]:
    """
    Return metadata for every configured layer.

    :param layers: Configured layers, base → overlay.
    :returns: List of ``{name, readonly, rest_readonly, webdav_readonly}``
        dicts, ordered base → overlay. The server path stays out: it tells
        callers nothing they need.
    """
    return [
        {
            "name": layer.name,
            "readonly": layer.readonly,
            "rest_readonly": layer.rest_readonly,
            "webdav_readonly": layer.webdav_readonly,
        }
        for layer in layers
    ]


def require_exists(
    name: str, exists: bool, *, not_found: Callable[[str], Exception]
) -> None:
    """
    Raise via *not_found* when *exists* is false.

    A thin "does this name exist" guard: callers compute *exists* against
    whatever merged-or-per-layer view is appropriate for their catalog, so
    this function stays oblivious to how existence is actually determined.

    :param name: The name being checked (passed to *not_found*).
    :param exists: Whether the name was found.
    :param not_found: Exception factory, e.g. ``KitNotFoundError``.
    :raises Exception: Whatever ``not_found(name)`` constructs, when
        *exists* is false.
    """
    if not exists:
        raise not_found(name)
