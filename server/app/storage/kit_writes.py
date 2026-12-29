"""
Writing a kit into a folder, for the import of a skill
(:mod:`app.skills_import`). The running server never writes kits.

The new content is put together beside its place, checked with the loader that
reads kits (:mod:`app.kit_index`) and only then moved there, so a catalog is
never left unable to load.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.catalog_files import by_folder
from app.folder_files import folder_files
from app.kit_index import MAJOR, is_kit_name, load_index, validate_manifest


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
    rendered index is always re-parsed by ``load_index`` before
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


def _render_index_toml(summary: str, sections: list[SectionInput]) -> str:
    """
    Render an ``index.toml`` document from a summary and section list.

    :param summary: Kit version summary.
    :param sections: Sections, in document order.
    :returns: TOML text with a ``summary`` and ordered ``[[sections]]``.
    """
    lines = [f"summary = {_toml_basic_string(summary)}", ""]
    for section in sections:
        lines.append("[[sections]]")
        lines.append(f"file = {_toml_basic_string(section.file)}")
        lines.append(f"title = {_toml_basic_string(section.title)}")
        lines.append(f"gloss = {_toml_basic_string(section.gloss)}")
        flag = "true" if section.always_load else "false"
        lines.append(f"always_load = {flag}")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def _populate_instructions(
    instr_dir: Path, name: str, summary: str, sections: list[SectionInput]
) -> None:
    """
    Write section bodies and an ``index.toml`` into *instr_dir*.

    :param instr_dir: Target ``instructions/`` directory (created here).
    :param name: Kit name (for error messages).
    :param summary: Kit version summary.
    :param sections: Sections to write, in document order.
    :raises BrokenKitError: If the result cannot be loaded.
    """
    instr_dir.mkdir(parents=True, exist_ok=True)
    for section in sections:
        (instr_dir / section.file).write_text(section.body, "utf-8")
    (instr_dir / "index.toml").write_text(
        _render_index_toml(summary, sections), "utf-8"
    )
    load_index(by_folder(folder_files(instr_dir))[""], name)


def _check_label(name: str, version: str) -> None:
    """Refuse what is no name of a kit, or of a major: both are folders."""
    if not is_kit_name(name):
        raise ValueError(
            f"Invalid kit name {name!r}: expected lowercase words joined by "
            f"hyphens, e.g. 'module-auth-oidc'"
        )
    if not MAJOR.fullmatch(version):
        raise ValueError(f"Invalid version {version!r}: expected e.g. 'v1'")


def create_kit(
    root: Path,
    name: str,
    version: str,
    applicability: dict[str, Any],
    summary: str,
    sections: list[SectionInput],
) -> None:
    """
    Create a new kit with one version; the whole folder appears at once.

    :param root: The folder of the catalog.
    :param name: New kit name.
    :param version: Version label, e.g. ``"v1"``.
    :param applicability: ``applicability.json`` content; ``{}`` writes no
        file.
    :param summary: The version's summary, the kit's description for
        selection.
    :param sections: The sections.
    :raises FileExistsError: If the kit already exists.
    :raises ValueError: If the name or the content is invalid.
    """
    _check_label(name, version)
    if (root / name).exists():
        raise FileExistsError(f"Kit already exists: {name!r}")
    validate_manifest(applicability, name)
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staging = Path(tmp) / name
        _populate_instructions(
            staging / version / "instructions", name, summary, sections
        )
        if applicability:
            text = json.dumps(applicability, indent=2) + "\n"
            (staging / "applicability.json").write_text(text, "utf-8")
        (staging / "CHANGELOG.md").write_text(
            f"# Changelog\n\n## {version}.0.0\n\nInitial release.\n", "utf-8"
        )
        os.replace(staging, root / name)


def create_version(
    root: Path,
    name: str,
    version: str,
    summary: str,
    sections: list[SectionInput],
) -> None:
    """
    Add a new major version to an existing kit, like :func:`create_kit`.

    :raises FileExistsError: If the version already exists.
    :raises ValueError: If the name or the content is invalid.
    """
    _check_label(name, version)
    version_dir = root / name / version
    if version_dir.exists():
        raise FileExistsError(
            f"Version {version!r} already exists for kit {name!r}"
        )
    with tempfile.TemporaryDirectory(dir=root / name) as tmp:
        staging = Path(tmp) / version
        _populate_instructions(
            staging / "instructions", name, summary, sections
        )
        os.replace(staging, version_dir)


__all__ = ["SectionInput", "create_kit", "create_version"]
