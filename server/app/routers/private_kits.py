"""Private-kit API (owner-scoped), read-only.

A private kit is a standalone kit visible only to its owner. These routes are
gated by **ownership**, not a role: any authenticated user may read
their own private kits. Every read is confined to the
caller's private root (``private_root_for(sub)``) by passing ``root=`` to the
shared :mod:`app.services.kit_service` functions.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import HTTPException, status

from app import kits as kits_mod
from app.catalog.router_base import new_api_router
from app.identity import current_sub
from app.private_kits import private_root_for
from app.services import kit_service as svc

router = new_api_router(prefix="/api/private-kits", tags=["private-kits"])


def _subject() -> str:
    """Return the authenticated caller's stable subject, or 401."""
    sub = current_sub()
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No authenticated user.",
        )
    return sub


def _root() -> Path:
    """Return the caller's owner-scoped private-kit root."""
    return private_root_for(_subject())


@router.get("")
def list_private_kits() -> list[dict[str, Any]]:
    """List the caller's own private kits (never anyone else's)."""
    return svc.list_own_private_kits(_subject())


@router.get("/{name}")
def get_private_kit(name: str) -> dict[str, Any]:
    """Return detail for one of the caller's private kits (404 otherwise)."""
    return svc.get_kit_detail(name, root=_root())


@router.get("/{name}/versions/{version}/outline")
def get_private_outline(name: str, version: str) -> dict[str, Any]:
    """Return the section outline for a private kit version."""
    return kits_mod.read_kit_outline(name, version, root=_root())


@router.get("/{name}/versions/{version}/sections/{section_id}")
def get_private_section(
    name: str, version: str, section_id: str
) -> dict[str, Any]:
    """Return one section of one of the caller's private kits."""
    return svc.get_section(name, version, section_id, root=_root())
