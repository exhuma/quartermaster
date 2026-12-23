"""
Teams and the company-wide catalog: what agents get, what teams offer and
subscribe to, and the picker for a mandatory kit.

Thin routing layer: the rights and the 404 for a team the caller is not in
come from :mod:`app.services.kit_access`, the content from
:mod:`app.services.team_service`.

URL shape:
  GET /api/teams                                 → the caller's own teams
  GET /api/teams/{team_id}                       → one team's page
  GET /api/teams/{team_id}/mandatory-candidates  → kits to make mandatory
  GET /api/company-catalog                       → the company-wide page
  GET /api/company-catalog/mandatory-candidates  → kits to make mandatory
  PUT    /api/teams/{team_id}/mandatory/{address}  → make a kit mandatory
  DELETE /api/teams/{team_id}/mandatory/{address}  → stop it
  PUT    /api/teams/{team_id}/offers/{kit}         → offer a kit to all teams
  DELETE /api/teams/{team_id}/offers/{kit}         → withdraw it
  PUT    /api/teams/{team_id}/subscriptions/{address} → get another team's kit
  DELETE /api/teams/{team_id}/subscriptions/{address} → stop getting it
  PUT    /api/company-catalog/mandatory/{address}  → as above, company-wide
  DELETE /api/company-catalog/mandatory/{address}
Changes answer with the refreshed page; they are idempotent.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, Query, Response
from pydantic import BaseModel, Field

from app.catalog.router_base import new_api_router
from app.config import KitLayerConfig
from app.services import kit_access as access
from app.services import team_rules_service as rules_svc
from app.services import team_service as svc

router = new_api_router(prefix="/api", tags=["teams"])

VisibleTeam = Annotated[KitLayerConfig, Depends(access.visible_team)]
WritableTeam = Annotated[KitLayerConfig, Depends(access.writable_team)]
WritableCompany = Annotated[
    KitLayerConfig, Depends(access.writable_company_layer)
]


class Subscription(BaseModel):
    """The major version of a kit a team follows."""

    version: str = Field(max_length=20, examples=["v1"])


Query_ = Query(
    "", max_length=200, description="Words that must all occur, any case."
)
Limit = Query(20, ge=1, le=50, description="Most results.")


@router.get("/teams")
def list_teams() -> list[dict[str, Any]]:
    """List the caller's own teams."""
    return svc.list_teams()


@router.get("/teams/{team_id}")
def get_team(team: VisibleTeam) -> dict[str, Any]:
    """Return what a team's agents get, its subscriptions and offers."""
    return svc.get_team(team)


@router.get("/teams/{team_id}/mandatory-candidates")
def team_mandatory_candidates(
    team: VisibleTeam, q: str = Query_, limit: int = Limit
) -> list[dict[str, Any]]:
    """Search the kits a team may still make mandatory."""
    return svc.team_candidates(team, q, limit)


@router.get("/company-catalog")
def get_company_catalog() -> dict[str, Any]:
    """Return what everybody gets from the company-wide catalog."""
    return svc.get_company()


@router.get("/company-catalog/mandatory-candidates")
def company_mandatory_candidates(
    q: str = Query_, limit: int = Limit
) -> list[dict[str, Any]]:
    """Search the kits that may still be made mandatory for everybody."""
    return svc.company_candidates(q, limit)


def _created(
    page: tuple[dict[str, Any], bool], response: Response
) -> dict[str, Any]:
    body, created = page
    if created:
        response.status_code = 201
    return body


@router.put("/teams/{team_id}/mandatory/{address:path}")
def make_mandatory_for_team(
    team: WritableTeam, address: str, response: Response
) -> dict[str, Any]:
    """Make a kit mandatory for a team (201 when it was not, else 200)."""
    return _created(rules_svc.add_mandatory(team, address), response)


@router.delete("/teams/{team_id}/mandatory/{address:path}")
def stop_mandatory_for_team(team: WritableTeam, address: str) -> dict[str, Any]:
    """Stop a kit from being mandatory for a team (idempotent)."""
    return rules_svc.remove_mandatory(team, address)


@router.put("/teams/{team_id}/offers/{kit}")
def offer_team_kit(
    team: WritableTeam, kit: str, response: Response
) -> dict[str, Any]:
    """Offer one of the team's kits to the others (201 when new, else 200)."""
    return _created(rules_svc.offer(team, kit), response)


@router.delete("/teams/{team_id}/offers/{kit}")
def withdraw_team_offer(team: WritableTeam, kit: str) -> dict[str, Any]:
    """Withdraw an offer (idempotent): its subscribers lose the kit."""
    return rules_svc.withdraw_offer(team, kit)


@router.put("/teams/{team_id}/subscriptions/{address:path}")
def subscribe_team(
    team: WritableTeam, address: str, payload: Subscription, response: Response
) -> dict[str, Any]:
    """Subscribe a team to a kit another team offers, or follow another major
    of it (201 when it did not subscribe before, else 200)."""
    return _created(
        rules_svc.subscribe(team, address, payload.version), response
    )


@router.delete("/teams/{team_id}/subscriptions/{address:path}")
def unsubscribe_team(team: WritableTeam, address: str) -> dict[str, Any]:
    """End a subscription (idempotent)."""
    return rules_svc.unsubscribe(team, address)


@router.put("/company-catalog/mandatory/{address:path}")
def make_mandatory_for_all(
    layer: WritableCompany, address: str, response: Response
) -> dict[str, Any]:
    """Make a kit mandatory for everybody (201 when it was not, else 200)."""
    return _created(rules_svc.add_mandatory(layer, address), response)


@router.delete("/company-catalog/mandatory/{address:path}")
def stop_mandatory_for_all(
    layer: WritableCompany, address: str
) -> dict[str, Any]:
    """Stop a kit from being mandatory for everybody (idempotent)."""
    return rules_svc.remove_mandatory(layer, address)
