"""
Prompt API (REST over the prompts the caller sees), read-only.

Mirrors ``app.routers.kits_admin``: a prompt is
``/api/prompts/{name}?space={space}``.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Query

from app.catalog.router_base import new_api_router
from app.services import kit_service as svc
from app.visibility import visible_catalog

router = new_api_router(prefix="/api/prompts", tags=["prompts"])


@router.get("")
def list_prompts() -> list[dict[str, Any]]:
    """List all prompts with compact metadata."""
    return svc.list_prompts()


@router.get("/{name}")
def get_prompt(
    name: str,
    space: Annotated[
        str | None, Query(description="The address of the prompt's space.")
    ] = None,
) -> dict[str, Any]:
    """Return detail for a single prompt."""
    prompt = svc.find_prompt(svc.address(name, space), visible_catalog())
    return svc.get_prompt_detail(prompt)
