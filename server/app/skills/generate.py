"""
Render one kit major as the files of an Agent Skill.

A kit keeps its own layout on disk (``index.toml`` plus one Markdown file
per section). This module turns the content of one kit major
into the files a skill consists of:

- ``SKILL.md``: YAML frontmatter (``name``, ``description``, ``metadata``),
  then the kit's ``always_load`` sections in index order, then a list of
  relative links to the other sections with their titles and glosses.
- ``<section-id>.md``: one file per section that is **not** ``always_load``,
  with the same text ``get_kit(name, sections=[id])`` returns. The
  ``always_load`` sections live only in ``SKILL.md``, so no text is served
  twice within a skill.
- the kit's scripts and other files, unchanged, listed in ``SKILL.md``. They
  are not opened here.

Rendering is pure and deterministic: the same input always yields the same
bytes, so a file's digest only changes when its content does. The
frontmatter is written by hand rather than through a YAML library: every
value is a JSON string literal, which is also a valid YAML double-quoted
scalar, so no YAML dependency is needed and key order is fixed.
"""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.catalog_files import SourceFile
from app.kit_files import is_kit_file

SKILL_FILE = "SKILL.md"
SKILL_SCHEME = "skill://"
DESCRIPTION_LIMIT = 1024
# Per-skill limits of the Skills extension.
MAX_SKILL_FILES = 512
MAX_SKILL_BYTES = 16 * 1024 * 1024
NAME_LIMIT = 64
FURTHER_HEADING = "## More in this skill"
FURTHER_INTRO = "Read a file of this skill when the task reaches its topic:"
FILES_HEADING = "## Files"
FILES_INTRO = (
    "Read a file as a resource when you need it. Your client may save it "
    "and give you its path: copy it from there, do not retype it."
)

# Agent Skills name rule: lowercase letters, digits and single hyphens,
# neither leading nor trailing.
_SKILL_NAME_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_VERSION_RE = re.compile(r"v\d+")


@dataclass(frozen=True)
class SkillSection:
    """
    One kit section that becomes its own file in the skill.

    :param id: Section id (the section file's stem); the skill file is
        ``<id>.md``.
    :param title: Section title, used as the link text in ``SKILL.md``.
    :param gloss: One-line summary, shown after the link (may be empty).
    :param body: The section's Markdown, as ``read_kit`` returns it.
    """

    id: str
    title: str
    gloss: str
    body: str


@dataclass(frozen=True)
class SkillSource:
    """
    Everything needed to render one kit major as a skill.

    :param name: Kit name, used as the skill name.
    :param version: Major version label, e.g. ``"v2"``.
    :param summary: The major's ``index.toml`` summary (the description).
    :param requires_tools: Opaque tool IDs from the kit manifest.
    :param always_load_ids: Ids of the ``always_load`` sections, in index
        order.
    :param always_load_markdown: The ``always_load`` sections joined in
        index order, exactly as ``resolve_kits`` inlines them; empty when
        the kit has none.
    :param sections: The other sections, in index order.
    :param files: The kit's scripts and other files, by path.
    """

    name: str
    version: str
    summary: str
    requires_tools: Sequence[str]
    always_load_ids: Sequence[str]
    always_load_markdown: str
    sections: Sequence[SkillSection]
    files: Mapping[str, SourceFile] = field(default_factory=dict)


def is_skill_name(name: str) -> bool:
    """
    Return whether *name* is a valid Agent Skills ``name``.

    :param name: Candidate name (a kit name).
    :returns: ``True`` for 1-64 lowercase letters, digits and single
        hyphens that neither start nor end the name.
    """
    return len(name) <= NAME_LIMIT and bool(_SKILL_NAME_RE.fullmatch(name))


def is_major_version(version: str) -> bool:
    """
    Return whether *version* is a kit major label such as ``v2``.

    :param version: Candidate label.
    :returns: ``True`` for ``v`` followed by digits.
    """
    return bool(_VERSION_RE.fullmatch(version))


def skill_path(address: str, version: str) -> str:
    """
    Return the skill path a kit major is served under.

    :param address: Kit address, ``name`` or ``space/name``.
    :param version: Major version label.
    :returns: ``"<version>/<address>"``, e.g. ``"v2/module-fastapi"``.
    """
    return f"{version}/{address}"


def file_uri(address: str, version: str, file: str) -> str:
    """
    Return the ``skill://`` URI of one file of a kit major's skill.

    :param address: Kit address, ``name`` or ``space/name``.
    :param version: Major version label.
    :param file: File path within the skill, e.g. ``"SKILL.md"``.
    :returns: e.g. ``"skill://v2/module-fastapi/SKILL.md"``.
    """
    return f"{SKILL_SCHEME}{skill_path(address, version)}/{file}"


def parse_file_uri(uri: str) -> tuple[str, str, str] | None:
    """
    Split a kit skill URI into its kit address, major and file.

    :param uri: A URI such as ``skill://v2/module-fastapi/testing.md`` or
        ``skill://v2/programming/code-review/SKILL.md``. Only the files of
        :mod:`app.kit_files` lie in a subdirectory, and none of them ends in
        ``.md`` as all others do, so the two forms stay apart even when a
        space and a kit share a name.
    :returns: ``(address, version, file)``, or ``None`` when *uri* is not a
        ``skill://v<N>/[<space>/]<kit>/<file>`` URI with valid names.
    """
    if not uri.startswith(SKILL_SCHEME):
        return None
    parts = uri[len(SKILL_SCHEME) :].split("/")
    if is_kit_file("/".join(parts[-2:])):
        parts[-2:] = ["/".join(parts[-2:])]
    if len(parts) not in (3, 4) or not all(parts):
        return None
    version, *names, file = parts
    if not is_major_version(version) or not is_skill_name(names[-1]):
        return None
    return "/".join(names), version, file


def skill_description(summary: str) -> str:
    """
    Return the skill description for a kit summary.

    :param summary: The kit major's ``index.toml`` summary.
    :returns: The summary with surrounding whitespace removed, cut to the
        Agent Skills limit of 1024 characters.
    """
    return summary.strip()[:DESCRIPTION_LIMIT].rstrip()


def file_digest(data: bytes) -> str:
    """
    Return the Skills extension digest of a file's bytes.

    :param data: The exact bytes served.
    :returns: ``"sha256:"`` followed by 64 lowercase hex digits.
    """
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def frontmatter_values(source: SkillSource) -> dict[str, Any]:
    """
    Return the ``SKILL.md`` frontmatter for *source* as data.

    ``metadata`` always carries the major as ``version``; it carries the
    manifest's ``requires_tools`` as a space-separated ``requires-tools``
    string (the Agent Skills spec expects string metadata values) when
    the kit names any.

    :param source: The kit major to describe.
    :returns: ``{name, description, metadata}``, in that order.
    """
    metadata = {"version": source.version}
    if source.requires_tools:
        metadata["requires-tools"] = " ".join(source.requires_tools)
    return {
        "name": source.name,
        "description": skill_description(source.summary),
        "metadata": metadata,
    }


def render_frontmatter(values: dict[str, Any]) -> str:
    """
    Render frontmatter data as the ``SKILL.md`` frontmatter block.

    Every string is written as a JSON string literal, which YAML reads as
    a double-quoted scalar; a mapping value (``metadata``) becomes an
    indented block of such strings.

    :param values: Strings, or mappings of strings, by key.
    :returns: The block, from the opening to the closing ``---`` line.
    """
    lines = ["---"]
    for key, value in values.items():
        if isinstance(value, dict):
            lines.append(f"{key}:")
            lines.extend(
                f"  {sub}: {json.dumps(item, ensure_ascii=False)}"
                for sub, item in value.items()
            )
        else:
            lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def _further_reading(sections: Sequence[SkillSection]) -> str:
    """Render the list of links to the skill's section files."""
    if not sections:
        return ""
    items = []
    for section in sections:
        link = f"- [{section.title}]({section.id}.md)"
        items.append(f"{link}: {section.gloss}" if section.gloss else link)
    return f"{FURTHER_HEADING}\n\n{FURTHER_INTRO}\n\n" + "\n".join(items) + "\n"


def _file_list(files: Iterable[str]) -> str:
    """Render the list of links to the skill's scripts and other files."""
    if not files:
        return ""
    items = "\n".join(f"- [{path}]({path})" for path in files)
    return f"{FILES_HEADING}\n\n{FILES_INTRO}\n\n{items}\n"


def render_skill_md(source: SkillSource) -> str:
    """
    Render the full ``SKILL.md`` text for *source*.

    :param source: The kit major to render.
    :returns: Frontmatter, the ``always_load`` Markdown, then the links to
        the other sections and to the files, separated by blank lines.
    """
    parts = [
        part
        for part in (
            source.always_load_markdown.strip("\n"),
            _further_reading(source.sections).strip("\n"),
            _file_list(source.files).strip("\n"),
        )
        if part
    ]
    header = render_frontmatter(frontmatter_values(source))
    return header + "\n" + "\n\n".join(parts) + "\n"


def render_skill_files(source: SkillSource) -> dict[str, bytes]:
    """
    Render the Markdown files of the skill for *source*. The kit's scripts and
    other files are part of the skill as they are.

    :param source: The kit major to render.
    :returns: Relative file path → UTF-8 bytes, ``SKILL.md`` first, then one
        ``<id>.md`` per non-``always_load`` section in index order.
    :raises ValueError: If a section file would collide with ``SKILL.md``
        or with another section, or the skill exceeds the extension's
        file-count or size limit.
    """
    files: dict[str, bytes] = {
        SKILL_FILE: render_skill_md(source).encode("utf-8")
    }
    for section in source.sections:
        file = f"{section.id}.md"
        if file in files:
            raise ValueError(
                f"kit {source.name!r} {source.version}: section file "
                f"{file!r} collides with another skill file"
            )
        files[file] = section.body.encode("utf-8")
    count = len(files) + len(source.files)
    total = sum(len(data) for data in files.values()) + sum(
        file.size for file in source.files.values()
    )
    if count > MAX_SKILL_FILES or total > MAX_SKILL_BYTES:
        raise ValueError(
            f"kit {source.name!r} {source.version}: {count} files, "
            f"{total} bytes exceed the skill limits"
        )
    return files
