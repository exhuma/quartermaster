"""Shared ``APIRouter`` boilerplate for ``/api`` catalog routers.

They all need the same ``default_response_class``, vendor-``Accept``
dependency and 406 response doc.
"""

from __future__ import annotations

from enum import Enum

from fastapi import APIRouter, Depends

from app.media_types import VendorJSONResponse, require_vendor_accept


def new_api_router(*, prefix: str, tags: list[str | Enum]) -> APIRouter:
    """
    Build an ``/api`` router with the standard vendor-media-type wiring.

    :param prefix: URL prefix for every route on this router, e.g.
        ``"/api/kits"``.
    :param tags: OpenAPI tags applied to this router's endpoints.
    :returns: A configured, empty ``APIRouter`` ready for route
        registration.
    """
    return APIRouter(
        prefix=prefix,
        tags=tags,
        default_response_class=VendorJSONResponse,
        dependencies=[Depends(require_vendor_accept)],
        responses={406: {"description": "Vendor media type not requested."}},
    )
