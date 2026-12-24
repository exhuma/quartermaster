"""
Search API over the kit catalog: by phrase, or by task as agents do.

Read-only, thin routing layer per the module-fastapi 3-layer rule: parse
the request and delegate. :func:`app.kits.search_catalog` owns the scoring and
matching of a literal phrase against kit metadata and section content.
``/api/kit-suggestions`` previews what the ``resolve_kits`` MCP tool would
select (``GET`` for a task, ``POST`` for a task and a context; the context is
private text and stays out of the URL), via
:mod:`app.services.suggestion_service`.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.kits import search_catalog
from app.media_types import VendorJSONResponse, require_vendor_accept
from app.services.suggestion_service import suggest_kits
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
    """Return which kits the caller's agent would get for a task, without a
    context. To send one, use ``POST``."""
    return suggest_kits(task)


class SuggestionRequest(BaseModel):
    """A task and, optionally, what it is about."""

    task: str = Field(
        min_length=1, max_length=2000, description="The work to be done."
    )
    context: str | None = Field(
        default=None,
        max_length=2000,
        description="What the work is about, in a sentence or two.",
    )


@router.post("/kit-suggestions")
def kit_suggestions_for_context(body: SuggestionRequest) -> dict[str, Any]:
    """Return which kits the caller's agent would get for a task and a
    context. The context is private text: it travels in the body, not in the
    URL, and is neither stored nor logged."""
    return suggest_kits(body.task, body.context)
