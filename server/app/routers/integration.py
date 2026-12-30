"""
Integration metadata API for the web UI.

Read-only endpoint that feeds the "how to integrate the MCP into a coding
agent" page: the MCP endpoint URL and the identity provider that agents
authenticate against. Nothing here touches the catalog.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.config import get_settings
from app.media_types import (
    VENDOR_MEDIA_TYPE,
    VendorJSONResponse,
    require_vendor_accept,
)
from app.templating import load_asset

router = APIRouter(
    prefix="/api",
    tags=["integration"],
    default_response_class=VendorJSONResponse,
    dependencies=[Depends(require_vendor_accept)],
    responses={406: {"description": "Vendor media type not requested."}},
)


@router.get("/integration")
def integration() -> dict[str, Any]:
    """
    Return the data the web UI's Connect page needs.

    :returns: Server origin, MCP URL, OAuth discovery details for MCP clients
        and the canonical ``AGENTS.md`` block (``agents_md_block``). On a
        server without sign-in the provider fields are null and
        ``auth_disabled`` is true: the client presents no token.
    """
    settings = get_settings()
    signs_in = not settings.auth_disabled
    return {
        "agents_md_block": load_asset("text", "agents-md-block.md"),
        "server_origin": settings.server_origin,
        "mcp_url": f"{settings.server_origin}/kits/mcp",
        "auth_disabled": settings.auth_disabled,
        "oidc_issuer": settings.oidc_issuer if signs_in else None,
        "mcp_client_id": settings.mcp_client_id if signs_in else None,
        "oauth_scopes": settings.oauth_scopes if signs_in else [],
        "oauth_metadata_url": (
            settings.oauth_metadata_url if signs_in else None
        ),
        "api_media_type": VENDOR_MEDIA_TYPE,
    }
