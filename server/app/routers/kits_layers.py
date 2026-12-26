"""
Layer-namespaced kit endpoints, read-only.

Exposes each kit layer the caller may see as a virtual path segment so
callers can read a specific layer rather than the merged view.  The
merged-view endpoints in ``kits_admin`` remain the default.

A layer the caller may not see answers like one that does not exist. The one
exception is a kit its team offers: anybody may read it here, to decide on a
subscription, since this is where a ``team/name`` address is served.

URL shape (every path below starts with ``/api/kits/layers``):
  GET /                                             → list layers
  GET /{layer_id}                                   → list kits in layer
  GET /{layer_id}/{name}                            → kit detail in layer
  GET /{layer_id}/{name}/applicability              → applicability in layer
  GET /{layer_id}/{name}/versions                   → versions in layer
  GET /{layer_id}/{name}/versions/{v}/outline       → outline in layer
  GET /{layer_id}/{name}/versions/{v}/sections/{id} → get section
  GET /{layer_id}/{name}/changelog                  → changelog in layer
  GET /{layer_id}/{name}/compare                    → changes between versions
``/{layer_id}/{name}/version-adoption`` is in :mod:`app.routers.metrics`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, Query

from app import kits as kits_mod
from app.catalog.router_base import new_api_router
from app.services import kit_access as access
from app.services import kit_service as svc
from app.services.kit_access import KitPlace
from app.visibility import browsing_view

router = new_api_router(prefix="/api/kits/layers", tags=["kit-layers"])

# What a request works on. Each dependency answers 404 for a layer the caller
# may not see, as for one that does not exist.
ReadableLayer = Annotated[Path, Depends(access.readable_layer)]
ReadableKit = Annotated[KitPlace, Depends(access.readable_kit)]


# ---------------------------------------------------------------------------
# Layer list
# ---------------------------------------------------------------------------


@router.get("")
def list_layers() -> list[dict[str, Any]]:
    """Return the kit layers the caller may see (name, read-only flags)."""
    return svc.list_layers()


# ---------------------------------------------------------------------------
# Kits within a layer
# ---------------------------------------------------------------------------


@router.get("/{layer_id}")
def list_kits_in_layer(
    layer_id: str, root: ReadableLayer
) -> list[dict[str, Any]]:
    """List kits present in a specific layer (un-merged view)."""
    return svc.list_layer_kits(root, layer_id)


@router.get("/{layer_id}/{name}")
def get_kit_in_layer(kit: ReadableKit) -> dict[str, Any]:
    """Return kit detail from a specific layer (un-merged)."""
    return svc.get_kit_detail(*kit)


# ---------------------------------------------------------------------------
# Applicability manifest
# ---------------------------------------------------------------------------


@router.get("/{layer_id}/{name}/applicability")
def get_applicability_in_layer(kit: ReadableKit) -> dict[str, Any]:
    """Return a kit's applicability manifest from a specific layer."""
    return svc.get_applicability(*kit)


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------


@router.get("/{layer_id}/{name}/versions")
def list_versions_in_layer(kit: ReadableKit) -> list[str]:
    """List a kit's versions in a specific layer."""
    return svc.list_versions(*kit)


@router.get("/{layer_id}/{name}/versions/{version}/outline")
def get_outline_in_layer(kit: ReadableKit, version: str) -> dict[str, Any]:
    """Return the section outline for a kit version in a specific layer."""
    return kits_mod.read_kit_outline(
        kit.name, version, root=kit.root, subject=browsing_view()
    )


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


@router.get("/{layer_id}/{name}/versions/{version}/sections/{section_id}")
def get_section_in_layer(
    kit: ReadableKit, version: str, section_id: str
) -> dict[str, Any]:
    """Return a section's metadata and body from a specific layer."""
    return svc.get_section(kit.name, version, section_id, root=kit.root)


# ---------------------------------------------------------------------------
# Changelog / comparison
# ---------------------------------------------------------------------------


@router.get("/{layer_id}/{name}/changelog")
def get_changelog_in_layer(kit: ReadableKit) -> dict[str, str]:
    """Return the raw ``CHANGELOG.md`` text of a kit in a specific layer."""
    return {"changelog": svc.get_changelog(*kit)}


@router.get("/{layer_id}/{name}/compare")
def compare_versions_in_layer(
    kit: ReadableKit,
    from_version: str = Query(alias="from"),
    to_version: str = Query(alias="to"),
) -> dict[str, Any]:
    """Summarise changes between two versions of a kit in a layer."""
    return kits_mod.compare_kit_versions(
        kit.name,
        from_version,
        to_version,
        root=kit.root,
        subject=browsing_view(),
    )
