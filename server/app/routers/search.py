"""
Search API over the kit catalog: by phrase, or by task as agents do.

Read-only, thin routing layer per the module-fastapi 3-layer rule: parse
the query params and delegate to :func:`app.kits.search_catalog`, which
owns all scoring/matching logic: it matches a literal phrase against kit
metadata and section content. ``/api/kit-suggestions`` previews what the
``resolve_kits`` MCP tool would select for a task. No ``kit_service``
involvement: there is no mutation.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.kits import search_catalog
from app.media_types import VendorJSONResponse, require_vendor_accept
from app.resolver import preview_kits
from app.visibility import shared_view

router = APIRouter(
    prefix="/api",
    tags=["search"],
    default_response_class=VendorJSONResponse,
    dependencies=[Depends(require_vendor_accept)],
    responses={406: {"description": "Vendor media type not requested."}},
)


@router.get("/search")
def search(
    q: str = Query("", description="Free-text search phrase."),
    limit: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    """Search the names, metadata and section content of the shared kits the
    caller may see (their private ones are left out)."""
    return search_catalog(q, limit=limit, subject=shared_view())


@router.get("/kit-suggestions")
def kit_suggestions(
    task: str = Query(
        min_length=1, max_length=2000, description="The work to be done."
    ),
) -> dict[str, Any]:
    """Return which kits the caller's agent would get for a task."""
    return preview_kits(task)
