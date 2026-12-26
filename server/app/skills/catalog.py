"""
The kit majors a caller can see, generated as skills and cached.

Visibility and content follow the kit read path exactly: which kit an
address means for the caller comes from :mod:`app.visibility`, and every byte
is produced by :func:`app.kits.read_kit_outline` and
:func:`app.kits.read_kit`, so binding sections and shadowing behave as they do
for ``get_kit``. A kit whose index is broken, whose name is not a valid skill
name, or whose generated files exceed the skill limits is not served as a
skill.

A kit is a skill under each of its addresses: ``skill://v2/<kit>/...`` when
it holds the bare name for the caller, and ``skill://v2/<team>/<kit>/...``.
The skill's own name is the plain kit name either way.

Generating a skill reads and hashes every section, so results are cached per
kit major, address and set of layers it is read from, never per name alone,
so callers with different kits behind one address do not meet. An entry
carries a cheap **stat signature** of the source files: which majors each
layer holds for the kit,
the ``applicability.json`` stat and a listing (name, size, mtime, inode) of
the major's ``instructions/`` and file directories in every layer. Each lookup
recomputes only that signature (a few ``stat`` calls for one kit) and
regenerates when it differs, so kits written at runtime through REST or
WebDAV show up on the next request without a restart.
"""

import logging
import os
import re
import threading
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app import kits as kits_mod
from app.catalog.layering import CTX_SUBJECT
from app.kit_files import FILE_DIRS
from app.skills.generate import (
    SKILL_FILE,
    SkillSection,
    SkillSource,
    file_digest,
    file_uri,
    frontmatter_values,
    is_major_version,
    is_skill_name,
    render_skill_files,
    skill_path,
)
from app.visibility import VisibleKit, split_address

logger = logging.getLogger(__name__)

DEFAULT_CACHE_ENTRIES = 2048

_VERSION_DIR_RE = re.compile(r"v\d+")

# A signature is an opaque, hashable tuple; only equality matters.
_Signature = tuple[Any, ...]
_CacheKey = tuple[str, str, tuple[tuple[str, str], ...]]


@dataclass(frozen=True)
class KitSkill:
    """
    One kit major generated as a skill.

    :param name: Kit (and skill) name.
    :param address: The kit address the skill is served under, ``name`` or
        ``team/name``.
    :param key: The kit's caller-independent identity
        (:attr:`app.visibility.VisibleKit.key`).
    :param version: Major version label.
    :param files: Relative path → exact bytes served, ``SKILL.md`` first.
    :param digests: Relative path → ``sha256:`` digest of those bytes.
    :param frontmatter: The ``SKILL.md`` frontmatter as data.
    :param always_load_ids: Ids of the sections inlined in ``SKILL.md``.
    """

    name: str
    address: str
    key: str
    version: str
    files: Mapping[str, bytes]
    digests: Mapping[str, str]
    frontmatter: Mapping[str, Any]
    always_load_ids: tuple[str, ...]

    @property
    def path(self) -> str:
        """The skill path, ``v<N>/<kit>`` or ``v<N>/<team>/<kit>``."""
        return skill_path(self.address, self.version)

    @property
    def uri(self) -> str:
        """The URI of the skill's ``SKILL.md``."""
        return file_uri(self.address, self.version, SKILL_FILE)

    def section_ids(self, file: str) -> tuple[str, ...]:
        """
        Return the kit section ids whose text *file* carries.

        :param file: A file of this skill.
        :returns: The ``always_load`` ids for ``SKILL.md``, the one section
            id for ``<id>.md``, and nothing for an unknown file.
        """
        if file == SKILL_FILE:
            return self.always_load_ids
        if file in self.files and file.endswith(".md"):
            return (file[: -len(".md")],)
        return ()

    def section_uri(self, section_id: str) -> str | None:
        """
        Return the URI of the file that carries one kit section.

        :param section_id: A section id of the kit major.
        :returns: The ``SKILL.md`` URI for an ``always_load`` section, the
            ``<id>.md`` URI for any other, ``None`` for an unknown id.
        """
        if section_id in self.always_load_ids:
            return self.uri
        file = f"{section_id}.md"
        if file in self.files:
            return file_uri(self.address, self.version, file)
        return None


class _SkillCache:
    """A bounded LRU of generated skills, validated by stat signature."""

    def __init__(self, max_entries: int = DEFAULT_CACHE_ENTRIES) -> None:
        self._max_entries = max(1, max_entries)
        self._entries: OrderedDict[
            _CacheKey, tuple[_Signature, KitSkill | None]
        ] = OrderedDict()
        self._lock = threading.Lock()

    def get(
        self, key: _CacheKey, signature: _Signature
    ) -> tuple[bool, KitSkill | None]:
        """Return ``(hit, skill)``; a hit needs an equal signature."""
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or entry[0] != signature:
                return False, None
            self._entries.move_to_end(key)
            return True, entry[1]

    def put(
        self, key: _CacheKey, signature: _Signature, skill: KitSkill | None
    ) -> None:
        """Store *skill* (``None`` = not servable) under *key*."""
        with self._lock:
            self._entries[key] = (signature, skill)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        """Drop every entry."""
        with self._lock:
            self._entries.clear()


_cache = _SkillCache()


def clear_cache() -> None:
    """Drop every cached skill (test hook; never needed at runtime)."""
    _cache.clear()


def _stat_entry(path: Path) -> tuple[int, int, int] | None:
    """Return ``(size, mtime_ns, inode)`` of *path*, or ``None``."""
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_size, st.st_mtime_ns, st.st_ino


def _dir_listing(directory: Path) -> tuple[Any, ...]:
    """Return a sorted ``(name, size, mtime_ns, inode)`` listing."""
    try:
        entries = list(os.scandir(directory))
    except OSError:
        return ()
    listing = []
    for entry in entries:
        try:
            st = entry.stat()
        except OSError:
            continue
        listing.append((entry.name, st.st_size, st.st_mtime_ns, st.st_ino))
    return tuple(sorted(listing))


def _layer_majors(kit_dir: Path) -> tuple[str, ...]:
    """Return the majors with an ``index.toml`` under *kit_dir*, sorted."""
    return tuple(
        sorted(
            p.parent.parent.name
            for p in kit_dir.glob("v*/instructions/index.toml")
            if _VERSION_DIR_RE.fullmatch(p.parent.parent.name)
        )
    )


def _signature(kit: VisibleKit, version: str) -> _Signature:
    """Return the stat signature of one kit major over every layer it is
    read from."""
    parts: list[tuple[Any, ...]] = []
    for layer in kit.stack:
        kit_dir = layer.path / kit.name
        majors = _layer_majors(kit_dir)
        listing = (
            tuple(
                _dir_listing(kit_dir / version / directory)
                for directory in ("instructions", *FILE_DIRS)
            )
            if version in majors
            else ()
        )
        parts.append(
            (
                layer.name,
                str(layer.path),
                majors,
                _stat_entry(kit_dir / "applicability.json"),
                listing,
            )
        )
    return tuple(parts)


def _source(address: str, version: str, subject: Any) -> SkillSource:
    """
    Collect the merged content of one kit major from the read path.

    A missing or invalid ``applicability.json`` raises, so the kit major is
    not served as a skill, just as it is left out of kit selection.
    """
    kit = kits_mod.find_kit(address, subject)
    name, manifest = kit.name, kits_mod._load_manifest(kit.layer.path, kit.name)
    outline = kits_mod.read_kit_outline(address, version, subject=subject)
    sections = outline["sections"]
    always_ids = [s["id"] for s in sections if s["always_load"]]
    always_md = (
        kits_mod.read_kit(
            address, version, sections=always_ids, subject=subject
        )
        if always_ids
        else ""
    )
    others = [
        SkillSection(
            id=s["id"],
            title=s["title"],
            gloss=s["gloss"],
            body=kits_mod.read_kit(
                address, version, sections=[s["id"]], subject=subject
            ),
        )
        for s in sections
        if not s["always_load"]
    ]
    return SkillSource(
        name=name,
        version=version,
        summary=outline["summary"],
        requires_tools=list(manifest.requires_tools),
        always_load_ids=always_ids,
        always_load_markdown=always_md,
        sections=others,
        files=kits_mod.read_kit_files(address, version, subject),
    )


#: What :func:`render_kit_skill` raises when a kit major cannot be served.
SKILL_ERRORS = (
    kits_mod.KitNotFoundError,
    kits_mod.KitVersionNotFoundError,
    kits_mod.KitSectionNotFoundError,
    ValueError,
    OSError,
)


def render_kit_skill(address: str, version: str, subject: Any) -> KitSkill:
    """
    Generate the skill for one kit major, uncached.

    :param address: Kit address.
    :param version: Major version label.
    :param subject: Whose view (see :func:`app.kits.visible_catalog`).
    :returns: The skill.
    :raises SKILL_ERRORS: When the kit major cannot be served (unknown,
        missing or invalid ``applicability.json``, broken index, a section
        named ``SKILL``, or over the skill file/size limits).
    """
    catalog = kits_mod.visible_catalog(subject)
    kit = kits_mod.find_kit(address, catalog)
    source = _source(address, version, catalog)
    files = render_skill_files(source)
    return KitSkill(
        name=kit.name,
        address=address,
        key=kit.key,
        version=version,
        files=files,
        digests={path: file_digest(data) for path, data in files.items()},
        frontmatter=frontmatter_values(source),
        always_load_ids=tuple(source.always_load_ids),
    )


def build_kit_skill(
    address: str, version: str, subject: Any
) -> KitSkill | None:
    """
    Generate the skill for one kit major, uncached.

    :param address: Kit address.
    :param version: Major version label.
    :param subject: Whose view (see :func:`app.kits.visible_catalog`).
    :returns: The skill, or ``None`` when the kit major cannot be served
        (see :func:`render_kit_skill`); the reason is logged.
    """
    try:
        return render_kit_skill(address, version, subject)
    except SKILL_ERRORS as exc:
        logger.warning(
            "kit %r %s is not served as a skill: %s", address, version, exc
        )
        return None


def kit_skill(
    address: str, version: str, subject: Any = CTX_SUBJECT
) -> KitSkill | None:
    """
    Return the skill for one kit major if the caller may see it.

    :param address: ``name`` or ``team/name``; the skill is served under
        this address.
    :param version: Major version label, e.g. ``"v2"``.
    :param subject: Whose view (see :func:`app.kits.visible_catalog`).
    :returns: The (possibly cached) skill, or ``None`` when the caller
        cannot see that kit major or it cannot be served as a skill.
    """
    parts = split_address(address)
    if parts is None or not is_major_version(version):
        return None
    if not all(is_skill_name(part) for part in parts if part is not None):
        return None
    catalog = kits_mod.visible_catalog(subject)
    kit = catalog.find(address)
    if kit is None or version not in kit.versions:
        return None
    signature = _signature(kit, version)
    key: _CacheKey = (
        address,
        version,
        tuple((layer.name, str(layer.path)) for layer in kit.stack),
    )
    hit, cached = _cache.get(key, signature)
    if hit:
        return cached
    skill = build_kit_skill(address, version, catalog)
    _cache.put(key, signature, skill)
    return skill


def visible_kit_majors(subject: Any = CTX_SUBJECT) -> list[tuple[str, str]]:
    """
    Return every ``(kit, major)`` the caller can see, sorted.

    :param subject: As for :func:`kit_skill`.
    :returns: The listed address and major of every visible kit.
    """
    return [
        (kit.address, version)
        for kit in kits_mod.visible_catalog(subject).kits
        for version in kit.versions
    ]


def kit_skill_uri(
    address: str, version: str, subject: Any = CTX_SUBJECT
) -> str | None:
    """
    Return the ``SKILL.md`` URI ``resolve_kits`` points a kit at.

    File digests stay out of the ``resolve_kits`` response: they cost more
    tokens than the rest of a kit entry and serve client software, which
    gets them from ``skills/get`` or the skill's ``_manifest``.

    :param address: Kit address.
    :param version: The major ``resolve_kits`` serves.
    :param subject: As for :func:`kit_skill`.
    :returns: The URI, or ``None`` when the kit major is not a skill.
    """
    skill = kit_skill(address, version, subject)
    return None if skill is None else skill.uri


def link_search_results(
    results: list[dict[str, Any]], subject: Any = CTX_SUBJECT
) -> list[dict[str, Any]]:
    """
    Point ``search_kit_content`` hits at the skill files that hold them.

    Adds ``skill`` (the ``SKILL.md`` URI) to each kit hit and ``uri`` (the
    file carrying the section) to each of its section hits, for kits that
    are served as skills; other hits are left as they are.

    :param results: The ``results`` of :func:`app.kits.search_catalog`,
        each ``{name, version, ..., sections: [{id, ...}]}``; mutated.
    :param subject: As for :func:`kit_skill`.
    :returns: *results*.
    """
    for hit in results:
        skill = kit_skill(hit["name"], hit["version"], subject)
        if skill is None:
            continue
        hit["skill"] = skill.uri
        for section in hit.get("sections", []):
            uri = skill.section_uri(section["id"])
            if uri is not None:
                section["uri"] = uri
    return results
