"""
What the REST routes read from the prompts catalog.

The layer reuses ``app.prompt_catalog`` for all reads and path resolution,
mirroring ``app.services.kit_service``.

Without a *root*, reads cover the shared catalog only (``subject=None``): an
owner's private entry must not stand in for the shared one they work on.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app import prompt_catalog as prompts_mod
from app.catalog.errors import CatalogLayerNotFoundError
from app.prompt_catalog import PromptLayerNotFoundError
from app.services import catalog_service as catalog_svc

__all__ = [
    "list_prompts",
    "list_layers",
    "get_prompt_detail",
]


def _layer_path(layer_id: str) -> Path:
    """
    Return the path for a named prompt layer.

    :raises PromptLayerNotFoundError: If no such layer is configured.
    """
    settings = prompts_mod.get_settings()
    layers = prompts_mod._get_effective_layers(settings)
    try:
        return catalog_svc.layer_path(layers, layer_id)
    except CatalogLayerNotFoundError as exc:
        raise PromptLayerNotFoundError(layer_id) from exc


def list_prompts() -> list[dict[str, Any]]:
    """
    List all catalog prompts with compact metadata.

    :returns: List of ``{name, title, description, source_layer, broken,
        error}``.
    """
    return [
        {
            "name": p.name,
            "title": p.title,
            "description": p.description,
            "source_layer": p.source_layer,
            "broken": p.broken,
            "error": p.error,
        }
        for p in prompts_mod.list_all_prompts(subject=None)
    ]


def list_layers() -> list[dict[str, Any]]:
    """
    Return metadata for all configured prompt layers.

    :returns: List of ``{name, path, readonly, rest_readonly,
        webdav_readonly}`` dicts, ordered base → overlay. Empty when no
        prompt layer is configured (a valid steady state for prompts).
    """
    settings = prompts_mod.get_settings()
    layers = prompts_mod._get_effective_layers(settings)
    return catalog_svc.list_layers(layers)


def get_prompt_detail(name: str, root: Path | None = None) -> dict[str, Any]:
    """
    Return a single prompt's metadata and body.

    :param name: Prompt name.
    :param root: When given, read from this root only (layer-specific).
    :returns: ``{name, title, description, source_layer, body}`` for the
        merged view (the layer-specific view omits ``source_layer``).
    :raises PromptNotFoundError: If the prompt does not exist.
    """
    detail = prompts_mod.read_prompt(name, subject=None, root=root)
    result: dict[str, Any] = {
        "name": detail.name,
        "title": detail.title,
        "description": detail.description,
        "body": detail.body,
    }
    if root is None:
        result["source_layer"] = detail.source_layer
    return result
