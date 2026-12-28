"""Current-user endpoint: identity + what the caller's roles make them.

The SPA needs to know whether to render editing controls. Which token claims
hold roles, and which roles matter, is server configuration, so the server
reports the outcome instead of leaving the SPA to read its token.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.authz import is_admin, is_editor, may_create_spaces
from app.identity import current_label, current_sub
from app.media_types import VendorJSONResponse, require_vendor_accept

router = APIRouter(
    prefix="/api",
    tags=["me"],
    default_response_class=VendorJSONResponse,
    dependencies=[Depends(require_vendor_accept)],
    responses={406: {"description": "Vendor media type not requested."}},
)


@router.get("/me")
def get_me() -> dict[str, Any]:
    """
    Return who the caller is and what their roles let them do.

    ``admin`` allows changing what belongs to everybody. ``editor`` allows
    changing the rules of the caller's own teams, and nothing without a
    team. All rights are false for an agent, whatever its owner may do.
    """
    return {
        "sub": current_sub() or "",
        "label": current_label() or "",
        "admin": is_admin(),
        "editor": is_editor(),
        "may_create_spaces": may_create_spaces(),
    }
