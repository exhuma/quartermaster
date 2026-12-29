"""
Reading the small files a kit catalog is described with.

``catalog.toml``, ``index.toml`` and ``applicability.json`` are written by
people the server cannot trust with other people's requests: what is in
one space is read while the people of another are served. A parser fails in
more ways than its own error (a deeply nested file exhausts the stack, a
number of thousands of digits is refused by Python itself), so everything that
can go wrong here ends in one :class:`UnreadableFileError` with a short message.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

#: Most bytes a described file may have. Real ones have a few thousand, and
#: they are parsed on every request.
MAX_FILE_BYTES = 256 * 1024

#: Most tables and lists inside each other. Real files need three.
MAX_NESTING = 32

#: Longest error text taken over from a parser or a validator.
MAX_ERROR_LENGTH = 300


class UnreadableFileError(ValueError):
    """A file of a catalog that cannot be read or parsed; the message says
    why, without the name of the file."""


def clipped(text: str, limit: int = MAX_ERROR_LENGTH) -> str:
    """Return *text*, cut to *limit* characters: messages may quote what
    somebody wrote into a file."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def read_text(path: Path) -> str:
    """
    Return the text of a described file.

    :raises UnreadableFileError: If it is larger than :data:`MAX_FILE_BYTES`,
        no UTF-8 or cannot be read.
    """
    try:
        with path.open("rb") as file:
            data = file.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise UnreadableFileError(
            f"cannot be read: {exc.strerror or 'input/output error'}"
        ) from exc
    if len(data) > MAX_FILE_BYTES:
        raise UnreadableFileError(f"is larger than {MAX_FILE_BYTES // 1024} KB")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UnreadableFileError("is not UTF-8 text") from exc


def parse_toml(text: str) -> dict[str, Any]:
    """
    Parse TOML.

    :raises UnreadableFileError: If *text* is no valid TOML, holds a number
        Python refuses, or is nested deeper than :data:`MAX_NESTING`.
    """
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


def is_text(path: Path) -> bool:
    """
    Return whether the file at *path* is UTF-8.

    It is read once, and again when its size, time or inode changes: kit
    sections are checked on every load of a kit.

    :raises OSError: If the file cannot be read.
    """
    stat = path.stat()
    return _is_text(path, stat.st_size, stat.st_mtime_ns, stat.st_ino)


@lru_cache(maxsize=16384)
def _is_text(path: Path, _size: int, _mtime_ns: int, _inode: int) -> bool:
    try:
        path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


__all__ = [
    "MAX_FILE_BYTES",
    "UnreadableFileError",
    "clipped",
    "is_text",
    "parse_json",
    "parse_toml",
    "read_text",
]
