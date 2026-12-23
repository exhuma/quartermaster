"""
Layer-namespaced kit CRUD endpoints.

Exposes each kit layer the caller may see as a virtual path segment so
callers can read and write a specific layer rather than the merged view.  The
merged-view endpoints in ``kits_admin`` remain the default.

A layer the caller may not see answers like one that does not exist. The one
exception is a kit its team shares with the caller: that kit is readable here,
since this is where a ``team/name`` address is served.

URL shape (every path below starts with ``/api/kits/layers``):
  GET    /                                   → list layers
  GET    /{layer_id}                         → list kits in layer
  GET    /{layer_id}/{name}                  → kit detail in layer
  POST   /{layer_id}                         → create kit in layer
  DELETE /{layer_id}/{name}                  → delete kit from layer
  GET    /{layer_id}/{name}/applicability    → applicability in layer
  PUT    /{layer_id}/{name}/applicability    → replace applicability
  GET    /{layer_id}/{name}/versions         → versions in layer
  POST   /{layer_id}/{name}/versions         → add version to layer
  DELETE /{layer_id}/{name}/versions/{version}       → delete version
  GET    /{layer_id}/{name}/versions/{v}/outline     → outline in layer
  GET    /{layer_id}/{name}/versions/{v}/sections/{id}  → get section
  PUT    /{layer_id}/{name}/versions/{v}/sections/{id}  → put section
  DELETE /{layer_id}/{name}/versions/{v}/sections/{id}  → delete section
  GET    /{layer_id}/{name}/changelog        → changelog in layer
  GET    /{layer_id}/{name}/compare          → changes between versions
``/{layer_id}/{name}/version-adoption`` is in :mod:`app.routers.metrics`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, Query, Response, status

from app import kits as kits_mod
from app.catalog.router_base import new_api_router
from app.routers.kit_schemas import KitCreate, SectionUpsert, VersionCreate
from app.routers.kit_schemas import section_inputs as _inputs
from app.services import kit_access as access
from app.services import kit_service as svc
from app.services.kit_access import KitPlace
from app.visibility import shared_view

router = new_api_router(prefix="/api/kits/layers", tags=["kit-layers"])

# What a request works on. Each dependency answers 404 for a layer the caller
# may not see, as for one that does not exist, then 403 for a missing right.
ReadableLayer = Annotated[Path, Depends(access.readable_layer)]
ReadableKit = Annotated[KitPlace, Depends(access.readable_kit)]
WritableLayer = Annotated[Path, Depends(access.writable_layer)]
WritableKitLayer = Annotated[Path, Depends(access.writable_kit_layer)]


# ---------------------------------------------------------------------------
# Layer list
# ---------------------------------------------------------------------------


@router.get("")
def list_layers() -> list[dict[str, Any]]:
    """Return the kit layers the caller may see (name, path, readonly)."""
    return svc.list_layers()


# ---------------------------------------------------------------------------
# Kits within a layer
# ---------------------------------------------------------------------------


@router.get("/{layer_id}")
def list_kits_in_layer(
    layer_id: str, root: ReadableLayer
) -> list[dict[str, Any]]:
    """List kits present in a specific layer (un-merged view)."""
    all_versions = kits_mod._kit_version_paths(root)
    kits = []
    for name, versions in all_versions.items():
        latest = max(versions, key=kits_mod._version_key)
        index = kits_mod._load_kit_index(versions[latest], name)
        kits.append(
            {
                "name": name,
                "description": index.summary,
                "versions": list(versions.keys()),
                "latest_version": latest,
                "layer": layer_id,
            }
        )
    return kits


@router.post(
    "/{layer_id}",
    status_code=status.HTTP_201_CREATED,
)
def create_kit_in_layer(
    layer_id: str,
    payload: KitCreate,
    response: Response,
    root: WritableLayer,
) -> dict[str, Any]:
    """Create a kit in a specific layer (403 if readonly)."""
    detail = svc.create_kit(
        name=payload.name,
        applicability=payload.applicability,
        summary=payload.summary,
        sections=_inputs(payload.sections),
        changelog=payload.changelog,
        version=payload.version,
        root=root,
    )
    response.headers["Location"] = f"/api/kits/layers/{layer_id}/{payload.name}"
    return detail


@router.get("/{layer_id}/{name}")
def get_kit_in_layer(kit: ReadableKit) -> dict[str, Any]:
    """Return kit detail from a specific layer (un-merged)."""
    return svc.get_kit_detail(*kit)


@router.delete(
    "/{layer_id}/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_kit_from_layer(name: str, root: WritableKitLayer) -> Response:
    """Delete a kit from a specific layer (idempotent, 403 if readonly)."""
    svc.delete_kit(name, root=root)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Applicability manifest
# ---------------------------------------------------------------------------


@router.get("/{layer_id}/{name}/applicability")
def get_applicability_in_layer(kit: ReadableKit) -> dict[str, Any]:
    """Return a kit's applicability manifest from a specific layer."""
    return svc.get_applicability(*kit)


@router.put(
    "/{layer_id}/{name}/applicability",
)
def replace_applicability_in_layer(
    name: str, applicability: dict[str, Any], root: WritableKitLayer
) -> dict[str, Any]:
    """Replace a kit's applicability manifest in a specific layer."""
    return svc.replace_applicability(name, applicability, root=root)


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------


@router.get("/{layer_id}/{name}/versions")
def list_versions_in_layer(kit: ReadableKit) -> list[str]:
    """List a kit's versions in a specific layer."""
    return svc.list_versions(*kit)


@router.post(
    "/{layer_id}/{name}/versions",
    status_code=status.HTTP_201_CREATED,
)
def create_version_in_layer(
    layer_id: str,
    name: str,
    payload: VersionCreate,
    response: Response,
    root: WritableKitLayer,
) -> list[str]:
    """Add a new version to a kit in a specific layer (403 if readonly)."""
    versions = svc.create_version(
        name,
        payload.version,
        summary=payload.summary,
        sections=_inputs(payload.sections),
        root=root,
    )
    response.headers["Location"] = (
        f"/api/kits/layers/{layer_id}/{name}/versions/{payload.version}"
    )
    return versions


@router.delete(
    "/{layer_id}/{name}/versions/{version}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_version_from_layer(
    name: str, version: str, root: WritableKitLayer
) -> Response:
    """Delete a version from a kit in a specific layer (403 if readonly)."""
    svc.delete_version(name, version, root=root)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{layer_id}/{name}/versions/{version}/outline")
def get_outline_in_layer(kit: ReadableKit, version: str) -> dict[str, Any]:
    """Return the section outline for a kit version in a specific layer."""
    return kits_mod.read_kit_outline(
        kit.name, version, root=kit.root, subject=shared_view()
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


@router.put(
    "/{layer_id}/{name}/versions/{version}/sections/{section_id}",
)
def put_section_in_layer(
    name: str,
    version: str,
    section_id: str,
    payload: SectionUpsert,
    root: WritableKitLayer,
) -> dict[str, Any]:
    """Create or replace a section in a specific layer (403 if readonly)."""
    return svc.put_section(
        name,
        version,
        section_id,
        title=payload.title,
        gloss=payload.gloss,
        always_load=payload.always_load,
        body=payload.body,
        root=root,
    )


@router.delete(
    "/{layer_id}/{name}/versions/{version}/sections/{section_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_section_from_layer(
    name: str, version: str, section_id: str, root: WritableKitLayer
) -> Response:
    """Delete a section from a specific layer (403 if readonly)."""
    svc.delete_section(name, version, section_id, root=root)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
        subject=shared_view(),
    )
