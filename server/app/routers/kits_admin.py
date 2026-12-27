"""
Kit API (REST over the kit catalog), read-only.

Thin routing layer per the module-fastapi 3-layer rule: parse the
request, delegate to ``app.services.kit_service``, and let
domain exceptions propagate to the handlers registered in
``app.main.create_app``. No business logic and no filesystem access here.

URL design follows the module-api-design kit: nouns only (no verbs in
paths), no version segment in the URL — API versioning, when needed, is by
media type.

These routes take a bare kit name and mean the kit that holds it for the
caller, private kits left out. A kit listed as ``team/name`` is reached under
``/api/kits/layers/{team}/{name}`` (:mod:`app.routers.kits_layers`).
"""

from __future__ import annotations

from typing import Any

from fastapi import Query

from app import kits as kits_mod
from app.catalog.router_base import new_api_router
from app.services import kit_service as svc
from app.visibility import browsing_view

router = new_api_router(prefix="/api", tags=["kits"])

# ---------------------------------------------------------------------------
# Kits
# ---------------------------------------------------------------------------


@router.get("/kits")
def list_kits() -> list[dict[str, Any]]:
    """List all kits with compact metadata."""
    return svc.list_kits()


@router.get("/kits/{name}")
def get_kit(name: str) -> dict[str, Any]:
    """Return detail for a single kit."""
    return svc.get_kit_detail(name)


# ---------------------------------------------------------------------------
# Applicability manifest
# ---------------------------------------------------------------------------


@router.get("/kits/{name}/applicability")
def get_applicability(name: str) -> dict[str, Any]:
    """Return a kit's stored ``applicability.json``."""
    return svc.get_applicability(name)


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------


@router.get("/kits/{name}/versions")
def list_versions(name: str) -> list[str]:
    """List a kit's major versions, oldest first."""
    return svc.list_versions(name)


@router.get("/kits/{name}/versions/{version}/outline")
def get_outline(name: str, version: str) -> dict[str, Any]:
    """Return the cheap section map for a kit version."""
    return kits_mod.read_kit_outline(name, version, subject=browsing_view())


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


@router.get("/kits/{name}/versions/{version}/sections/{section_id}")
def get_section(name: str, version: str, section_id: str) -> dict[str, Any]:
    """Return one section's metadata and body."""
    return svc.get_section(name, version, section_id)


# ---------------------------------------------------------------------------
# Changelog / comparison
# ---------------------------------------------------------------------------


@router.get("/kits/{name}/changelog")
def get_changelog(name: str) -> dict[str, str]:
    """Return the raw ``CHANGELOG.md`` text for a kit."""
    return {"changelog": svc.get_changelog(name)}


@router.get("/kits/{name}/compare")
def compare_versions(
    name: str,
    from_version: str = Query(alias="from"),
    to_version: str = Query(alias="to"),
) -> dict[str, Any]:
    """Summarise changes between two versions from the changelog."""
    return kits_mod.compare_kit_versions(
        name, from_version, to_version, subject=browsing_view()
    )
