"""
Import an Agent Skills folder (``SKILL.md`` plus files) as a kit.

Converts one skill folder into Quartermaster's kit layout, so existing skills
can be served by Quartermaster (as kits, and back out as skills)::

    uv run python -m app.skills_import ./my-skill --kits-root ./kits
    uv run python -m app.skills_import ./my-skill --kits-root ./kits --major v2

The folder is read with FastMCP's skill loader, so it must be a valid Agent
Skill: a ``SKILL.md`` whose frontmatter ``name`` matches the folder name and
carries a ``description``. It becomes:

- kit name = skill ``name``; ``index.toml`` summary = ``description``;
- one ``always_load`` section ``skill.md`` holding the ``SKILL.md`` body;
- one on-demand section per other Markdown file, named after its path with
  ``/`` turned into ``-`` (``references/api.md`` → ``references-api.md``);
  links to renamed files are rewritten in every imported body;
- an ``applicability.json`` with neutral defaults (no traits, priority 50)
  and ``requires_tools`` from the ``metadata.requires-tools`` string, if any.

Files that are not Markdown (scripts, images, data) are **not imported**:
Quartermaster serves instruction text only, so they are listed for the author
to handle. Other frontmatter fields (``license``, ``allowed-tools``, …) are
not carried over and are listed too.

A new kit is created with its first major (``--major``, default ``v1``); an
existing kit gets the major added, keeping its ``applicability.json`` and
``CHANGELOG.md``. Writes go through the kit service, which validates
everything before it lands. The command prints what the author must review:
an imported kit has no traits, so ``resolve_kits`` will not select it until
its ``applicability.json`` is filled in.
"""

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastmcp.skills import Skill

from app.catalog.errors import (
    CatalogConflictError,
    CatalogNotFoundError,
    CatalogValidationError,
)
from app.services import kit_service
from app.services.kit_service import SectionInput

BODY_SECTION_FILE = "skill.md"
BODY_SECTION_TITLE = "Instructions"
SUMMARY_REVIEW_LENGTH = 150
DEFAULT_PRIORITY = 50

_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", re.DOTALL)
_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.MULTILINE)
_CARRIED_KEYS = {"name", "description", "metadata"}
_TRAITS = ("languages", "frameworks", "capabilities", "contexts")


@dataclass
class ImportPlan:
    """
    The kit content derived from one skill folder.

    :param name: Kit name (the skill name).
    :param summary: Index summary (the skill description).
    :param sections: Sections in index order, the body first.
    :param requires_tools: Tool IDs for ``applicability.json``.
    :param renamed: Original path → section file, for renamed files.
    :param skipped: Paths of files not imported.
    :param dropped_keys: Frontmatter keys not carried over.
    """

    name: str
    summary: str
    sections: list[SectionInput]
    requires_tools: list[str]
    renamed: dict[str, str] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    dropped_keys: list[str] = field(default_factory=list)


def section_file_for(path: str) -> str:
    """
    Return the kit section file name for a Markdown file of a skill.

    :param path: The file's path within the skill, e.g. ``"ref/API.md"``.
    :returns: A flat, lowercase, hyphenated name ending in ``.md``.
    :raises ValueError: If nothing usable remains of the name.
    """
    stem = path[: -len(".md")] if path.lower().endswith(".md") else path
    slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    if not slug:
        raise ValueError(f"cannot derive a section name from {path!r}")
    return f"{slug}.md"


def _title(body: str, fallback: str) -> str:
    """Return the first Markdown heading of *body*, else *fallback*."""
    match = _HEADING_RE.search(body)
    return match.group(1).strip() if match else fallback


def _skill_body(skill_md: bytes) -> str:
    """Return the ``SKILL.md`` text after its frontmatter."""
    text = skill_md.decode("utf-8-sig")
    return _FRONTMATTER_RE.sub("", text, count=1).lstrip("\n")


def _rewrite_links(body: str, renamed: dict[str, str]) -> str:
    """Point Markdown links at renamed files to their section files."""
    for old, new in renamed.items():
        for target in (old, f"./{old}"):
            body = body.replace(f"]({target})", f"]({new})")
    return body


def _requires_tools(frontmatter: dict[str, Any]) -> list[str]:
    """Return ``metadata.requires-tools`` split on whitespace."""
    metadata = frontmatter.get("metadata")
    if not isinstance(metadata, dict):
        return []
    tools = metadata.get("requires-tools")
    return tools.split() if isinstance(tools, str) else []


def _dropped_keys(frontmatter: dict[str, Any]) -> list[str]:
    """Return the frontmatter keys the kit does not carry over."""
    dropped = sorted(set(frontmatter) - _CARRIED_KEYS)
    metadata = frontmatter.get("metadata")
    if isinstance(metadata, dict):
        dropped.extend(
            f"metadata.{key}"
            for key in sorted(metadata)
            if key != "requires-tools"
        )
    return dropped


def _markdown_files(
    skill: Skill,
) -> tuple[dict[str, str], list[str], dict[str, str]]:
    """
    Split a skill's extra files into Markdown sections and skipped files.

    :returns: ``(section file → original path, skipped paths, renamed)``.
    :raises ValueError: If two files map to the same section name.
    """
    sections: dict[str, str] = {BODY_SECTION_FILE: "SKILL.md"}
    skipped: list[str] = []
    renamed: dict[str, str] = {}
    for path in skill.files:
        if path == "SKILL.md":
            continue
        if not path.lower().endswith(".md"):
            skipped.append(path)
            continue
        target = section_file_for(path)
        if target in sections:
            raise ValueError(
                f"{path!r} and {sections[target]!r} both map to {target!r}"
            )
        sections[target] = path
        if target != path:
            renamed[path] = target
    return sections, skipped, renamed


def plan_import(skill: Skill) -> ImportPlan:
    """
    Derive the kit content for *skill*.

    :param skill: A loaded skill folder.
    :returns: The plan; nothing is written.
    :raises ValueError: If two files map to the same section name.
    """
    files, skipped, renamed = _markdown_files(skill)
    sections: list[SectionInput] = []
    for target, path in files.items():
        is_body = path == "SKILL.md"
        raw = (
            _skill_body(skill.files[path])
            if is_body
            else skill.files[path].decode("utf-8")
        )
        body = _rewrite_links(raw, renamed)
        fallback = BODY_SECTION_TITLE if is_body else Path(target).stem
        sections.append(
            SectionInput(
                file=target,
                title=_title(body, fallback),
                gloss="",
                always_load=is_body,
                body=body if body.endswith("\n") else body + "\n",
            )
        )
    frontmatter = skill.frontmatter.root
    return ImportPlan(
        name=skill.name,
        summary=" ".join(skill.description.split()),
        sections=sections,
        requires_tools=_requires_tools(frontmatter),
        renamed=renamed,
        skipped=skipped,
        dropped_keys=_dropped_keys(frontmatter),
    )


def default_applicability(plan: ImportPlan) -> dict[str, Any]:
    """
    Return the neutral ``applicability.json`` for a new imported kit.

    :param plan: The import plan.
    :returns: A valid manifest with no traits, to be reviewed.
    """
    empty: dict[str, list[str]] = {trait: [] for trait in _TRAITS}
    return {
        "kit_type": "module",
        "summary": plan.summary,
        "domains": [],
        "languages": [],
        "frameworks": [],
        "contexts": [],
        "requires": dict(empty),
        "excludes": dict(empty),
        "optional_signals": [],
        "related_kits": [],
        "priority": DEFAULT_PRIORITY,
        "requires_tools": plan.requires_tools,
    }


def write_kit(plan: ImportPlan, kits_root: Path, major: str) -> bool:
    """
    Write *plan* into *kits_root* as kit major *major*.

    :param plan: The import plan.
    :param kits_root: The kit catalog directory.
    :param major: The major version label, e.g. ``"v1"``.
    :returns: ``True`` when a new kit was created, ``False`` when the major
        was added to an existing kit.
    :raises CatalogConflictError: If the major already exists.
    :raises CatalogValidationError: If the resulting kit is invalid.
    :raises ValueError: If the name or major is not a valid label.
    """
    if (kits_root / plan.name).exists():
        kit_service.create_version(
            plan.name, major, plan.summary, plan.sections, root=kits_root
        )
        return False
    kit_service.create_kit(
        plan.name,
        default_applicability(plan),
        plan.summary,
        plan.sections,
        version=major,
        root=kits_root,
    )
    return True


def review_notes(plan: ImportPlan, created: bool, major: str) -> list[str]:
    """
    Return what the author must review after an import.

    :param plan: The import plan.
    :param created: Whether a new kit was created.
    :param major: The imported major.
    :returns: One line per point to review.
    """
    notes = []
    if created:
        notes.append(
            "applicability.json: add domains, languages, frameworks, "
            "contexts and requires; without traits resolve_kits never "
            "selects this kit (kit_type 'module' and priority "
            f"{DEFAULT_PRIORITY} are defaults)."
        )
    else:
        notes.append(f"CHANGELOG.md: add an entry for {major}.")
    if len(plan.summary) > SUMMARY_REVIEW_LENGTH:
        notes.append(
            f"index.toml summary is {len(plan.summary)} characters; "
            f"shorten it to one sentence of at most {SUMMARY_REVIEW_LENGTH}."
        )
    files = ", ".join(s.file for s in plan.sections)
    notes.append(f"index.toml: write a one-line gloss for {files}.")
    notes.extend(f"renamed {old} -> {new}" for old, new in plan.renamed.items())
    notes.extend(
        f"not imported (not Markdown): {path}" for path in plan.skipped
    )
    if plan.dropped_keys:
        keys = ", ".join(plan.dropped_keys)
        notes.append(f"frontmatter fields not carried over: {keys}")
    return notes


def main(argv: Sequence[str] | None = None) -> int:
    """
    Run the import command.

    :param argv: Command-line arguments (defaults to ``sys.argv[1:]``).
    :returns: The process exit status (0 on success, 1 on error).
    """
    parser = argparse.ArgumentParser(
        prog="python -m app.skills_import",
        description="Import an Agent Skills folder as a Quartermaster kit.",
    )
    parser.add_argument("skill_dir", type=Path, help="the skill folder")
    parser.add_argument(
        "--kits-root", type=Path, required=True, help="the kit catalog"
    )
    parser.add_argument(
        "--major", default="v1", help="major version to create (default v1)"
    )
    args = parser.parse_args(argv)
    try:
        plan = plan_import(Skill.from_directory(args.skill_dir))
        created = write_kit(plan, args.kits_root, args.major)
    except (
        ValueError,
        OSError,
        CatalogConflictError,
        CatalogNotFoundError,
        CatalogValidationError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    action = "created kit" if created else "added major to kit"
    print(f"{action} {plan.name} {args.major} in {args.kits_root}")
    print("review:")
    for note in review_notes(plan, created, args.major):
        print(f"- {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
