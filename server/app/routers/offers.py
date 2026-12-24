"""
The kits teams offer to each other (``GET /api/offers``).

Everybody signed in sees them, read-only: offering and subscribing are
changes of a team (:mod:`app.routers.teams`).
"""

from __future__ import annotations

from typing import Any

from app.catalog.router_base import new_api_router
from app.services import offer_service as svc

router = new_api_router(prefix="/api", tags=["teams"])


@router.get("/offers")
def list_offers() -> list[dict[str, Any]]:
    """List the kits teams offer, the latest offers first."""
    return svc.list_offers()
