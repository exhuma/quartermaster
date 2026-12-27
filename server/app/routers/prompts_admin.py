"""
Prompt API (REST over the shared prompts catalog, merged view), read-only.

Thin routing layer per the module-fastapi 3-layer rule: parse the request,
delegate to ``app.services.prompt_catalog_service``, and let
domain exceptions propagate to the handlers registered in
``app.main.create_app``. No business logic and no filesystem access here.

Mirrors ``app.routers.kits_admin`` but for the separate, unversioned,
sectionless prompts catalog: nouns-only URLs, no version segment.
"""

from __future__ import annotations

from typing import Any

from app.catalog.router_base import new_api_router
from app.services import prompt_catalog_service as svc

router = new_api_router(prefix="/api/prompts", tags=["prompts"])


@router.get("")
def list_prompts() -> list[dict[str, Any]]:
    """List all catalog prompts with compact metadata."""
    return svc.list_prompts()


@router.get("/{name}")
def get_prompt(name: str) -> dict[str, Any]:
    """Return detail for a single prompt (merged view)."""
    return svc.get_prompt_detail(name)
