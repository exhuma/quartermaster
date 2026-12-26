"""
Layer-namespaced prompt endpoints, read-only.

Exposes each configured prompt layer as a virtual path segment so callers
can read a specific layer rather than the merged view. The
merged-view endpoints in ``prompts_admin`` remain the default. Mirrors
``app.routers.kits_layers`` but for the sectionless prompts catalog.

URL shape:
  GET /api/prompts/layers                    → list layers
  GET /api/prompts/layers/{layer_id}         → list prompts in layer
  GET /api/prompts/layers/{layer_id}/{name}  → prompt detail in layer
"""

from __future__ import annotations

from typing import Any

from app import prompt_catalog as prompts_mod
from app.catalog.router_base import new_api_router
from app.services import prompt_catalog_service as svc
from app.services.prompt_catalog_service import _layer_path

router = new_api_router(prefix="/api/prompts/layers", tags=["prompt-layers"])


@router.get("")
def list_layers() -> list[dict[str, Any]]:
    """Return all configured prompt layers (name, path, readonly)."""
    return svc.list_layers()


@router.get("/{layer_id}")
def list_prompts_in_layer(layer_id: str) -> list[dict[str, Any]]:
    """List prompts present in a specific layer (un-merged view)."""
    root = _layer_path(layer_id)
    prompts = []
    for name, path in prompts_mod._prompt_paths(root).items():
        title, description = prompts_mod._load_prompt_meta(path)
        prompts.append(
            {
                "name": name,
                "title": title,
                "description": description,
                "layer": layer_id,
            }
        )
    return prompts


@router.get("/{layer_id}/{name}")
def get_prompt_in_layer(layer_id: str, name: str) -> dict[str, Any]:
    """Return prompt detail from a specific layer (un-merged)."""
    root = _layer_path(layer_id)
    return svc.get_prompt_detail(name, root=root)
