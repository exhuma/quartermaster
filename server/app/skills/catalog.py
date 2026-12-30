"""
The kit majors a caller can see, generated as skills and cached.

Which kit an address means for the caller comes from :mod:`app.visibility`. A
kit that cannot be loaded, whose name is not a valid skill name, or whose
generated files exceed the skill limits is not served as a skill.

A kit is a skill under each of its addresses: ``skill://v2/<kit>/...`` while no
other visible kit has the name, and always ``skill://v2/<space>/<kit>/...``.
The skill's own name is the plain kit name either way.

Generating a skill renders and hashes every section, so what a listing says
about its files is kept as long as the kit itself (:class:`app.kit_index.Kit`),
which never changes: a sync that brings other files makes another one. The text
of a file is generated again when somebody reads it, so that it is in memory
once.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple
from weakref import WeakKeyDictionary

from app.kit_index import Kit
from app.skills.generate import (
    SKILL_FILE,
    SkillSection,
    SkillSource,
    file_digest,
    file_uri,
    frontmatter_values,
    is_skill_name,
    render_skill_files,
    skill_path,
)
from app.spaces.content import read_kit_file
from app.visibility import VisibleCatalog, VisibleKit

logger = logging.getLogger(__name__)


class FileEntry(NamedTuple):
    """
    What a listing says about one file of a skill.

    :param digest: The ``sha256:`` digest of the bytes served.
    :param size: How many bytes these are.
    """

    digest: str
    size: int


@dataclass(frozen=True)
class RenderedSkill:
    """
    One kit major as a skill, whoever asks for it, without its text.

    :param entries: All its files by relative path, ``SKILL.md`` first.
    :param frontmatter: The ``SKILL.md`` frontmatter as data.
    :param always_load_ids: Ids of the sections inlined in ``SKILL.md``.
    """

    entries: Mapping[str, FileEntry]
    frontmatter: Mapping[str, Any]
    always_load_ids: tuple[str, ...]


@dataclass(frozen=True)
class KitSkill:
    """
    One kit major generated as a skill.

    :param kit: The kit.
    :param address: The kit address the skill is served under, ``name`` or
        ``space/name``.
    :param version: Major version label.
    :param content: The files of the skill.
    """

    kit: VisibleKit
    address: str
    version: str
    content: RenderedSkill

    @property
    def path(self) -> str:
        """The skill path, ``v<N>/<kit>`` or ``v<N>/<space>/<kit>``."""
        return skill_path(self.address, self.version)

    @property
    def uri(self) -> str:
        """The URI of the skill's ``SKILL.md``."""
        return file_uri(self.address, self.version, SKILL_FILE)

    def read(self, file: str) -> bytes:
        """
        Return the exact bytes served for one of the files.

        :raises app.catalog.errors.KitChangedError: When a script or other
            file is not the listed one any more.
        """
        files = self.kit.kit.majors[self.version].files
        if file in files:
            return read_kit_file(self.kit.space, files[file])
        return render_skill_files(_source(self.kit.kit, self.version))[file]

    def section_ids(self, file: str) -> tuple[str, ...]:
        """
        Return the kit section ids whose text *file* carries.

        :param file: A file of this skill.
        :returns: The ``always_load`` ids for ``SKILL.md``, the one section
            id for ``<id>.md``, and nothing for an unknown file.
        """
        if file == SKILL_FILE:
            return self.content.always_load_ids
        if file in self.content.entries and file.endswith(".md"):
            return (file[: -len(".md")],)
        return ()

    def section_uri(self, section_id: str) -> str | None:
        """
        Return the URI of the file that carries one kit section.

        :param section_id: A section id of the kit major.
        :returns: The ``SKILL.md`` URI for an ``always_load`` section, the
            ``<id>.md`` URI for any other, ``None`` for an unknown id.
        """
        if section_id in self.content.always_load_ids:
            return self.uri
        file = f"{section_id}.md"
        if file in self.content.entries:
            return file_uri(self.address, self.version, file)
        return None


def _source(kit: Kit, version: str) -> SkillSource:
    index = kit.index(version)
    bodies = {s.id: s.text.strip("\n") for s in index.sections}
    always = [s.id for s in index.sections if s.always_load]
    return SkillSource(
        name=kit.name,
        version=version,
        summary=index.summary,
        requires_tools=kit.manifest.requires_tools,
        always_load_ids=always,
        always_load_markdown="\n\n".join(bodies[i] for i in always),
        sections=[
            SkillSection(s.id, s.title, s.gloss, bodies[s.id] + "\n")
            for s in index.sections
            if not s.always_load
        ],
        files=kit.majors[version].files,
    )


def render_kit_skill(kit: Kit, version: str) -> RenderedSkill:
    """
    Generate the skill for one kit major, uncached.

    :param kit: The kit.
    :param version: One of its majors.
    :raises ValueError: When it cannot be served: a broken kit, a section
        named ``SKILL``, or over the skill file/size limits.
    """
    source = _source(kit, version)
    entries = {
        path: FileEntry(file_digest(data), len(data))
        for path, data in render_skill_files(source).items()
    } | {
        path: FileEntry(f"sha256:{file.sha256}", file.size)
        for path, file in source.files.items()
    }
    return RenderedSkill(
        entries=entries,
        frontmatter=frontmatter_values(source),
        always_load_ids=tuple(source.always_load_ids),
    )


#: The skills by kit and major. An entry goes with its kit, so it must not
#: refer to it.
_skills: WeakKeyDictionary[Kit, dict[str, RenderedSkill | None]] = (
    WeakKeyDictionary()
)


def _rendered(kit: Kit, version: str) -> RenderedSkill | None:
    skills = _skills.setdefault(kit, {})
    if version not in skills:
        try:
            skills[version] = render_kit_skill(kit, version)
        except ValueError as exc:
            logger.warning(
                "kit %r %s is not served as a skill: %s", kit.name, version, exc
            )
            skills[version] = None
    return skills[version]


def kit_skill(
    catalog: VisibleCatalog, address: str, version: str
) -> KitSkill | None:
    """
    Return the skill for one kit major if the caller may see it.

    :param catalog: What the caller sees.
    :param address: ``name`` or ``space/name``; the skill is served under
        this address.
    :param version: Major version label, e.g. ``"v2"``.
    :returns: The skill, or ``None`` when the caller
        cannot see that kit major or it cannot be served as a skill.
    :raises AmbiguousNameError: For the bare name of several kits.
    """
    kit = catalog.find_kit(address)
    if (
        kit is None
        or version not in kit.kit.majors
        or not is_skill_name(kit.name)
    ):
        return None
    content = _rendered(kit.kit, version)
    if content is None:
        return None
    return KitSkill(kit, address, version, content)


def kit_skill_uri(kit: VisibleKit, version: str) -> str | None:
    """
    Return the ``SKILL.md`` URI ``resolve_kits`` points a kit at.

    File digests stay out of the ``resolve_kits`` response: they cost more
    tokens than the rest of a kit entry and serve client software, which
    gets them from ``skills/get`` or the skill's ``_manifest``.

    :param kit: The kit.
    :param version: The major ``resolve_kits`` serves.
    :returns: The URI, or ``None`` when the kit major is not a skill.
    """
    if not is_skill_name(kit.name) or _rendered(kit.kit, version) is None:
        return None
    return file_uri(kit.address, version, SKILL_FILE)


def link_search_results(
    results: list[dict[str, Any]], catalog: VisibleCatalog
) -> list[dict[str, Any]]:
    """
    Point ``search_kit_content`` hits at the skill files that hold them.

    Adds ``skill`` (the ``SKILL.md`` URI) to each kit hit and ``uri`` (the
    file carrying the section) to each of its section hits, for kits that
    are served as skills; other hits are left as they are.

    :param results: The ``results`` of :func:`app.kit_search.search_catalog`,
        each ``{name, version, ..., sections: [{id, ...}]}``; mutated.
    :param catalog: What the caller sees.
    :returns: *results*.
    """
    for hit in results:
        skill = kit_skill(catalog, hit["name"], hit["version"])
        if skill is None:
            continue
        hit["skill"] = skill.uri
        for section in hit.get("sections", []):
            uri = skill.section_uri(section["id"])
            if uri is not None:
                section["uri"] = uri
    return results
