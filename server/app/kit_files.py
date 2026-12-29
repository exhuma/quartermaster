"""
Find the files a kit major carries beside its sections.

A kit major may hold scripts and templates next to ``instructions/``, in the
two folders the Agent Skills format names for them: ``scripts/`` and
``assets/``. They are served as files of the kit's skill, so a client can save
them without passing their text through the model's context.
"""

import re
from collections.abc import Iterator
from pathlib import Path

FILE_DIRS = ("scripts", "assets")

_FILE_NAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")


def is_kit_file(path: str) -> bool:
    """
    Return whether *path*, such as ``scripts/check.py``, can be served.

    Markdown is refused: it belongs in a section, and a ``skill://`` address
    ending in ``scripts/<name>.md`` could also be a kit ``scripts`` of a space.
    """
    directory, _, name = path.partition("/")
    return (
        directory in FILE_DIRS
        and bool(_FILE_NAME_RE.fullmatch(name))
        and not name.lower().endswith(".md")
    )


def _entries(major: Path) -> Iterator[tuple[str, Path]]:
    """Yield every entry of the file folders of the kit major at *major*."""
    for directory in FILE_DIRS:
        folder = major / directory
        if folder.is_dir() and not folder.is_symlink():
            for path in sorted(folder.iterdir()):
                yield f"{directory}/{path.name}", path


def _is_served(name: str, path: Path) -> bool:
    # A link could lead out of the catalog.
    return is_kit_file(name) and path.is_file() and not path.is_symlink()


def kit_files(major: Path) -> dict[str, Path]:
    """Map the served files of the kit major at *major* to their paths."""
    return {n: p for n, p in _entries(major) if _is_served(n, p)}


def ignored_files(major: Path) -> list[str]:
    """
    List what lies in the file folders of *major* but is not served.

    Hidden files and ``__pycache__``, which tools leave behind, are left out.
    """
    return [
        name
        for name, path in _entries(major)
        if not _is_served(name, path)
        and not path.name.startswith((".", "__pycache__"))
    ]
