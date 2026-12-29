"""
The files that describe one kit, and the kits of a source.

A kit is a folder ``<name>/`` with a folder ``v<N>/`` for each major version.
Each of these holds ``instructions/`` with an ``index.toml`` and one Markdown
file per section. ``CHANGELOG.md`` and an optional ``applicability.json`` lie
beside the majors. The folder of a kit may lie anywhere below the root of the
source.

The text of a kit is read at once and stays in memory. The files of
:mod:`app.kit_files` are only listed.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from app.catalog_files import (
    Folders,
    SourceFile,
    UnreadableFileError,
    clipped,
    parse_json,
    parse_toml,
    path_order,
    read_prose,
    read_text,
)
from app.domain_ids import coerce_domain_ids
from app.kit_files import KitFile, kit_files


class BrokenKitError(ValueError):
    """
    Raised when the files of a kit cannot be loaded.

    The message says what is wrong, for those who can repair the kit.
    """


@dataclass(frozen=True)
class KitSection:
    """
    A single section of a kit's instructions.

    :param id: Stable identifier (the section file's stem), used to
        request the section via :func:`app.kits.read_kit`.
    :param file: Section file basename within the ``instructions/``
        directory, e.g. ``"invariant.md"``.
    :param title: Human-readable section title.
    :param gloss: One-line summary shown in the outline.
    :param always_load: Whether this section holds core invariants that
        an agent should always pull into context.
    :param text: What its file says.
    :param size: The bytes of its file.
    """

    id: str
    file: str
    title: str
    gloss: str
    always_load: bool
    text: str = field(repr=False)
    size: int


@dataclass(frozen=True)
class KitIndex:
    """
    Parsed ``instructions/index.toml`` manifest for one kit version.

    :param summary: Brief kit description.
    :param sections: Ordered sections; document order is list order.
    :param domains: Ids of the domains the major is made for (see
        :mod:`app.domain_matching`), in index order; empty for a kit that fits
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
    "'always_select' is replaced by 'mandatory' in catalog.toml"
)


#: The folder of a major version.
MAJOR = re.compile(r"v[0-9]+")


_KIT_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def is_kit_name(name: str) -> bool:
    """Return whether *name* consists of lowercase words joined by hyphens."""
    return bool(_KIT_NAME.fullmatch(name))


def version_key(version: str) -> int:
    """Return the number of a major version, to sort by; ``0`` if *version*
    is not one."""
    return int(version[1:]) if MAJOR.fullmatch(version) else 0


_TOOL_ID_PATTERN = re.compile(r"[A-Za-z0-9._:/-]+")
_MAX_TOOL_ID_LENGTH = 200


def _coerce_tool_ids(raw: Any, *, kit_name: str) -> list[str]:
    """
    Validate the optional ``requires_tools`` manifest field.

    Tool IDs are opaque and case-sensitive, so they are neither lowercased
    nor silently de-duplicated.

    :param raw: Raw field value.
    :param kit_name: Kit name (for error messages).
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


def validate_manifest(raw: Any, kit_name: str) -> KitApplicability:
    """
    Validate and normalize an in-memory applicability manifest.

    Keys other than :data:`MANIFEST_KEYS` do not fail validation (a catalog
    written for the trait vocabulary still loads); they are returned as
    ``ignored_keys``.

    :param raw: Parsed manifest object (e.g. from ``json.loads`` or a
        request body).
    :param kit_name: Kit name (for error messages).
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


def load_index(files: Mapping[str, SourceFile], kit_name: str) -> KitIndex:
    """
    Load and validate a kit's ``instructions/index.toml`` manifest, and its
    sections.

    :param files: The files of the ``instructions`` folder by name.
    :param kit_name: Kit name (for error messages).
    :returns: Parsed index with an ordered section list.
    :raises BrokenKitError: If the manifest is malformed or a referenced
        section file is missing or no UTF-8.
    """
    try:
        return _parse_index(files, kit_name)
    except UnreadableFileError as exc:
        raise BrokenKitError(f"Index for kit {kit_name!r} {exc}") from exc
    except ValueError as exc:
        raise BrokenKitError(clipped(str(exc))) from exc
    except OSError as exc:
        raise BrokenKitError(_not_read(kit_name, exc)) from exc


def _not_read(kit_name: str, exc: OSError) -> str:
    reason = exc.strerror or "input/output error"
    return f"Kit {kit_name!r} cannot be read: {reason}"


def _parse_index(files: Mapping[str, SourceFile], kit_name: str) -> KitIndex:
    raw = parse_toml(read_text(files["index.toml"]))
    summary = str(raw.get("summary", "")).strip()
    if not summary:
        raise ValueError(f"Index for kit {kit_name!r} has empty summary")

    raw_sections = raw.get("sections")
    if not isinstance(raw_sections, list) or not raw_sections:
        raise ValueError(
            f"Index for kit {kit_name!r} must define a non-empty "
            f"'sections' array"
        )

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
        if file not in files:
            raise ValueError(
                f"Index for kit {kit_name!r}: section file {file!r} "
                f"does not exist"
            )
        try:
            text = read_prose(files[file])
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"Index for kit {kit_name!r}: section file {file!r} "
                f"is not UTF-8 text"
            ) from exc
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
        section_id = PurePosixPath(file).stem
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
                text=text,
                size=files[file].size,
            )
        )

    return KitIndex(
        summary=summary,
        sections=sections,
        domains=coerce_domain_ids(raw.get("domains", []), kit_name=kit_name),
    )


@dataclass(frozen=True)
class KitMajor:
    """
    One major version of a kit.

    :param index: Its parsed ``index.toml`` with the sections, ``None`` if it
        cannot be loaded.
    :param error: Why it cannot be loaded.
    :param files: Its scripts and other files by path (:mod:`app.kit_files`).
    """

    index: KitIndex | None
    error: str | None
    files: Mapping[str, KitFile]


@dataclass(frozen=True)
class KitManifest:
    """
    What the ``applicability.json`` of a kit says.

    :param stored: The file as stored, ``{}`` without one and for one that
        cannot be parsed.
    :param valid: The validated content, ``None`` if it is malformed.
    :param error: What is wrong with it.
    """

    stored: Any
    valid: KitApplicability | None
    error: str | None


class Kit:
    """
    One kit of a source. It never changes.
    """

    def __init__(
        self,
        path: str,
        majors: Mapping[str, KitMajor],
        manifest: KitManifest,
        changelog: str | None,
    ) -> None:
        """
        :param path: The kit's folder in the source, named like the kit.
        :param majors: Its major versions, oldest first.
        :param manifest: Its ``applicability.json``.
        :param changelog: The text of its ``CHANGELOG.md``, ``None`` without
            one.
        """
        self.path = path
        self.name = path.rpartition("/")[2]
        self.majors = majors
        self.changelog = changelog
        self._manifest = manifest
        self._parts: dict[tuple[str, ...], Kit] = {}

    @property
    def latest(self) -> str:
        """The newest major version."""
        return [*self.majors][-1]

    def only(self, versions: Collection[str]) -> Kit:
        """
        Return the kit with only some of its majors.

        The same majors always give the same object, as caches by kit need it.

        :param versions: Which ones; at least one that exists.
        """
        kept = tuple(v for v in self.majors if v in versions)
        if len(kept) == len(self.majors):
            return self
        if kept not in self._parts:
            majors = {v: self.majors[v] for v in kept}
            part = Kit(self.path, majors, self._manifest, self.changelog)
            self._parts.setdefault(kept, part)
        return self._parts[kept]

    def index(self, version: str) -> KitIndex:
        """
        Return the parsed ``index.toml`` of a major version.

        :raises BrokenKitError: If it, or one of its sections, cannot be read.
        """
        major = self.majors[version]
        if major.index is None:
            raise BrokenKitError(major.error)
        return major.index

    @property
    def stored_manifest(self) -> Any:
        """The ``applicability.json`` as stored, ``{}`` without one and for one
        that cannot be parsed."""
        return self._manifest.stored

    @property
    def manifest(self) -> KitApplicability:
        """
        The validated ``applicability.json``.

        :raises BrokenKitError: If it is malformed.
        """
        if self._manifest.valid is None:
            raise BrokenKitError(self._manifest.error)
        return self._manifest.valid

    def error(self, version: str | None = None) -> str | None:
        """
        Return why the kit cannot be served, ``None`` if it can.

        :param version: The major version; ``None`` for the newest.
        """
        major = self.majors[version or self.latest]
        return major.error or self._manifest.error


def find_kits(folders: Folders) -> Iterator[Kit]:
    """
    Yield the kits in any folder of a source, ordered by path.

    Two of them can have the same name. What lies in no folder has none, and
    is no kit (:func:`nameless_majors`).
    """
    majors: dict[str, list[str]] = {}
    for kit, major in _majors(folders):
        if kit.rpartition("/")[2]:
            majors.setdefault(kit, []).append(major)
    for kit in sorted(majors, key=path_order):
        yield _load_kit(folders, kit, sorted(majors[kit], key=version_key))


def nameless_majors(folders: Folders) -> list[str]:
    """Return the paths of the majors at the top of a source, where no folder
    names the kit."""
    return sorted(
        f"{kit}/{major}".removeprefix("/")
        for kit, major in _majors(folders)
        if not kit.rpartition("/")[2]
    )


def _majors(folders: Folders) -> Iterator[tuple[str, str]]:
    """Yield the folder of the kit and the name of the major for each."""
    for folder, files in folders.items():
        if not folder.endswith("/instructions") or "index.toml" not in files:
            continue
        kit, _, major = folder.removesuffix("/instructions").rpartition("/")
        if MAJOR.fullmatch(major):
            yield kit, major


def _load_kit(folders: Folders, path: str, versions: list[str]) -> Kit:
    name = path.rpartition("/")[2]
    files = folders.get(path, {})
    return Kit(
        path,
        {v: _load_major(folders, f"{path}/{v}", name) for v in versions},
        _load_manifest(files.get("applicability.json"), name),
        _load_changelog(files.get("CHANGELOG.md")),
    )


def _load_major(folders: Folders, path: str, kit_name: str) -> KitMajor:
    try:
        files = kit_files(folders, path)
    except OSError as exc:
        return KitMajor(None, _not_read(kit_name, exc), {})
    try:
        index = load_index(folders[f"{path}/instructions"], kit_name)
    except BrokenKitError as exc:
        return KitMajor(None, str(exc), files)
    return KitMajor(index, None, files)


def _load_manifest(file: SourceFile | None, kit_name: str) -> KitManifest:
    stored: Any = {}
    try:
        if file is not None:
            stored = parse_json(read_text(file))
        return KitManifest(stored, validate_manifest(stored, kit_name), None)
    except UnreadableFileError as exc:
        error = f"Manifest for kit {kit_name!r} {exc}"
    except ValueError as exc:
        error = str(exc)
    return KitManifest(stored, None, clipped(error))


def _load_changelog(file: SourceFile | None) -> str | None:
    """Return the text, ``None`` if there is none that can be read: a kit is
    served without it."""
    try:
        return read_prose(file, errors="replace") if file else None
    except OSError:
        return None
