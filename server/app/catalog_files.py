"""
The files of a source, and reading the small ones a kit catalog is described
with.

A :class:`SourceFile` says what a file is, and gives its content only when it
is opened. Where it lies is the business of whoever lists the files.

``catalog.toml``, ``index.toml`` and ``applicability.json`` are written by
people the server cannot trust with other people's requests: what is in
one space is read while the people of another are served. A parser fails in
more ways than its own error (a deeply nested file exhausts the stack, a
number of thousands of digits is refused by Python itself), so everything that
can go wrong here ends in one :class:`UnreadableFileError` with a short message.
"""

from __future__ import annotations

import io
import json
import tomllib
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from itertools import accumulate
from typing import Any, BinaryIO, Protocol

#: Most bytes a described file may have. Real ones have a few thousand.
MAX_FILE_BYTES = 256 * 1024

#: Most bytes of TOML, JSON and YAML that a source may have. Parsing takes long
#: and happens while a sync has the write lock of the database. Hundreds of
#: kits need less than 1 MB.
MAX_PARSED_BYTES = 4 * 1024 * 1024

_PARSED = frozenset(
    {"applicability.json", "catalog.toml", "eval-cases.yaml", "index.toml"}
)

#: Most tables and lists inside each other. Real files need three.
MAX_NESTING = 32

#: Most dots in a line of TOML. For a key of many parts (``a.a.a = 1``), the
#: parser needs time and memory by the square of their number: one of 100 KB
#: takes gigabytes.
MAX_DOTS = 100

#: Longest error text taken over from a parser or a validator.
MAX_ERROR_LENGTH = 300


class SourceFile(Protocol):
    """
    One file of a source.
    """

    @property
    def path(self) -> str:
        """Where it is in the source, with ``/`` between the parts."""

    @property
    def sha256(self) -> str:
        """The hash of its content, in hexadecimal digits."""

    @property
    def size(self) -> int:
        """The number of bytes of its content."""

    def open(self) -> BinaryIO:
        """Return its content as a stream, which the caller closes."""


#: The files of a source by folder and name. The folder of a file at the top
#: is the empty string.
type Folders = Mapping[str, Mapping[str, SourceFile]]


def by_folder(files: Iterable[SourceFile]) -> Folders:
    """Return *files* by folder and name."""
    folders: dict[str, dict[str, SourceFile]] = defaultdict(dict)
    for file in files:
        folder, _, name = file.path.rpartition("/")
        folders[folder][name] = file
    return dict(folders)


@dataclass(frozen=True)
class _BeyondLimit:
    """A :class:`SourceFile` of which only the place counts."""

    path: str
    sha256: str
    size: int

    def open(self) -> BinaryIO:
        raise UnreadableFileError(
            f"comes after the first {MAX_PARSED_BYTES // 1024**2} MB of TOML, "
            f"JSON and YAML in the source"
        )


def limit_parsed(folders: Folders) -> Folders:
    """
    Return the files of a source, of which those that do not fit into
    :data:`MAX_PARSED_BYTES` any more, in the order of their paths, cannot be
    read.
    """
    parsed = sorted(
        (
            file
            for files in folders.values()
            for name, file in files.items()
            if name in _PARSED and file.size <= MAX_FILE_BYTES
        ),
        key=lambda file: path_order(file.path),
    )
    sizes = accumulate(file.size for file in parsed)
    beyond = {
        file.path
        for file, size in zip(parsed, sizes, strict=True)
        if size > MAX_PARSED_BYTES
    }
    return {
        folder: {
            name: _BeyondLimit(file.path, file.sha256, file.size)
            if file.path in beyond
            else file
            for name, file in files.items()
        }
        for folder, files in folders.items()
    }


def path_order(path: str) -> list[str]:
    """Return the key that sorts paths folder by folder: ``a/x`` comes before
    ``a-b/x``."""
    return path.split("/")


def named(folders: Folders, name: str) -> list[SourceFile]:
    """Return the files called *name* in any folder, ordered by path."""
    found = [files[name] for files in folders.values() if name in files]
    return sorted(found, key=lambda file: path_order(file.path))


class UnreadableFileError(ValueError):
    """A file of a catalog that cannot be read or parsed; the message says
    why, without the name of the file."""


def clipped(text: str, limit: int = MAX_ERROR_LENGTH) -> str:
    """Return *text*, cut to *limit* characters: messages may quote what
    somebody wrote into a file."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def read_bytes(file: SourceFile) -> bytes:
    """Return the content of a file."""
    with file.open() as stream:
        return stream.read()


def read_text(file: SourceFile) -> str:
    """
    Return the text of a described file.

    :raises UnreadableFileError: If it is larger than :data:`MAX_FILE_BYTES`,
        no UTF-8 or cannot be read.
    """
    try:
        if file.size > MAX_FILE_BYTES:
            raise UnreadableFileError(
                f"is larger than {MAX_FILE_BYTES // 1024} KB"
            )
        data = read_bytes(file)
    except OSError as exc:
        raise UnreadableFileError(
            f"cannot be read: {exc.strerror or 'input/output error'}"
        ) from exc
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UnreadableFileError("is not UTF-8 text") from exc


def parse_toml(text: str) -> dict[str, Any]:
    """
    Parse TOML.

    :raises UnreadableFileError: If *text* is no valid TOML, holds a number
        Python refuses, is nested deeper than :data:`MAX_NESTING`, or has more
        than :data:`MAX_DOTS` in a line.
    """
    if any(line.count(".") > MAX_DOTS for line in text.split("\n")):
        raise UnreadableFileError(f"has a line with more than {MAX_DOTS} dots")
    return _parse(text, tomllib.loads, "TOML")


def parse_json(text: str) -> Any:
    """
    Parse JSON.

    :raises UnreadableFileError: As for :func:`parse_toml`.
    """
    return _parse(text, json.loads, "JSON")


def _parse(text: str, parse: Callable[[str], Any], kind: str) -> Any:
    try:
        parsed = parse(text)
    except RecursionError as exc:
        raise UnreadableFileError("is nested too deeply") from exc
    except ValueError as exc:
        raise UnreadableFileError(
            f"is not valid {kind}: {clipped(str(exc))}"
        ) from exc
    # Whatever uses the values (repr, the JSON encoder) recurses as well.
    level = [parsed]
    for _ in range(MAX_NESTING):
        level = [
            child
            for value in level
            if isinstance(value, dict | list)
            for child in (value.values() if isinstance(value, dict) else value)
        ]
        if not level:
            return parsed
    raise UnreadableFileError("is nested too deeply")


def read_prose(file: SourceFile, errors: str = "strict") -> str:
    """
    Return the text of a Markdown file of any size, with ``\\n`` at the end of
    each line.

    :param errors: What to do about bytes that are no UTF-8, as for
        :meth:`bytes.decode`.
    :raises UnicodeDecodeError: If it is no UTF-8 and *errors* is ``strict``.
    :raises OSError: If the file cannot be read.
    """
    with io.TextIOWrapper(file.open(), "utf-8", errors) as stream:
        return stream.read()


__all__ = [
    "MAX_FILE_BYTES",
    "MAX_PARSED_BYTES",
    "Folders",
    "SourceFile",
    "UnreadableFileError",
    "by_folder",
    "clipped",
    "limit_parsed",
    "named",
    "parse_json",
    "parse_toml",
    "path_order",
    "read_bytes",
    "read_prose",
    "read_text",
]
