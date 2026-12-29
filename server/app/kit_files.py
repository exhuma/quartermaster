"""
Find the files a kit major carries beside its sections.

A kit major may hold scripts and templates next to ``instructions/``, in the
two folders the Agent Skills format names for them: ``scripts/`` and
``assets/``. They are served as files of the kit's skill, so a client can save
them without passing their text through the model's context.
Listing them opens none.
"""

import re

from app.catalog_files import Folders, SourceFile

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


def kit_files(folders: Folders, major: str) -> dict[str, SourceFile]:
    """
    Return the served files of a kit major by path.

    :param folders: The files of the source.
    :param major: The folder of the major.
    """
    return {
        path: file
        for directory in FILE_DIRS
        for name, file in sorted(
            folders.get(f"{major}/{directory}", {}).items()
        )
        if is_kit_file(path := f"{directory}/{name}")
    }
