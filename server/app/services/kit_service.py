"""
Kit CRUD business logic (validate-before-commit).

Every mutation here assembles the *proposed* end-state in a staging area,
validates it with the very same loaders the read path uses
(:func:`app.kits._load_kit_index`, :func:`app.kits._validate_manifest`),
and only then atomically commits it to the catalog. A write that would
leave the catalog unable to load is rejected with
:class:`~app.kits.KitValidationError` and the on-disk state is untouched.

The layer reuses ``app.kits`` for all reads and path resolution so there is
a single source of truth for both discovery and validation. It obtains the
kits root via ``app.kits.get_settings`` (the same indirection reads use),
so tests that monkeypatch that callable affect writes too.

Reads and writes of one layer get its *root*. Without one, a read works on the
request caller's shared view (:func:`app.visibility.shared_view`): the kits as
they are served to the caller, without their private ones, which must not
stand in for the shared one they work on. A write always names its root; the
routers get it, with the caller's right to change it, from
:mod:`app.services.kit_access`.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app import domains as domains_mod
from app import kits as kits_mod
from app.catalog.layering import PRIVATE_LAYER_NAME
from app.catalog_files import clipped, parse_toml, read_text
from app.catalog_rules import CATALOG_FILENAME
from app.domain_ids import coerce_domain_ids
from app.kits import (
    KitConflictError,
    KitNotFoundError,
    KitValidationError,
)
from app.mandatory import mandatory_layers
from app.services import catalog_service as catalog_svc
from app.services.kit_facts import kit_facts
from app.services.offer_service import offer_of
from app.storage import kit_writes as writes
from app.visibility import VisibleCatalog, browsing_view, shared_view

__all__ = [
    "SectionInput",
    "list_kits",
    "list_layers",
    "get_kit_detail",
    "create_kit",
    "delete_kit",
    "get_applicability",
    "get_changelog",
    "replace_applicability",
    "list_versions",
    "create_version",
    "delete_version",
    "get_section",
    "put_section",
    "delete_section",
]


@dataclass(frozen=True)
class SectionInput:
    """
    A section to write into a kit version's ``instructions/`` directory.

    :param file: Section file basename, e.g. ``"invariant.md"``.
    :param title: Human-readable section title.
    :param gloss: One-line outline summary.
    :param always_load: Whether the section holds always-load invariants.
    :param body: Markdown body to write into the section file.
    """

    file: str
    title: str
    gloss: str
    always_load: bool
    body: str


def _toml_basic_string(value: str) -> str:
    """
    Render *value* as a TOML basic (double-quoted) string.

    Section titles/glosses and the kit summary are single-line free text;
    control characters and quotes are escaped per the TOML spec. The
    rendered index is always re-parsed by ``_load_kit_index`` before
    commit, so any emitter mistake is caught before reaching disk.

    :param value: Text to render.
    :returns: A quoted, escaped TOML basic string.
    """
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _render_index_toml(
    summary: str, sections: list[dict[str, Any]], domains: Sequence[str]
) -> str:
    """
    Render an ``index.toml`` document from a summary and section list.

    :param summary: Kit version summary.
    :param sections: Ordered section dicts with keys ``file``, ``title``
        and optionally ``gloss``, ``always_load``, ``binding``.
    :param domains: The version's domain tags; none renders no
        ``domains`` key.
    :returns: TOML text with a ``summary``, the ``domains`` and ordered
        ``[[sections]]``.
    """
    lines = [f"summary = {_toml_basic_string(summary)}"]
    if domains:
        tags = ", ".join(_toml_basic_string(d) for d in domains)
        lines.append(f"domains = [{tags}]")
    lines.append("")
    for section in sections:
        lines.append("[[sections]]")
        lines.append(f"file = {_toml_basic_string(section['file'])}")
        lines.append(f"title = {_toml_basic_string(section['title'])}")
        lines.append(f"gloss = {_toml_basic_string(section.get('gloss', ''))}")
        flag = "true" if section.get("always_load") else "false"
        lines.append(f"always_load = {flag}")
        if section.get("binding"):
            lines.append("binding = true")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def _populate_instructions(
    instr_dir: Path, summary: str, sections: list[SectionInput]
) -> None:
    """
    Write section bodies and an ``index.toml`` into *instr_dir*.

    :param instr_dir: Target ``instructions/`` directory (created here).
    :param summary: Kit version summary.
    :param sections: Sections to write, in document order.
    """
    instr_dir.mkdir(parents=True, exist_ok=True)
    for section in sections:
        writes.validate_section_file(section.file)
        writes.atomic_write_text(instr_dir / section.file, section.body)
    index_text = _render_index_toml(
        summary,
        [
            {
                "file": s.file,
                "title": s.title,
                "gloss": s.gloss,
                "always_load": s.always_load,
            }
            for s in sections
        ],
        (),
    )
    writes.atomic_write_text(instr_dir / "index.toml", index_text)


def _validate_instructions(instr_dir: Path, name: str, root: Path) -> None:
    """
    Validate a staged ``instructions/`` directory, raising on failure.

    Stricter than a read: a domain tag that the catalog the kit is written
    into does not declare (:func:`app.domains.load_write_registry`) is
    rejected here, where a read ignores it.

    :param instr_dir: Staged directory containing ``index.toml``.
    :param name: Kit name (for error messages).
    :param root: The layer root the kit is written into.
    :raises KitValidationError: If the index or its sections are invalid,
        or the index names an undeclared domain.
    """
    try:
        index = kits_mod._load_kit_index(instr_dir / "index.toml", name)
    except (ValueError, FileNotFoundError) as exc:
        raise KitValidationError(str(exc)) from exc
    if not index.domains:
        return
    registry, _problems = domains_mod.load_write_registry(root)
    unknown = [tag for tag in index.domains if tag not in registry]
    if unknown:
        raise KitValidationError(
            f"Index for kit {name!r} names domains no "
            f"{CATALOG_FILENAME} declares: {', '.join(unknown)}"
        )


# ---------------------------------------------------------------------------
# Reads (delegate to app.kits)
# ---------------------------------------------------------------------------


def _kit_place(name: str, root: Path | None) -> tuple[Path, str]:
    """Return the layer root and plain name of a kit: *root* and *name* as
    they are, or those of the kit at the address *name*."""
    if root is not None:
        return root, name
    kit = kits_mod.find_kit(name, browsing_view())
    return kit.layer.path, kit.name


def list_kits() -> list[dict[str, Any]]:
    """
    List the shared kits the caller sees with compact metadata.

    :returns: List of ``{name, description, versions, latest_version,
        source_layer, broken, error}`` and the facts of
        :func:`app.services.kit_facts.kit_facts` (``source``, ``mandatory``,
        ``mandatory_by``, ``editable``, ``editable_here``).
        *name* is the kit's address for the caller: ``team/name`` when
        another kit holds the bare name.
    """
    return _entries(kits_mod.visible_catalog(shared_view()))


def list_own_private_kits(subject: str) -> list[dict[str, Any]]:
    """
    List a caller's private kits, with the same facts as :func:`list_kits`.

    :param subject: The owner's stable subject.
    """
    return [
        entry
        for entry in _entries(kits_mod.visible_catalog(subject))
        if entry["source_layer"] == PRIVATE_LAYER_NAME
    ]


def _entries(catalog: VisibleCatalog) -> list[dict[str, Any]]:
    mandatory = mandatory_layers(catalog)
    by_address = {kit.address: kit for kit in catalog.kits}
    entries = []
    for info in kits_mod.list_all_kits(subject=catalog):
        kit = by_address[info.name]
        entries.append(
            {
                "name": info.name,
                "description": info.description,
                "versions": info.versions,
                "latest_version": info.latest_version,
                "source_layer": info.source_layer,
                "broken": info.broken,
                "error": info.error,
                **kit_facts(
                    catalog,
                    kit.layer,
                    address=kit.address,
                    relation=kit.relation,
                    mandatory=mandatory,
                ),
            }
        )
    return entries


def list_layer_kits(root: Path, layer: str) -> list[dict[str, Any]]:
    """
    List the kits one layer holds, without merging.

    :param root: The layer root.
    :param layer: The layer's name.
    :returns: List of ``{name, description, versions, latest_version, layer,
        broken, error}``; a kit with a broken index is reported as broken
        and the others are still listed.
    """
    return [
        {
            "name": kit.name,
            "description": kit.description,
            "versions": kit.versions,
            "latest_version": kit.latest_version,
            "layer": layer,
            "broken": kit.broken,
            "error": kit.error,
        }
        for kit in kits_mod.list_layer_kits(root, layer)
    ]


def _require_kit(name: str, root: Path) -> None:
    """Raise :class:`KitNotFoundError` if the layer at *root* has no kit
    *name*."""
    exists = name in kits_mod._kit_version_paths(root)
    catalog_svc.require_exists(name, exists, not_found=KitNotFoundError)


def list_layers() -> list[dict[str, Any]]:
    """
    Return metadata for the kit layers the caller may see as a whole.

    :returns: List of ``{name, readonly, rest_readonly, webdav_readonly}``
        dicts, ordered base → overlay.
    """
    layers = kits_mod.visible_catalog(shared_view()).layers
    return catalog_svc.list_layers(list(layers))


def get_kit_detail(name: str, root: Path | None = None) -> dict[str, Any]:
    """
    Return detail for a single kit: versions, applicability and facts.

    :param name: Kit name.
    :param root: When given, read from this root only (layer-specific).
    :returns: ``{name, versions, latest_version, source_layer, applicability}``
        and the facts of :func:`app.services.kit_facts.kit_facts` (``source``,
        ``mandatory``, ``mandatory_by``, ``editable``, ``editable_here``),
        plus *offer*: what other teams get of it, see
        :func:`app.services.offer_service.offer_of`. *latest_version* is the
        newest major the caller is served; of another team's kit there may be
        newer ones to read. For the layer-specific view *name* is the plain name
        and the kit is *mandatory* only when that layer's kit is the one the
        caller is served.
    :raises KitNotFoundError: If the kit does not exist.
    """
    if root is not None:
        return _layer_detail(name, root)
    catalog = kits_mod.visible_catalog(browsing_view())
    kit = kits_mod.find_kit(name, catalog)
    return {
        "name": kit.address,
        "versions": list(kit.versions),
        "latest_version": kit.latest,
        "source_layer": kit.layer.name,
        "applicability": get_applicability(name),
        "offer": offer_of(catalog, kit.key),
        **kit_facts(
            catalog,
            kit.layer,
            address=kit.address,
            relation=kit.relation,
        ),
    }


def _layer_detail(name: str, root: Path) -> dict[str, Any]:
    _require_kit(name, root=root)
    versions = list(kits_mod._kit_version_paths(root)[name].keys())
    detail: dict[str, Any] = {
        "name": name,
        "versions": versions,
        "latest_version": max(versions, key=kits_mod._version_key),
        "applicability": get_applicability(name, root=root),
    }
    catalog = kits_mod.visible_catalog(browsing_view())
    layer = catalog.layer_at(root)
    if layer is None:  # the caller's private layer
        catalog = kits_mod.visible_catalog()
        layer = catalog.layer_at(root)
    if layer is None:
        return detail
    held = catalog.find(name if layer.company_wide else f"{layer.name}/{name}")
    served = held is not None and held.layer.name == layer.name
    return {
        **detail,
        "source_layer": layer.name,
        "offer": offer_of(catalog, f"{layer.name}/{name}"),
        **kit_facts(
            catalog,
            layer,
            address=held.address if served and held else None,
        ),
    }


def list_versions(name: str, root: Path | None = None) -> list[str]:
    """
    List a kit's major versions, oldest first.

    :param name: Kit name.
    :param root: When given, list versions in this root only.
    :returns: Version labels, e.g. ``["v1", "v2"]``.
    :raises KitNotFoundError: If the kit does not exist.
    """
    if root is not None:
        _require_kit(name, root=root)
        return list(kits_mod._kit_version_paths(root)[name].keys())
    return list(kits_mod.find_kit(name, browsing_view()).versions)


def get_applicability(name: str, root: Path | None = None) -> dict[str, Any]:
    """
    Return the raw stored ``applicability.json`` for a kit.

    :param name: Kit name.
    :param root: When given, read from this root only.
    :returns: The parsed manifest object as stored on disk; ``{}`` when the
        kit has none (the file is optional).
    :raises KitNotFoundError: If the kit is missing.
    :raises BrokenKitError: If the file cannot be parsed.
    """
    root, name = _kit_place(name, root)
    if not writes.resolve_within(root, name).is_dir():
        raise KitNotFoundError(name)
    return kits_mod.read_manifest(root, name)


def _validate_new_manifest(applicability: dict[str, Any], name: str) -> None:
    """
    Validate a manifest about to be written.

    Stricter than the read path: keys without an effect (those of the
    removed trait vocabulary, or unknown ones) are rejected, so a write
    never leaves one behind.

    :raises KitValidationError: If the manifest is invalid.
    """
    try:
        manifest = kits_mod._validate_manifest(applicability, name)
    except ValueError as exc:
        raise KitValidationError(str(exc)) from exc
    if manifest.ignored_keys:
        raise KitValidationError(
            f"Manifest for kit {name!r} has keys with no effect: "
            f"{', '.join(manifest.ignored_keys)}; allowed keys are "
            f"{', '.join(sorted(kits_mod.MANIFEST_KEYS))}"
        )


def get_changelog(name: str, root: Path | None = None) -> str:
    """
    Return a kit's raw ``CHANGELOG.md`` text (empty if none on disk).

    :param name: Kit name.
    :param root: When given, read from this root only.
    :returns: Changelog text, or ``""`` if the file is absent.
    :raises KitNotFoundError: If the kit does not exist.
    """
    root, name = _kit_place(name, root)
    path = writes.resolve_within(root, name, "CHANGELOG.md")
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def get_section(
    name: str, version: str, section_id: str, root: Path | None = None
) -> dict[str, Any]:
    """
    Return one section's metadata and body.

    :param name: Kit name.
    :param version: Version label.
    :param section_id: Section id (the file stem).
    :param root: When given, read from this root only (no merging).
    :returns: ``{id, title, gloss, always_load, binding, body}``.
    :raises KitNotFoundError / KitVersionNotFoundError: If unresolved.
    :raises KitSectionNotFoundError: If the section id is unknown.
    """
    outline = kits_mod.read_kit_outline(
        name, version, root=root, subject=browsing_view()
    )
    meta = next((s for s in outline["sections"] if s["id"] == section_id), None)
    body = kits_mod.read_kit(
        name, version, sections=[section_id], root=root, subject=browsing_view()
    )
    return {
        "id": section_id,
        "title": meta["title"] if meta else section_id,
        "gloss": meta["gloss"] if meta else "",
        "always_load": bool(meta["always_load"]) if meta else False,
        "binding": bool(meta["binding"]) if meta else False,
        "body": body,
    }


# ---------------------------------------------------------------------------
# Writes (validate-before-commit)
# ---------------------------------------------------------------------------


def create_kit(
    name: str,
    applicability: dict[str, Any],
    summary: str,
    sections: list[SectionInput],
    *,
    root: Path,
    changelog: str | None = None,
    version: str = "v1",
) -> dict[str, Any]:
    """
    Create a new kit with an initial version.

    Validates the applicability manifest and the proposed instruction
    index before committing; on success the whole kit directory appears
    atomically.

    :param name: New kit name.
    :param applicability: ``applicability.json`` content; ``{}`` writes no
        file.
    :param summary: Initial version summary (``index.toml`` summary), the
        kit's description for selection.
    :param sections: Initial sections (at least one required).
    :param changelog: Optional initial ``CHANGELOG.md`` text.
    :param version: Initial version label (default ``"v1"``).
    :param root: The layer root to write.
    :returns: Kit detail (see :func:`get_kit_detail`).
    :raises KitConflictError: If the kit already exists.
    :raises KitValidationError: If the manifest or index is invalid.
    """
    writes.validate_kit_name(name)
    writes.validate_version(version)
    kit_dir = writes.resolve_within(root, name)
    if kit_dir.exists():
        raise KitConflictError(f"Kit already exists: {name!r}")
    if not sections:
        raise KitValidationError(
            f"Kit {name!r} must define at least one section"
        )
    _validate_new_manifest(applicability, name)

    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staging = Path(tmp) / name
        _populate_instructions(
            staging / version / "instructions", summary, sections
        )
        if applicability:
            writes.atomic_write_text(
                staging / "applicability.json",
                json.dumps(applicability, indent=2) + "\n",
            )
        default_changelog = (
            f"# Changelog\n\n## {version}.0.0\n\nInitial release.\n"
        )
        writes.atomic_write_text(
            staging / "CHANGELOG.md", changelog or default_changelog
        )
        _validate_instructions(staging / version / "instructions", name, root)
        writes.replace_dir(staging, kit_dir)
    return get_kit_detail(name, root=root)


def delete_kit(name: str, root: Path) -> None:
    """
    Delete a kit and all its versions. Idempotent.

    :param name: Kit name (no error if it does not exist).
    :param root: The layer root to write.
    """
    writes.validate_kit_name(name)
    kit_dir = writes.resolve_within(root, name)
    writes.remove_path(kit_dir)


def replace_applicability(
    name: str, applicability: dict[str, Any], root: Path
) -> dict[str, Any]:
    """
    Replace a kit's ``applicability.json`` (idempotent PUT).

    :param name: Kit name (must already exist in the target root).
    :param applicability: New manifest content; ``{}`` removes the file.
    :param root: The layer root to write.
    :returns: The stored manifest.
    :raises KitNotFoundError: If the kit does not exist in the target root.
    :raises KitValidationError: If the manifest is invalid.
    """
    _require_kit(name, root=root)
    _validate_new_manifest(applicability, name)
    manifest_file = writes.resolve_within(root, name, "applicability.json")
    if applicability:
        writes.atomic_write_text(
            manifest_file, json.dumps(applicability, indent=2) + "\n"
        )
    else:
        writes.remove_path(manifest_file)
    return get_applicability(name, root=root)


def create_version(
    name: str,
    version: str,
    summary: str,
    sections: list[SectionInput],
    root: Path,
) -> list[str]:
    """
    Add a new major version to an existing kit.

    :param name: Kit name (must exist in the target root).
    :param version: New version label, e.g. ``"v2"``.
    :param summary: Version summary.
    :param sections: Sections for the new version (at least one).
    :param root: The layer root to write.
    :returns: Updated version list.
    :raises KitNotFoundError: If the kit does not exist.
    :raises KitConflictError: If the version already exists.
    :raises KitValidationError: If the proposed index is invalid.
    """
    _require_kit(name, root=root)
    writes.validate_version(version)
    if not sections:
        raise KitValidationError(
            f"Version {version!r} of kit {name!r} must define at least "
            f"one section"
        )
    version_dir = writes.resolve_within(root, name, version)
    if version_dir.exists():
        raise KitConflictError(
            f"Version {version!r} already exists for kit {name!r}"
        )
    kit_dir = writes.resolve_within(root, name)
    with tempfile.TemporaryDirectory(dir=kit_dir) as tmp:
        staging = Path(tmp) / "instructions"
        _populate_instructions(staging, summary, sections)
        _validate_instructions(staging, name, root)
        version_dir.mkdir(parents=True, exist_ok=True)
        writes.replace_dir(staging, version_dir / "instructions")
    return list_versions(name, root=root)


def delete_version(name: str, version: str, root: Path) -> list[str]:
    """
    Delete one major version of a kit. Idempotent.

    :param name: Kit name (must exist).
    :param version: Version label to remove (no error if absent).
    :param root: The layer root to write.
    :returns: Updated version list.
    :raises KitNotFoundError: If the kit does not exist.
    """
    _require_kit(name, root=root)
    writes.validate_version(version)
    version_dir = writes.resolve_within(root, name, version)
    writes.remove_path(version_dir)
    return list_versions(name, root=root)


def _rewrite_instructions(
    name: str,
    version: str,
    transform: Callable[[Path], None],
    root: Path,
) -> None:
    """
    Apply *transform* to a staged copy of a version's instructions.

    Copies the live ``instructions/`` directory into a staging area,
    lets *transform* mutate it, validates the result, then atomically
    swaps it into place. The live directory is never partially modified.

    :param name: Kit name.
    :param version: Version label.
    :param transform: Callable receiving the staging ``Path`` to mutate.
    :param root: The layer root to write.
    :raises KitNotFoundError / KitVersionNotFoundError: If unresolved.
    :raises KitValidationError: If the transformed index is invalid.
    """
    _, index_path = kits_mod._resolve_kit_version(name, version, root=root)
    instr_dir = index_path.parent
    with tempfile.TemporaryDirectory(dir=instr_dir.parent) as tmp:
        staging = Path(tmp) / "instructions"
        shutil.copytree(instr_dir, staging)
        transform(staging)
        _validate_instructions(staging, name, root)
        writes.replace_dir(staging, instr_dir)


def _read_index_sections(
    instr_dir: Path, name: str
) -> tuple[str, list[dict[str, Any]], tuple[str, ...]]:
    """
    Return ``(summary, sections, domains)`` parsed from a staged index.toml.

    :param instr_dir: The staged ``instructions/`` directory.
    :param name: Kit name (for error messages).
    :raises KitValidationError: If the index cannot be parsed or its
        ``domains`` is malformed, so a rewrite never drops or silently
        repairs the tags.
    """
    try:
        raw = parse_toml(read_text(instr_dir / "index.toml"))
        summary = str(raw.get("summary", ""))
        sections = [dict(s) for s in raw.get("sections", [])]
        domains = coerce_domain_ids(raw.get("domains", []), kit_name=name)
    except (ValueError, TypeError) as exc:
        raise KitValidationError(
            f"Index for kit {name!r}: {clipped(str(exc))}"
        ) from exc
    return summary, sections, domains


def put_section(
    name: str,
    version: str,
    section_id: str,
    title: str,
    gloss: str,
    always_load: bool,
    body: str,
    root: Path,
) -> dict[str, Any]:
    """
    Create or replace a section (idempotent PUT).

    The section file is ``<section_id>.md``. When the id already exists
    its metadata and body are updated in place (document order
    preserved); otherwise it is appended.

    :param name: Kit name.
    :param version: Version label.
    :param section_id: Section id (file stem).
    :param title: Section title.
    :param gloss: One-line outline summary.
    :param always_load: Always-load flag.
    :param body: Markdown body.
    :param root: The layer root to write.
    :returns: The stored section (see :func:`get_section`).
    :raises KitNotFoundError / KitVersionNotFoundError: If unresolved.
    :raises KitLayerReadonlyError: If the target layer is readonly.
    :raises KitValidationError: If the result is invalid.
    """
    file = f"{section_id}.md"
    try:
        writes.validate_section_file(file)
    except ValueError as exc:
        raise KitValidationError(str(exc)) from exc

    def _transform(staging: Path) -> None:
        writes.atomic_write_text(staging / file, body)
        summary, sections, domains = _read_index_sections(staging, name)
        entry = {
            "file": file,
            "title": title,
            "gloss": gloss,
            "always_load": always_load,
        }
        for existing in sections:
            if existing.get("file") == file:
                existing.update(entry)
                break
        else:
            sections.append(entry)
        writes.atomic_write_text(
            staging / "index.toml",
            _render_index_toml(summary, sections, domains),
        )

    _rewrite_instructions(name, version, _transform, root=root)
    return get_section(name, version, section_id, root=root)


def delete_section(
    name: str, version: str, section_id: str, root: Path
) -> list[str]:
    """
    Delete a section from a version. Idempotent for an absent section.

    :param name: Kit name.
    :param version: Version label.
    :param section_id: Section id to remove.
    :param root: The layer root to write.
    :returns: Remaining section ids in document order.
    :raises KitNotFoundError / KitVersionNotFoundError: If unresolved.
    :raises KitLayerReadonlyError: If the target layer is readonly.
    :raises KitValidationError: If removal would empty the index.
    """
    file = f"{section_id}.md"

    def _transform(staging: Path) -> None:
        summary, sections, domains = _read_index_sections(staging, name)
        remaining = [s for s in sections if s.get("file") != file]
        if len(remaining) == len(sections):
            return  # absent: no-op
        writes.remove_path(staging / file)
        writes.atomic_write_text(
            staging / "index.toml",
            _render_index_toml(summary, remaining, domains),
        )

    _rewrite_instructions(name, version, _transform, root=root)
    outline = kits_mod.read_kit_outline(
        name, version, root=root, subject=shared_view()
    )
    return [s["id"] for s in outline["sections"]]
