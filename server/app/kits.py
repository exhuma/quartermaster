"""
Kit discovery and content access.

Kits are versioned: major versions live in subfolders
``kits/<name>/v<N>/``.  Each version folder must contain an
``instructions/`` directory holding an ``index.toml`` manifest plus one
Markdown file per logical section.  A ``CHANGELOG.md`` at
``kits/<name>/CHANGELOG.md`` tracks all version history and is used
to summarise changes between versions.

Which kits exist for a caller, and which kit an address (``name`` or
``team/name``) means, is decided in :mod:`app.visibility`; every function
here that takes a ``subject`` reads through :func:`visible_catalog`.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, NamedTuple

from app.catalog.errors import (
    CatalogConflictError,
    CatalogLayerNotFoundError,
    CatalogLayerReadonlyError,
    CatalogNotFoundError,
    CatalogValidationError,
    CatalogVersionNotFoundError,
)
from app.catalog.layering import (
    CTX_SUBJECT,
    private_layer,
)
from app.catalog_files import (
    UnreadableFileError,
    clipped,
    is_text,
    parse_json,
    parse_toml,
    read_text,
)
from app.config import (
    KitLayerConfig,
    PinProfile,
    UnpinnedPolicy,
    get_settings,
)
from app.domain_ids import coerce_domain_ids
from app.identity import current_claims
from app.kit_files import kit_files
from app.private_kits import owned_private_roots
from app.visibility import (
    KitSource,
    Offer,
    VisibleCatalog,
    VisibleKit,
    as_caller,
    shared_view,
)

logger = logging.getLogger(__name__)


class KitNotFoundError(CatalogNotFoundError):
    """
    Raised when a requested kit name does not match any known kit.

    :param name: The kit name that was requested.
    """

    def __init__(self, name: str) -> None:
        """
        Initialise the error with the missing kit name.

        :param name: Requested kit name.
        """
        super().__init__(f"Kit not found: {name!r}")
        self.name = name


class KitVersionNotFoundError(CatalogVersionNotFoundError):
    """
    Raised when a requested version does not exist for a kit.

    :param name: The kit name.
    :param version: The requested version string, e.g. ``"v1"``.
    """

    def __init__(self, name: str, version: str) -> None:
        """
        Initialise the error with the kit name and missing version.

        :param name: Kit name.
        :param version: Requested version string.
        """
        super().__init__(f"Version {version!r} not found for kit {name!r}")
        self.name = name
        self.version = version


class KitSectionNotFoundError(CatalogNotFoundError):
    """
    Raised when a requested section id does not exist in a kit index.

    :param name: The kit name.
    :param unknown: The section ids that could not be resolved.
    :param valid: The valid section ids available for the kit.
    """

    def __init__(self, name: str, unknown: list[str], valid: list[str]) -> None:
        """
        Initialise the error with the kit name and section ids.

        :param name: Kit name.
        :param unknown: Section ids that were requested but not found.
        :param valid: Section ids that are available for the kit.
        """
        super().__init__(
            f"Unknown section(s) {unknown!r} for kit {name!r}; "
            f"valid sections: {valid!r}"
        )
        self.name = name
        self.unknown = unknown
        self.valid = valid


class KitConflictError(CatalogConflictError):
    """
    Raised when a write would collide with existing content.

    For example: creating a kit whose directory already exists, or
    creating a version that is already present.

    :param message: Human-readable description of the collision.
    """

    def __init__(self, message: str) -> None:
        """
        Initialise the error with a description.

        :param message: Description of the collision.
        """
        super().__init__(message)


class KitValidationError(CatalogValidationError):
    """
    Raised when a proposed write would produce invalid kit content.

    The write is rejected before any bytes are committed, so the
    on-disk catalog is never left in a state that fails to load.

    :param message: Human-readable validation failure description.
    """

    def __init__(self, message: str) -> None:
        """
        Initialise the error with a description.

        :param message: Validation failure description.
        """
        super().__init__(message)


class BrokenKitError(ValueError):
    """
    Raised when the files of a stored kit cannot be loaded.

    The message says what is wrong, for those who can repair the kit. A kit
    another team offers never raises it: a major that cannot be loaded in
    full does not exist for the other teams (:mod:`app.visibility`).
    """


class KitLayerNotFoundError(CatalogLayerNotFoundError):
    """
    Raised when a requested layer identifier is not configured.

    :param layer_name: The layer name that was requested.
    """

    def __init__(self, layer_name: str) -> None:
        super().__init__(f"Kit layer not found: {layer_name!r}")
        self.layer_name = layer_name


class TeamNotFoundError(CatalogNotFoundError):
    """
    Raised when there is no team of that id for the caller to see.

    The answer is the same for a team that does not exist and for one the
    caller is not in.

    :param team_id: The requested team id.
    """

    def __init__(self, team_id: str) -> None:
        super().__init__(f"Team not found: {team_id!r}")
        self.team_id = team_id


class CatalogRulesWriteError(Exception):
    """
    Raised when ``catalog.toml`` could not be changed for a reason of the
    server's own.

    The message is fixed on purpose: the cause is logged, and callers must
    not learn about the server's internals.
    """

    def __init__(self) -> None:
        super().__init__(
            "The rules of this catalog could not be changed. Nothing was "
            "written. Ask the operator to look at the server log."
        )


class KitLayerReadonlyError(CatalogLayerReadonlyError):
    """
    Raised when a write is attempted on a read-only layer.

    :param layer_name: The layer name that is read-only.
    """

    def __init__(self, layer_name: str) -> None:
        super().__init__(f"Kit layer {layer_name!r} is read-only")
        self.layer_name = layer_name


@dataclass(frozen=True)
class KitInfo:
    """
    Lightweight metadata for a single instruction kit.

    :param name: The kit's address for this caller: its directory name, or
        ``team/name`` when another kit holds that bare name.
    :param description: ``summary`` from the latest version's
        ``instructions/index.toml``, used as a brief summary.
    :param versions: Sorted list of available major version strings,
        e.g. ``["v1", "v2"]``, from oldest to newest.
    :param latest_version: The highest available major version string.
    :param source_layer: Name of the layer that owns this kit.
    :param broken: True when the latest major cannot be loaded: its
        ``instructions/index.toml`` or the kit's ``applicability.json`` is
        malformed, or a section file is missing or no UTF-8. A broken kit is
        still listed (so it can be surfaced and fixed) but is excluded from
        selection/serving.
    :param error: Human-readable reason the kit is broken, or ``None``.
    :param foreign: Whether the kit belongs to a team the caller is not in.
    """

    name: str
    description: str
    versions: list[str]
    latest_version: str
    source_layer: str | None = None
    broken: bool = False
    error: str | None = None
    foreign: bool = False


@dataclass(frozen=True)
class KitSection:
    """
    A single section of a kit's instructions.

    :param id: Stable identifier (the section file's stem), used to
        request the section via :func:`read_kit`.
    :param file: Section file basename within the ``instructions/``
        directory, e.g. ``"invariant.md"``.
    :param title: Human-readable section title.
    :param gloss: One-line summary shown in the outline.
    :param always_load: Whether this section holds core invariants that
        an agent should always pull into context.
    :param binding: When ``true``, this section cannot be overridden by
        a higher-priority overlay layer.  A binding section in a
        lower-priority (base) layer is always contributed to the merged
        kit, even when an overlay kit shadows the same kit name.
        Relevant only in multi-root layered setups; has no effect in
        single-root deployments.
    """

    id: str
    file: str
    title: str
    gloss: str
    always_load: bool
    binding: bool = False


@dataclass(frozen=True)
class KitIndex:
    """
    Parsed ``instructions/index.toml`` manifest for one kit version.

    :param summary: Brief kit description.
    :param sections: Ordered sections; document order is list order.
    :param domains: Ids of the domains the major is made for (see
        :mod:`app.domains`), in index order; empty for a kit that fits
        every domain.
    """

    summary: str
    sections: list[KitSection]
    domains: tuple[str, ...] = ()


@dataclass(frozen=True)
class KitApplicability:
    """
    A kit's optional ``applicability.json``: how it takes part in selection
    beyond its description.

    :param requires_tools: Opaque IDs of the tools an agent needs to act on
        this kit (for example ``mail.send`` or ``<server>/<tool>``), in
        manifest order. The consuming platform maps them to its own tool
        registry; Quartermaster never interprets them.
    :param ignored_keys: Keys of the file that have no effect, sorted (the
        keys of the removed trait vocabulary, or unknown ones). Reported as
        a catalog warning.
    """

    requires_tools: list[str] = field(default_factory=list)
    ignored_keys: tuple[str, ...] = ()


#: The keys ``applicability.json`` understands.
MANIFEST_KEYS = frozenset({"requires_tools"})

#: Where the catalog warning about ignored manifest keys points authors.
IGNORED_KEYS_HINT = (
    "remove them: kits are selected by their descriptions (see 'Upgrading', "
    "kit catalog: remove the trait keys)"
)

#: Added to the hint when ``always_select`` is among the ignored keys.
ALWAYS_SELECT_HINT = (
    "'always_select' is replaced by 'mandatory' in the layer's catalog.toml"
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _version_key(v: str) -> int:
    """
    Return the numeric part of a major-version string for sorting.

    E.g. ``"v3"`` → ``3``.  Non-matching strings return ``0``.

    :param v: Version string, expected to match ``v<N>``.
    :returns: Integer sort key.
    """
    m = re.fullmatch(r"v(\d+)", v)
    return int(m.group(1)) if m else 0


def _manifest_path(root: Path, kit_name: str) -> Path:
    """
    Return the expected manifest path for a kit.

    :param root: Kits root path.
    :param kit_name: Kit directory name.
    :returns: Path to ``applicability.json``.
    """
    return root / kit_name / "applicability.json"


def _load_manifest(root: Path, kit_name: str) -> KitApplicability:
    """
    Load and validate a kit's optional applicability manifest.

    :param root: Kits root path.
    :param kit_name: Kit directory name.
    :returns: The parsed manifest; the defaults when the file is absent.
    :raises BrokenKitError: If the manifest is malformed.
    """
    raw = read_manifest(root, kit_name)
    try:
        return _validate_manifest(raw, kit_name)
    except ValueError as exc:
        raise BrokenKitError(clipped(str(exc))) from exc


def read_manifest(root: Path, kit_name: str) -> Any:
    """
    Return a kit's ``applicability.json`` as stored, not validated.

    :param root: Kits root path.
    :param kit_name: Kit directory name.
    :returns: The parsed file; ``{}`` when it is absent.
    :raises BrokenKitError: If the file cannot be parsed.
    """
    manifest_file = _manifest_path(root, kit_name)
    if not manifest_file.exists():
        return {}
    try:
        return parse_json(read_text(manifest_file))
    except UnreadableFileError as exc:
        raise BrokenKitError(f"Manifest for kit {kit_name!r} {exc}") from exc


_TOOL_ID_PATTERN = re.compile(r"[A-Za-z0-9._:/-]+")
_MAX_TOOL_ID_LENGTH = 200


def _coerce_tool_ids(raw: Any, *, kit_name: str) -> list[str]:
    """
    Validate the optional ``requires_tools`` manifest field.

    Tool IDs are opaque and case-sensitive, so they are neither lowercased
    nor silently de-duplicated.

    :param raw: Raw field value.
    :param kit_name: Kit directory name (for error messages).
    :returns: The tool IDs in manifest order.
    :raises ValueError: If the field is not a list of unique, well-formed
        strings.
    """
    prefix = f"Manifest field 'requires_tools' for kit {kit_name!r}"
    if not isinstance(raw, list) or not all(isinstance(v, str) for v in raw):
        raise ValueError(f"{prefix} must be a list of strings")
    seen: set[str] = set()
    for tool_id in raw:
        if not tool_id or tool_id != tool_id.strip():
            raise ValueError(
                f"{prefix} has an empty entry or one with surrounding "
                f"whitespace: {tool_id!r}"
            )
        if len(tool_id) > _MAX_TOOL_ID_LENGTH:
            raise ValueError(
                f"{prefix} has an entry longer than "
                f"{_MAX_TOOL_ID_LENGTH} characters: {tool_id[:40]!r}..."
            )
        if not _TOOL_ID_PATTERN.fullmatch(tool_id):
            raise ValueError(
                f"{prefix} has an invalid entry {tool_id!r}: allowed "
                f"characters are letters, digits and . _ - / :"
            )
        if tool_id in seen:
            raise ValueError(f"{prefix} lists {tool_id!r} more than once")
        seen.add(tool_id)
    return list(raw)


def _validate_manifest(raw: Any, kit_name: str) -> KitApplicability:
    """
    Validate and normalize an in-memory applicability manifest.

    Keys other than :data:`MANIFEST_KEYS` do not fail validation (a catalog
    written for the trait vocabulary still loads); they are returned as
    ``ignored_keys``. The write path rejects them separately.

    :param raw: Parsed manifest object (e.g. from ``json.loads`` or a
        request body).
    :param kit_name: Kit directory name (for error messages).
    :returns: Parsed and normalized applicability metadata.
    :raises ValueError: If the manifest schema is invalid.
    """
    if not isinstance(raw, dict):
        raise ValueError(f"Manifest for kit {kit_name!r} must be a JSON object")

    return KitApplicability(
        requires_tools=_coerce_tool_ids(
            raw.get("requires_tools", []), kit_name=kit_name
        ),
        ignored_keys=tuple(sorted(set(raw) - MANIFEST_KEYS)),
    )


def _load_kit_index(index_path: Path, kit_name: str) -> KitIndex:
    """
    Load and validate a kit's ``instructions/index.toml`` manifest.

    :param index_path: Path to the ``index.toml`` file.
    :param kit_name: Kit directory name (for error messages).
    :returns: Parsed index with an ordered section list.
    :raises BrokenKitError: If the manifest is malformed or a referenced
        section file is missing or no UTF-8.
    """
    try:
        return _parse_kit_index(index_path, kit_name)
    except UnreadableFileError as exc:
        raise BrokenKitError(f"Index for kit {kit_name!r} {exc}") from exc
    except ValueError as exc:
        raise BrokenKitError(clipped(str(exc))) from exc
    except OSError as exc:
        raise BrokenKitError(
            f"Kit {kit_name!r} cannot be read: "
            f"{exc.strerror or 'input/output error'}"
        ) from exc


def _parse_kit_index(index_path: Path, kit_name: str) -> KitIndex:
    raw = parse_toml(read_text(index_path))
    summary = str(raw.get("summary", "")).strip()
    if not summary:
        raise ValueError(f"Index for kit {kit_name!r} has empty summary")

    raw_sections = raw.get("sections")
    if not isinstance(raw_sections, list) or not raw_sections:
        raise ValueError(
            f"Index for kit {kit_name!r} must define a non-empty "
            f"'sections' array"
        )

    instr_dir = index_path.parent
    sections: list[KitSection] = []
    seen_ids: set[str] = set()
    for pos, entry in enumerate(raw_sections):
        if not isinstance(entry, dict):
            raise ValueError(
                f"Index for kit {kit_name!r}: section #{pos} must be a table"
            )
        file = str(entry.get("file", "")).strip()
        if not file or "/" in file or "\\" in file:
            raise ValueError(
                f"Index for kit {kit_name!r}: section #{pos} has an "
                f"invalid 'file': {file!r}"
            )
        if not (instr_dir / file).is_file():
            raise ValueError(
                f"Index for kit {kit_name!r}: section file {file!r} "
                f"does not exist"
            )
        if not is_text(instr_dir / file):
            raise ValueError(
                f"Index for kit {kit_name!r}: section file {file!r} "
                f"is not UTF-8 text"
            )
        title = str(entry.get("title", "")).strip()
        if not title:
            raise ValueError(
                f"Index for kit {kit_name!r}: section {file!r} has an "
                f"empty 'title'"
            )
        always_load = entry.get("always_load", False)
        if not isinstance(always_load, bool):
            raise ValueError(
                f"Index for kit {kit_name!r}: section {file!r} field "
                f"'always_load' must be a boolean"
            )
        binding = entry.get("binding", False)
        if not isinstance(binding, bool):
            raise ValueError(
                f"Index for kit {kit_name!r}: section {file!r} field "
                f"'binding' must be a boolean"
            )
        section_id = Path(file).stem
        if section_id in seen_ids:
            raise ValueError(
                f"Index for kit {kit_name!r}: duplicate section id "
                f"{section_id!r}"
            )
        seen_ids.add(section_id)
        sections.append(
            KitSection(
                id=section_id,
                file=file,
                title=title,
                gloss=str(entry.get("gloss", "")).strip(),
                always_load=always_load,
                binding=binding,
            )
        )

    return KitIndex(
        summary=summary,
        sections=sections,
        domains=coerce_domain_ids(raw.get("domains", []), kit_name=kit_name),
    )


def _kit_version_paths(root: Path) -> dict[str, dict[str, Path]]:
    """
    Scan *root* for versioned kit instruction manifests.

    A kit is any subdirectory at the root level that contains a path
    matching ``<name>/v<N>/instructions/index.toml`` where ``N`` is a
    positive integer.

    :param root: Repository kits root directory to scan.
    :returns: Mapping of kit name → ``{version_string: index_path}``,
        with versions sorted in ascending numeric order.
    """
    names = sorted(
        # p = <root>/<kit-name>/v<N>/instructions/index.toml
        {p.parents[2].name for p in root.glob("*/v*/instructions/index.toml")}
    )
    found = {name: _kit_versions(root, name) for name in names}
    return {name: versions for name, versions in found.items() if versions}


def _kit_versions(root: Path, name: str) -> dict[str, Path]:
    """
    Return the majors one layer holds of one kit.

    :param root: The layer root.
    :param name: Kit directory name.
    :returns: ``{version_string: index_path}``, oldest first; empty when the
        layer does not hold the kit.
    """
    found = {
        p.parents[1].name: p
        for p in (root / name).glob("v*/instructions/index.toml")
        if re.fullmatch(r"v\d+", p.parents[1].name)
    }
    return {v: found[v] for v in sorted(found, key=_version_key)}


def _root_of(index_path: Path) -> Path:
    """Return the layer root a major's index lies in."""
    # <root>/<kit-name>/v<N>/instructions/index.toml
    return index_path.parents[3]


def _major_tags(index_path: Path, kit_name: str) -> tuple[str, ...] | None:
    """Return the domain tags of a kit major, ``None`` when it, or the kit's
    manifest, cannot be loaded."""
    try:
        index = _load_kit_index(index_path, kit_name)
        _load_manifest(_root_of(index_path), kit_name)
    except BrokenKitError:
        return None
    return index.domains


def _get_effective_layers(settings: Any) -> list[KitLayerConfig]:
    """
    Return effective layers from a Settings-like object.

    Handles both the real :class:`~app.config.Settings` (which has
    ``effective_layers``) and the minimal mocks used in tests (which
    only have ``kits_root``).

    :param settings: Any object that has ``effective_layers`` or
        ``kits_root``.
    :returns: Non-empty list of :class:`KitLayerConfig`.
    """
    if hasattr(settings, "effective_layers"):
        return settings.effective_layers
    root = getattr(settings, "kits_root", None)
    if root is not None:
        return [KitLayerConfig(name="default", path=Path(root), readonly=False)]
    raise ValueError("Settings object has no kit root configured")


_KIT_SOURCE = KitSource(_kit_version_paths, _kit_versions, _major_tags)


def visible_catalog(subject: Any = CTX_SUBJECT) -> VisibleCatalog:
    """
    Return what a caller sees of the kit layers.

    :param subject: Whose view: ``CTX_SUBJECT`` (the request's caller), a
        :class:`~app.visibility.Caller`, a subject, ``None`` for the
        company-wide kits only (see :func:`app.visibility.as_caller`), or a
        catalog built earlier in the same operation, returned as it is. The
        ``subject`` of every function in this module takes the same.
    """
    if isinstance(subject, VisibleCatalog):
        return subject
    caller = as_caller(subject)
    return VisibleCatalog(
        caller,
        _get_effective_layers(get_settings()),
        [private_layer(root) for root in owned_private_roots(caller.subject)],
        _KIT_SOURCE,
    )


def audience_catalog(root: Path) -> VisibleCatalog:
    """
    Return the catalog of those a kit written into *root* is meant for.

    :param root: A configured layer's root, or an owner's private root.
    :returns: The company-wide kits, plus a team's catalog when *root* is
        its layer, or the private overlay at *root* with the teams of the
        request's caller.
    """
    catalog = visible_catalog(shared_view())
    target = root.resolve()
    layer = next(
        (x for x in catalog.configured if x.path.resolve() == target), None
    )
    if layer is not None:
        return catalog.for_audience_of(layer)
    return VisibleCatalog(
        catalog.caller, catalog.configured, [private_layer(root)], _KIT_SOURCE
    )


def find_kit(name: str, subject: Any = CTX_SUBJECT) -> VisibleKit:
    """
    Return the kit at an address.

    :param name: ``name`` or ``team/name``.
    :param subject: Whose view (see :func:`visible_catalog`).
    :raises KitNotFoundError: If the caller sees no kit there. The error is
        the same whether the kit is hidden or does not exist.
    """
    kit = visible_catalog(subject).find(name)
    if kit is None:
        logger.debug("kit %r not found", name)
        raise KitNotFoundError(name)
    return kit


@dataclass(frozen=True)
class _MergedKit:
    """
    One major of a kit as it is served.

    :param version: The major.
    :param index: The owning layer's index.
    :param sections: The sections with the directory each is read from: the
        ``binding`` ones of lower layers first, then the kit's own.
    :param files: The files beside the sections (see :mod:`app.kit_files`),
        by path. A lower layer's come with its ``binding`` sections, whose
        text may name them, and win over the kit's own.
    """

    version: str
    index: KitIndex
    sections: list[tuple[KitSection, Path]]
    files: dict[str, Path]


def _merged_kit(kit: VisibleKit, version: str | None, asked: str) -> _MergedKit:
    """
    Read one major of *kit* with the ``binding`` sections of lower layers.

    :param kit: The kit.
    :param version: The major; ``None`` for the latest the caller is served.
    :param asked: The address the caller used, for the error.
    :raises KitVersionNotFoundError: If the kit has no such major.
    """
    resolved = version or kit.latest
    if resolved not in kit.versions:
        raise KitVersionNotFoundError(asked, resolved)
    merged: list[tuple[KitSection, Path]] = []
    files: dict[str, Path] = {}
    for layer in kit.stack[:-1]:
        lower = _kit_versions(layer.path, kit.name).get(resolved)
        if lower is not None:
            index = _load_kit_index(lower, kit.name)
            binding = [(s, lower.parent) for s in index.sections if s.binding]
            merged += binding
            if binding:
                files = kit_files(lower.parents[1]) | files
    binding_ids = {s.id for s, _ in merged}
    own = kit.versions[resolved]
    index = _load_kit_index(own, kit.name)
    merged += [
        (s, own.parent) for s in index.sections if s.id not in binding_ids
    ]
    files = kit_files(own.parents[1]) | files
    return _MergedKit(resolved, index, merged, files)


def _layer_kit(root: Path, name: str, version: str | None) -> _MergedKit:
    """Read one major of a kit from exactly the layer at *root*, without
    ``binding`` sections of other layers."""
    resolved, path = _resolve_kit_version(name, version, root=root)
    index = _load_kit_index(path, name)
    return _MergedKit(
        resolved,
        index,
        [(s, path.parent) for s in index.sections],
        kit_files(path.parents[1]),
    )


def _parse_version_tuple(v: str) -> tuple[int, ...]:
    """
    Parse a version label into a comparable integer tuple.

    Accepts labels like ``"v1"``, ``"v1.2"``, ``"v1.2.3"``.

    :param v: Version string, optionally prefixed with ``"v"``.
    :returns: Tuple of integers, e.g. ``(1, 2, 3)``.
    """
    stripped = v.lstrip("v")
    parts = re.split(r"[.\-]", stripped)
    result: list[int] = []
    for part in parts:
        try:
            result.append(int(part))
        except ValueError:
            result.append(0)
    return tuple(result)


def _parse_changelog(content: str) -> dict[str, str]:
    """
    Parse a ``CHANGELOG.md`` into a mapping of version → section text.

    Version headings must match ``## v<version>`` (optionally followed
    by a title after the version), e.g.
    ``## v1.2.0 — Feature additions``.

    :param content: Full Markdown text of the changelog.
    :returns: Ordered mapping of version label (e.g. ``"v1.0.0"``)
        to the body text of that section, in document order.
    """
    result: dict[str, str] = {}
    current_version: str | None = None
    current_lines: list[str] = []
    for line in content.splitlines(keepends=True):
        # e.g. ## v1.2.0 or ## v2.0.0-rc1
        m = re.match(r"^## (v[\w.+-]+)", line)
        if m:
            if current_version is not None:
                result[current_version] = "".join(current_lines).strip()
            current_version = m.group(1)
            current_lines = []
        elif current_version is not None:
            current_lines.append(line)
    if current_version is not None:
        result[current_version] = "".join(current_lines).strip()
    return result


# Keywords that indicate an end-user-facing change (authentication,
# API shape, user flows, data model, etc.). Each entry is a deliberate whole
# word matched on word boundaries; ``user-facing`` is matched explicitly with
# a space-or-hyphen separator rather than a wildcard so it cannot match
# unrelated runs like "userXfacing".
_USER_FACING_RE = re.compile(
    r"\b("
    r"authentication|authorisation|authorization"
    r"|api|endpoint|endpoints|url|urls|route|routes"
    r"|password|passwords|token|tokens|session|sessions"
    r"|login|logout|signup|register"
    r"|breaking|interface"
    r"|schema|migration|migrations|database"
    r")\b"
    r"|\buser[ -]facing\b",
    re.IGNORECASE,
)


def _unknown_tools(applicability: KitApplicability) -> list[str]:
    """Return the kit's ``requires_tools`` missing from ``QM_KNOWN_TOOLS_FILE``.

    Empty when no known-tools file is configured (no check).
    """
    try:
        known = get_settings().known_tools
    except Exception:  # noqa: BLE001 - unconfigured env: no check
        return []
    if known is None:
        return []
    return [t for t in applicability.requires_tools if t not in known]


def _catalog_entries(
    *, strict: bool = False, subject: Any = CTX_SUBJECT
) -> tuple[list[tuple[KitInfo, KitApplicability]], list[dict[str, str]]]:
    """
    Return all kits with validated applicability metadata.

    A kit that cannot be loaded is skipped and recorded
    as a warning rather than aborting the whole catalog, so a single bad
    kit does not take down discovery for every other kit. A missing
    manifest means the defaults. Kits whose manifest holds keys with no
    effect share one warning (see :func:`_ignored_keys_warning`). In
    multi-root setups, the kit is loaded from its owning (highest-priority)
    layer.

    :param strict: When true, raise for the first broken kit instead of
        skipping it. Useful for CI/tests that want fail-fast validation.
    :returns: A tuple ``(entries, warnings)`` where ``entries`` is a list of
        ``(KitInfo, KitApplicability)`` tuples sorted by kit name, and
        ``warnings`` is a list of ``{"kit": name, "error": message}`` dicts.
    """
    entries: list[tuple[KitInfo, KitApplicability]] = []
    warnings: list[dict[str, str]] = []

    def warn(info: KitInfo, error: str) -> None:
        # What is wrong with another team's kit is that team's to know.
        if not info.foreign:
            warnings.append({"kit": info.name, "error": error})

    catalog = visible_catalog(subject)
    for kit in catalog.kits:
        info = kit_info(kit)
        # A broken kit cannot be served, so it must never be
        # offered to the selector/resolver — record it and skip.
        if info.broken:
            if strict:
                raise ValueError(
                    f"kit {info.name!r} cannot be loaded: {info.error}"
                )
            warn(info, info.error or "cannot be loaded")
            continue
        applicability = _load_manifest(kit.layer.path, kit.name)
        unknown = _unknown_tools(applicability)
        if unknown:
            logger.warning(
                "kit %r requires unknown tools: %s", info.name, unknown
            )
            warn(
                info,
                f"requires_tools names tools unknown to this deployment: "
                f"{', '.join(unknown)}",
            )
        entries.append((info, applicability))
    ignored = _ignored_keys_warning([e for e in entries if not e[0].foreign])
    if ignored is not None:
        warnings.append(ignored)
    return entries, warnings


# Kits whose ignored manifest keys were already logged (once per process).
_logged_ignored: set[tuple[str, tuple[str, ...]]] = set()
_IGNORED_KITS_NAMED = 5


def _ignored_keys_warning(
    entries: list[tuple[KitInfo, KitApplicability]],
) -> dict[str, str] | None:
    """
    Return one warning for every kit whose manifest has keys with no effect.

    A catalog written for the removed trait vocabulary has them in every
    manifest; one bounded warning keeps each ``resolve_kits`` response
    small. Each kit is logged once per process with its own keys.

    :param entries: The loaded catalog entries.
    :returns: ``{"kit": "*", "error": …}`` naming up to five kits and the
        union of their ignored keys, or ``None`` when there are none.
    """
    affected = [(i.name, a.ignored_keys) for i, a in entries if a.ignored_keys]
    if not affected:
        return None
    for name, keys in affected:
        if (name, keys) not in _logged_ignored:
            _logged_ignored.add((name, keys))
            logger.warning(
                "kit %r: applicability.json keys have no effect: %s",
                name,
                ", ".join(keys),
            )
    names = [name for name, _ in affected]
    union = sorted({k for _, ks in affected for k in ks})
    return {
        "kit": "*",
        "error": f"applicability.json of {len(names)} kit(s) "
        f"({bounded_names(names)}) has keys with no effect: "
        f"{', '.join(union)}; {IGNORED_KEYS_HINT}"
        + (f"; {ALWAYS_SELECT_HINT}" if "always_select" in union else ""),
    }


def bounded_names(names: list[str]) -> str:
    """
    Join the first five *names*, then say how many more there are.

    Keeps a catalog warning that names kits small, however many it covers.

    :param names: The names, in the order to show them.
    :returns: E.g. ``"a, b, c, d, e and 2 more"``.
    """
    shown = ", ".join(names[:_IGNORED_KITS_NAMED])
    if len(names) > _IGNORED_KITS_NAMED:
        shown += f" and {len(names) - _IGNORED_KITS_NAMED} more"
    return shown


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def iter_catalog(
    subject: Any = None,
) -> list[tuple[KitInfo, KitApplicability]]:
    """
    Return all kits paired with their validated applicability metadata.

    Kits whose manifest is malformed are skipped (the same lenient behaviour
    as kit selection), so a single bad manifest never aborts discovery.

    :param subject: Whose view (see :func:`visible_catalog`). The metrics
        about the catalog as a whole count the company-wide kits
        (``None``).
    :returns: List of ``(KitInfo, KitApplicability)`` tuples sorted by
        kit name.
    """
    entries, _warnings = _catalog_entries(subject=subject)
    return entries


def list_all_kits(subject: Any = CTX_SUBJECT) -> list[KitInfo]:
    """
    Return metadata for every kit the caller sees, each listed once.

    :param subject: Whose view (see :func:`visible_catalog`).
    :returns: List of :class:`KitInfo` instances sorted alphabetically
        by kit name, each including available versions and the latest.
    """
    return [kit_info(kit) for kit in visible_catalog(subject).kits]


def kit_info(kit: VisibleKit) -> KitInfo:
    """
    Describe one kit by its latest major.

    A single malformed kit must not abort the whole catalog: it is flagged
    as broken (with the reason) and still lists its versions, which come
    from the path scan.
    """
    return _describe(
        kit.address, kit.name, kit.versions, kit.layer.name, kit.foreign
    )


def _describe(
    address: str,
    name: str,
    versions: Mapping[str, Path],
    layer: str,
    foreign: bool = False,
) -> KitInfo:
    latest = list(versions)[-1]
    info = KitInfo(
        name=address,
        description="",
        versions=list(versions),
        latest_version=latest,
        source_layer=layer,
        foreign=foreign,
    )
    try:
        index = _load_kit_index(versions[latest], name)
        _load_manifest(_root_of(versions[latest]), name)
    except BrokenKitError as exc:
        logger.warning("kit %r cannot be loaded: %s", address, exc)
        return replace(info, broken=True, error=str(exc))
    return replace(info, description=index.summary)


def offer_info(offer: Offer) -> KitInfo:
    """Describe the kit of an offer that has a major, like :func:`kit_info`."""
    return _describe(
        offer.address, offer.name, offer.versions, offer.layer.name
    )


def list_layer_kits(root: Path, layer: str) -> list[KitInfo]:
    """
    Return the kits one layer holds, as they are in the layer.

    :param root: The layer root.
    :param layer: The layer's name.
    :returns: A :class:`KitInfo` per kit, sorted by name; a kit with a
        broken index is listed as broken, like in :func:`list_all_kits`.
    """
    return [
        _describe(name, name, versions, layer)
        for name, versions in _kit_version_paths(root).items()
    ]


def _resolve_kit_version(
    name: str,
    version: str | None = None,
    root: Path | None = None,
    subject: Any = CTX_SUBJECT,
) -> tuple[str, Path]:
    """
    Resolve a kit name and optional version to its index path.

    :param name: Kit name as returned by :func:`list_all_kits`.
    :param version: Major version string, e.g. ``"v1"``.  Defaults to
        the latest available version when omitted.
    :param root: When given, resolve within this specific root only
        (used by layer-specific read/write operations).  When ``None``,
        use the merged catalog across all configured layers.
    :returns: Tuple of ``(resolved_version, index_toml_path)``.
    :raises KitNotFoundError: If no kit with *name* exists.
    :raises KitVersionNotFoundError: If *version* does not exist for
        the kit.
    """
    versions: Mapping[str, Path]
    if root is not None:
        versions = _kit_version_paths(root).get(name, {})
        if not versions:
            raise KitNotFoundError(name)
    else:
        versions = find_kit(name, subject).versions
    resolved = version or max(versions, key=_version_key)
    if resolved not in versions:
        logger.debug("resolve: version %r not found for kit %r", resolved, name)
        raise KitVersionNotFoundError(name, resolved)
    return resolved, versions[resolved]


def read_kit_outline(
    name: str,
    version: str | None = None,
    root: Path | None = None,
    subject: Any = CTX_SUBJECT,
) -> dict[str, Any]:
    """
    Return a cheap section map for a kit without loading section bodies.

    Read this before :func:`read_kit` to decide which sections the
    current task needs, then pull only those.

    In the default merged mode (``root=None``), binding sections from
    lower-priority base layers are included even when the kit is
    shadowed by a higher-priority overlay layer.

    :param name: Kit name as returned by :func:`list_all_kits`.
    :param version: Major version string; defaults to the latest.
    :param root: When given, return the outline for exactly this root
        (no binding-section merging). Used by layer-specific reads.
    :returns: ``{name, version, summary, domains, sections}`` where
        *domains* lists the major's domain tags as written (see
        :mod:`app.domains`) and each section is ``{id, title, gloss,
        always_load, binding, bytes}``.
    :raises KitNotFoundError: If no kit with *name* exists.
    :raises KitVersionNotFoundError: If *version* does not exist.
    """
    if root is not None:
        address, merged = name, _layer_kit(root, name, version)
    else:
        kit = find_kit(name, subject)
        address, merged = kit.address, _merged_kit(kit, version, name)
    return {
        "name": address,
        "version": merged.version,
        "summary": merged.index.summary,
        "domains": list(merged.index.domains),
        "sections": [
            {
                "id": s.id,
                "title": s.title,
                "gloss": s.gloss,
                "always_load": s.always_load,
                "binding": s.binding,
                "bytes": (directory / s.file).stat().st_size,
            }
            for s, directory in merged.sections
        ],
    }


def read_kit(
    name: str,
    version: str | None = None,
    sections: list[str] | None = None,
    root: Path | None = None,
    subject: Any = CTX_SUBJECT,
) -> str:
    """
    Return the content of a named instruction kit.

    In the default merged mode (``root=None``), binding sections from
    lower-priority base layers are included even when the kit is
    shadowed by a higher-priority overlay layer.

    :param name: Kit name as returned by :func:`list_all_kits`.
    :param version: Major version string, e.g. ``"v1"``.  Defaults to
        the latest available version when omitted.
    :param sections: Optional list of section ids (see
        :func:`read_kit_outline`).  When omitted, all sections are
        concatenated in document order — the complete instructions.
        When given, only those sections are returned, in document order.
    :param root: When given, read from exactly this root (no binding-
        section merging). Used by layer-specific reads.
    :returns: UTF-8 Markdown for the requested sections.
    :raises KitNotFoundError: If no kit with *name* exists.
    :raises KitVersionNotFoundError: If *version* does not exist.
    :raises KitSectionNotFoundError: If a requested section id is
        unknown for the kit.
    :raises BrokenKitError: If the kit cannot be loaded.
    """
    logger.debug(
        "read_kit: name=%r version=%r sections=%r root=%r",
        name,
        version,
        sections,
        root,
    )

    if root is not None:
        merged = _layer_kit(root, name, version)
    else:
        merged = _merged_kit(find_kit(name, subject), version, name)
    selected = merged.sections
    if sections is not None:
        valid = [s.id for s, _ in selected]
        unknown = [s for s in sections if s not in valid]
        if unknown:
            raise KitSectionNotFoundError(name, unknown, valid)
        selected = [(s, d) for s, d in selected if s.id in sections]
    bodies = [_section_body(d / s.file).strip("\n") for s, d in selected]
    return "\n\n".join(bodies) + "\n"


def read_kit_files(
    name: str, version: str | None = None, subject: Any = CTX_SUBJECT
) -> dict[str, bytes]:
    """
    Return the scripts and other files of a kit major, by path.

    :raises KitNotFoundError: If no kit with *name* exists.
    :raises KitVersionNotFoundError: If *version* does not exist.
    :raises BrokenKitError: If the kit cannot be loaded.
    """
    merged = _merged_kit(find_kit(name, subject), version, name)
    return {path: file.read_bytes() for path, file in merged.files.items()}


def _section_body(path: Path) -> str:
    """Return the text of a section file."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:  # changed since the check
        raise BrokenKitError(
            f"Section file {path.name!r} is unreadable"
        ) from exc


# Field weights for kit-level search matches: the name, then the summary.
_SEARCH_FIELD_WEIGHTS = {"name": 30, "summary": 20}
_SEARCH_SECTION_TITLE_WEIGHT = 12
_SEARCH_SECTION_GLOSS_WEIGHT = 6
_SEARCH_SECTION_BODY_WEIGHT = 1
_SEARCH_SNIPPET_RADIUS = 60
_SEARCH_MAX_SECTIONS_PER_KIT = 5
_SEARCH_MAX_MATCHED_FIELDS = 8


def _search_snippet(body: str, term: str) -> str | None:
    """Return a short excerpt of *body* around the first case-insensitive
    occurrence of *term*, or ``None`` if *term* is not present."""
    idx = body.lower().find(term)
    if idx == -1:
        return None
    start = max(0, idx - _SEARCH_SNIPPET_RADIUS)
    end = min(len(body), idx + len(term) + _SEARCH_SNIPPET_RADIUS)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(body) else ""
    return prefix + body[start:end].strip() + suffix


def search_catalog(
    query: str, limit: int = 20, subject: Any = CTX_SUBJECT
) -> dict[str, Any]:
    """
    Free-text search across kit names, summaries and instruction content.

    Complements description-based kit selection
    (:func:`app.retrieval.select_hybrid`) for literal-phrase lookups — e.g.
    finding which kit documents a specific config key,
    error message, or code pattern. Scans every visible kit's name,
    summary, and every section's title/gloss/body (latest version only;
    broken kits are skipped, same as kit selection).

    This reads every candidate kit's full section content on every call —
    there is no index or cache.

    :param query: Free-text search phrase. A blank/whitespace-only query
        returns no results.
    :param limit: Maximum number of matching kits to return.
    :param subject: Whose view (see :func:`visible_catalog`); the results
        match exactly what :func:`list_all_kits` shows the same caller.
    :returns: ``{"query": query, "results": [...]}``, each result being
        ``{name, version, score, summary, matched_fields, sections}``.
        ``sections`` is capped to the top-scoring matches per kit and
        ``matched_fields`` lists which kit fields matched (``name``,
        ``summary``), capped to a small number for brevity.
    """
    terms = [t for t in query.strip().lower().split() if t]
    if not terms:
        return {"query": query, "results": []}

    catalog = visible_catalog(subject)
    entries, _warnings = _catalog_entries(subject=catalog)
    results: list[dict[str, Any]] = []

    for info, _applicability in entries:
        score = 0.0
        matched_fields: list[str] = []

        def _match_scalar(field_name: str, value: str) -> None:
            # Scalar fields (name/summary) are free text, not short enum-like
            # tokens, so record just the field name — the full value would
            # make an unwieldy UI chip.
            nonlocal score
            lowered = value.lower()
            for term in terms:
                if term in lowered:
                    score += _SEARCH_FIELD_WEIGHTS[field_name]
                    matched_fields.append(field_name)
                    break

        _match_scalar("name", info.name)
        _match_scalar("summary", info.description)

        try:
            merged = _merged_kit(find_kit(info.name, catalog), None, info.name)
            bodies = [_section_body(d / s.file) for s, d in merged.sections]
        except BrokenKitError as exc:
            logger.warning("kit %r not searched: %s", info.name, exc)
            continue

        section_hits: list[dict[str, Any]] = []
        for (section, _dir), body in zip(merged.sections, bodies, strict=True):
            body_lower = body.lower()
            title_lower = section.title.lower()
            gloss_lower = section.gloss.lower()
            sec_score = 0.0
            snippet: str | None = None
            for term in terms:
                if term in title_lower:
                    sec_score += _SEARCH_SECTION_TITLE_WEIGHT
                if term in gloss_lower:
                    sec_score += _SEARCH_SECTION_GLOSS_WEIGHT
                count = body_lower.count(term)
                if count:
                    sec_score += _SEARCH_SECTION_BODY_WEIGHT * count
                    if snippet is None:
                        snippet = _search_snippet(body, term)
            if sec_score > 0:
                section_hits.append(
                    {
                        "id": section.id,
                        "title": section.title,
                        "snippet": snippet or "",
                        "score": sec_score,
                    }
                )
                score += sec_score

        if score <= 0:
            continue
        section_hits.sort(key=lambda s: s["score"], reverse=True)
        results.append(
            {
                "name": info.name,
                "version": merged.version,
                "score": score,
                "summary": merged.index.summary,
                "matched_fields": matched_fields[:_SEARCH_MAX_MATCHED_FIELDS],
                "sections": section_hits[:_SEARCH_MAX_SECTIONS_PER_KIT],
            }
        )

    results.sort(key=lambda r: r["score"], reverse=True)
    return {"query": query, "results": results[:limit]}


def compare_kit_versions(
    name: str,
    from_version: str,
    to_version: str,
    root: Path | None = None,
    subject: Any = CTX_SUBJECT,
) -> dict:
    """
    Summarise changes between two kit versions using ``CHANGELOG.md``.

    Reads ``kits/<name>/CHANGELOG.md`` and returns every section whose
    version label falls strictly after *from_version* and up to and
    including *to_version* (versions are compared semantically).
    The argument order does not matter — the function normalises the
    range so that the lower version is always the exclusive lower bound.

    A ``user_facing_warning`` flag is set when any returned section
    contains keywords associated with end-user impact (authentication,
    API routes, passwords, sessions, breaking changes, schema, etc.).

    :param name: Kit name.
    :param from_version: One end of the version range (exclusive), e.g.
        ``"v1.0.0"``.
    :param to_version: Other end of the version range (inclusive), e.g.
        ``"v2.0.0"``.
    :param root: When given, read from exactly this layer root.
    :param subject: Whose view (see :func:`visible_catalog`).
    :returns: Dict with keys:

        ``changes``
            List of ``{"version": str, "summary": str}`` dicts for
            each changelog section in the requested range, ordered
            from oldest to newest.

        ``user_facing_warning``
            ``True`` when any change section contains keywords
            suggesting an impact on end-users.

    :raises KitNotFoundError: If no kit with *name* exists.
    :raises FileNotFoundError: If the kit has no ``CHANGELOG.md``.
    """
    logger.debug(
        "compare_kit_versions: name=%r %r..%r", name, from_version, to_version
    )
    if root is not None:
        _resolve_kit_version(name, root=root)
        kit_dir = root / name
    else:
        kit = find_kit(name, subject)
        kit_dir = kit.layer.path / kit.name
    changelog_path = kit_dir / "CHANGELOG.md"
    if not changelog_path.exists():
        raise FileNotFoundError(f"No CHANGELOG.md found for kit {name!r}")

    sections = _parse_changelog(
        changelog_path.read_text(encoding="utf-8", errors="replace")
    )

    from_tuple = _parse_version_tuple(from_version)
    to_tuple = _parse_version_tuple(to_version)

    # Normalise ordering so the range is always lo < v <= hi,
    # regardless of whether the caller passes (from, to) or (to, from).
    lo, hi = (
        (from_tuple, to_tuple)
        if from_tuple <= to_tuple
        else (to_tuple, from_tuple)
    )

    selected = {
        v: body
        for v, body in sections.items()
        if lo < _parse_version_tuple(v) <= hi
    }

    # Sort selected sections oldest → newest.
    ordered = dict(
        sorted(
            selected.items(),
            key=lambda kv: _parse_version_tuple(kv[0]),
        )
    )

    user_facing = any(
        bool(_USER_FACING_RE.search(body)) for body in ordered.values()
    )

    return {
        "changes": [
            {"version": v, "summary": body} for v, body in ordered.items()
        ],
        "user_facing_warning": user_facing,
    }


# ---------------------------------------------------------------------------
# Version pinning: effective-version resolution and version notes
# ---------------------------------------------------------------------------
#
# Whoever writes an agent's prompt owns its pins: the agent passes them on each
# call (from its system prompt, or from a repo's ``.quartermaster.toml`` when
# it has a workspace). An operator can add server-side pin profiles matched by
# a token claim. The agent-facing tools (``get_kit``, ``resolve_kits``)
# resolve an *effective* version: an explicit version, then a caller pin, then
# a profile pin, then the unpinned policy. A kit served below its newest major
# gets a short *note* on the newer one, which the agent reports after its work.


def _version_policy_for(kit: VisibleKit) -> dict[str, Any]:
    """
    Return the operator version policy for *kit*, ``{}`` without one.

    Settings access is tolerant of an unconfigured/invalid environment
    (mirrors the resolver's engine-config handling): any failure yields
    no policy rather than breaking a resolve.
    """
    try:
        return kit.lookup(get_settings().version_policy()) or {}
    except Exception:  # noqa: BLE001 - never fail a resolve over the policy
        return {}


def _pin_context() -> tuple[PinProfile | None, UnpinnedPolicy]:
    """
    Return the caller's matching pin profile and the deployment default.

    The first profile whose claim matches the caller's token wins. Settings
    access is tolerant of an unconfigured environment (no profiles, the
    ``latest`` default); a broken profiles file already failed startup.

    :returns: ``(profile_or_None, deployment_unpinned_policy)``.
    """
    try:
        settings = get_settings()
        profiles = settings.pin_profiles
        default: UnpinnedPolicy = settings.unpinned_policy
    except Exception:  # noqa: BLE001 - unconfigured env: plain defaults
        return None, "latest"
    claims = current_claims()
    profile = next((p for p in profiles if p.matches(claims)), None)
    return profile, default


def _version_note(
    served: str, versions: list[str], policy: dict[str, Any]
) -> str | None:
    """
    Say that a newer major than the served one exists.

    Older majors are never mentioned: whoever gets the newest one has
    nothing to do.

    :param served: The major being served.
    :param versions: All available majors, oldest → newest.
    :param policy: The operator's version policy for the kit; deprecated
        majors are not offered.
    :returns: One sentence, or ``None`` when there is nothing newer.
    """
    deprecated = policy.get("deprecated", [])
    newer = [
        v for v in versions[versions.index(served) + 1 :] if v not in deprecated
    ]
    if not newer:
        return None
    state = "deprecated" if served in deprecated else "not the newest"
    return f"{served} is {state}; {newer[-1]} is available."


class EffectiveVersion(NamedTuple):
    """
    The version a caller is served, and why.

    :param version: The major version to serve.
    :param note: What the caller should know about the choice, or ``None``.
    :param pinned: Whether a valid pin (caller or profile) chose *version*.
    """

    version: str
    note: str | None
    pinned: bool


def resolve_effective_version(
    name: str,
    *,
    version: str | None = None,
    pin: str | None = None,
    pins: Mapping[str, str] | None = None,
    subject: Any = CTX_SUBJECT,
) -> EffectiveVersion:
    """
    Resolve the version a caller should be served, plus any note on it.

    Decision order:

    * an explicit *version* (validated) always wins;
    * otherwise the pin applies: the caller's, or failing that the
      matching pin profile's (in either, any address of the kit counts);
    * a pin to a major that does not exist (rolled back or removed) falls
      through to the next rule and is named in the note; it never raises,
      so a stale pin cannot brick a resolve;
    * the unpinned policy picks the **latest** or **earliest** major: the
      matching profile's ``unpinned`` if set, else ``QM_UNPINNED_POLICY``;
    * the operator's ``min_version`` floor then lifts an unpinned pick.
      Pins are not lifted.

    A kit served below its newest major gets a note, pinned or not, and so
    does one with a stale pin.

    This deliberately does not touch :func:`_resolve_kit_version`'s
    latest-wins default; only the agent-facing tools call this helper and
    pass the resolved version down explicitly.

    :param name: Kit name.
    :param version: Explicit version override, if any.
    :param pin: The caller's pin for this kit, if any.
    :param pins: Or all their pins by kit address, to pick this kit's from.
    :param subject: Whose view (see :func:`visible_catalog`).
    :returns: The served version, the note on it and whether a pin chose it.
    :raises KitNotFoundError: If no kit with *name* exists.
    :raises KitVersionNotFoundError: If an explicit *version* is unknown.
    """
    kit = find_kit(name, subject)
    versions = list(kit.versions)

    # An explicit version is authoritative.
    if version is not None:
        if version not in versions:
            raise KitVersionNotFoundError(name, version)
        return EffectiveVersion(version, None, pinned=False)

    pin = pin if pin is not None else kit.lookup(pins or {})
    profile, unpinned = _pin_context()
    if profile is not None:
        pin = pin if pin is not None else kit.lookup(profile.pins)
        unpinned = profile.unpinned or unpinned
    policy = _version_policy_for(kit)
    if pin is not None and pin in versions:
        note = _version_note(pin, versions, policy)
        return EffectiveVersion(pin, note, pinned=True)

    served = versions[0] if unpinned == "earliest" else versions[-1]
    floor = policy.get("min_version")
    if floor in versions:
        served = max(served, floor, key=_version_key)

    note = _version_note(served, versions, policy)
    if pin is not None:
        stale = f"The pinned {pin} does not exist; {served} is used instead."
        note = f"{stale} {note}" if note else stale
    return EffectiveVersion(served, note, pinned=False)
