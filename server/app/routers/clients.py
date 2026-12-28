"""
Client (User-Agent) registration API.

Registers the ``User-Agent`` of a programmatic client so it is allowed
through the :class:`~app.user_agent.UserAgentMiddleware` gate. Simple by
design: it identifies clients, it is not a strong access control. Changes need
a person, so a script cannot register itself.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field

from app.authz import require_person
from app.config import get_settings
from app.media_types import VendorJSONResponse, require_vendor_accept
from app.rate_limit import enforce_limit_or_429
from app.storage import client_registry

router = APIRouter(
    prefix="/api",
    tags=["clients"],
    default_response_class=VendorJSONResponse,
    dependencies=[Depends(require_vendor_accept)],
)


class ClientRegister(BaseModel):
    """Request body to register a client User-Agent."""

    user_agent: str = Field(min_length=1)
    label: str = ""


@router.post(
    "/clients",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_person)],
)
def register_client(
    payload: ClientRegister, request: Request, response: Response
) -> dict[str, Any]:
    """Register (or update) a client User-Agent (idempotent)."""
    client_host = request.client.host if request.client else "unknown"
    enforce_limit_or_429(
        key=f"register-client:{client_host}",
        limit=20,
        window_seconds=60,
        scope="client registration",
    )
    record = client_registry.register(
        get_settings().client_registry_path,
        payload.user_agent,
        payload.label,
    )
    response.headers["Location"] = f"/api/clients/{record['id']}"
    return record


@router.get("/clients")
def list_clients() -> list[dict[str, Any]]:
    """List registered client User-Agents."""
    return client_registry.load_clients(get_settings().client_registry_path)


@router.delete(
    "/clients/{client_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_person)],
)
def delete_client(client_id: str) -> Response:
    """Remove a registered client by id (idempotent)."""
    client_registry.unregister(get_settings().client_registry_path, client_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
