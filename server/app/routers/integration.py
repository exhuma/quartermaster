"""
Integration metadata API for the web UI.

Read-only endpoint that feeds the "how to integrate the MCP into a coding
agent" page: the MCP endpoint URL, the identity provider the SPA and agents
authenticate against, and which auth modes are enabled. Nothing here touches
the catalog.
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

    :returns: Server origin, MCP URL, OAuth discovery details,
        the SPA public client id, which auth modes are enabled and the canonical
        ``AGENTS.md`` block (``agents_md_block``). In
        auth-less mode the provider fields are null and ``auth_disabled`` is
        true — the client presents no token.
    """
    settings = get_settings()
    block = load_asset("text", "agents-md-block.md")
    if settings.auth_disabled:
        return {
            "agents_md_block": block,
            "server_origin": settings.server_origin,
            "mcp_url": f"{settings.server_origin}/kits/mcp",
            "auth_disabled": True,
            "oidc_issuer": None,
            "webui_client_id": None,
            "mcp_client_id": None,
            "oauth_scopes": [],
            "oauth_metadata_url": None,
            "copilot_auth_enabled": False,
            "api_media_type": VENDOR_MEDIA_TYPE,
            "client_registration_url": (
                f"{settings.server_origin}/api/clients"
            ),
        }
    return {
        "agents_md_block": block,
        "server_origin": settings.server_origin,
        "mcp_url": f"{settings.server_origin}/kits/mcp",
        "auth_disabled": False,
        "oidc_issuer": settings.oidc_issuer,
        "webui_client_id": settings.webui_oidc_client_id,
        "mcp_client_id": settings.mcp_client_id,
        "oauth_scopes": settings.oauth_scopes,
        "oauth_metadata_url": settings.oauth_metadata_url,
        "copilot_auth_enabled": settings.copilot_auth_enabled,
        "api_media_type": VENDOR_MEDIA_TYPE,
        "client_registration_url": f"{settings.server_origin}/api/clients",
    }
