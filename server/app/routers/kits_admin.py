"""
Kit API (REST over the kits the caller sees), read-only.

Thin routing layer per the module-fastapi 3-layer rule: parse the
request, delegate to ``app.services.kit_service``, and let
domain exceptions propagate to the handlers registered in
``app.main.create_app``. No business logic and no filesystem access here.

URL design follows the module-api-design kit: nouns only (no verbs in
paths), no version segment in the URL: API versioning, when needed, is by
media type.

A kit is ``/api/kits/{name}?space={space}``. Without ``space``, a name that
several of the caller's spaces use answers 409 with the candidates.
With ``offered=true``, it is the kit as its space offers it to everybody, for
people who think about subscribing: all majors, whatever the caller gets.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, Query

from app.authz import require_person
from app.catalog.router_base import new_api_router
from app.kit_changes import compare_kit_versions
from app.kits import find_kit, read_kit_outline
from app.services import kit_service as svc
from app.visibility import VisibleKit, offered_catalog, visible_catalog

router = new_api_router(prefix="/api/kits", tags=["kits"])


def _kit(
    name: str,
    space: Annotated[
        str | None, Query(description="The address of the kit's space.")
    ] = None,
    offered: Annotated[
        bool,
        Query(
            description="Read the kit as the space offers it to others. Only "
            "for people, not for agents."
        ),
    ] = False,
) -> VisibleKit:
    """FastAPI dependency: the kit a request is about."""
    if offered:
        require_person()
        return find_kit(svc.address(name, space), offered_catalog(space or ""))
    return find_kit(svc.address(name, space), visible_catalog())


TheKit = Annotated[VisibleKit, Depends(_kit)]


@router.get("")
def list_kits() -> list[dict[str, Any]]:
    """List all kits with compact metadata."""
    return svc.list_kits()


@router.get("/{name}")
def get_kit(kit: TheKit) -> dict[str, Any]:
    """Return detail for a single kit."""
    return svc.get_kit_detail(kit)


@router.get("/{name}/versions/{version}/outline")
def get_outline(kit: TheKit, version: str) -> dict[str, Any]:
    """Return the cheap section map for a kit version."""
    return read_kit_outline(kit, version)


@router.get("/{name}/versions/{version}/sections/{section_id}")
def get_section(kit: TheKit, version: str, section_id: str) -> dict[str, Any]:
    """Return one section's metadata and body."""
    return svc.get_section(kit, version, section_id)


@router.get("/{name}/changelog")
def get_changelog(kit: TheKit) -> dict[str, str]:
    """Return the raw ``CHANGELOG.md`` text for a kit."""
    return {"changelog": svc.get_changelog(kit)}


@router.get("/{name}/compare")
def compare_versions(
    kit: TheKit,
    from_version: str = Query(alias="from"),
    to_version: str = Query(alias="to"),
) -> dict[str, Any]:
    """Summarise changes between two versions from the changelog."""
    return compare_kit_versions(kit, from_version, to_version)
