"""
The files of a plain folder, for the tools of kit authors
(:mod:`app.catalog_check`, :mod:`app.eval`, :mod:`app.skills_import`).
"""

import hashlib
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import BinaryIO


@dataclass(frozen=True)
class FolderFile:
    """
    A :class:`~app.catalog_files.SourceFile` that lies in a folder.

    :param path: Its path in the source.
    :param location: Where it lies.
    """

    path: str
    location: Path

    @cached_property
    def size(self) -> int:
        """
        The number of bytes of its content.
        """
        return self.location.stat().st_size

    @cached_property
    def sha256(self) -> str:
        """
        The hash of its content.
        """
        with self.location.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def open(self) -> BinaryIO:
        """
        Return its content as a stream.
        """
        return self.location.open("rb")


def folder_files(root: Path) -> Iterator[FolderFile]:
    """
    Yield the plain files in and below *root*.

    Links are left out: they could lead out of the folder, and a runner does
    not deliver them either.
    """
    for folder, _, names in root.walk():
        for name in names:
            location = folder / name
            if stat.S_ISREG(location.lstat().st_mode):
                yield FolderFile(
                    location.relative_to(root).as_posix(), location
                )


__all__ = ["FolderFile", "folder_files"]
