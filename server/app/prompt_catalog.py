"""
The files of prompts: reusable instruction texts for agents.

A prompt is a single Markdown file, ``prompts/<name>.md``, holding an optional
frontmatter block (``title``/``description``) followed by a body. Unlike kits,
prompts have no versions and no sections: the whole file is the content.

They are something else than the templates of :mod:`app.prompts`, which come
with the server.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.catalog.errors import CatalogNotFoundError, CatalogValidationError
from app.catalog_files import (
    Folders,
    SourceFile,
    UnreadableFileError,
    clipped,
    path_order,
    read_text,
)


class PromptNotFoundError(CatalogNotFoundError):
    """
    Raised when a requested prompt name does not match any known prompt.

    :param name: The prompt name that was requested.
    """

    def __init__(self, name: str) -> None:
        super().__init__(f"Prompt not found: {name!r}")
        self.name = name


class PromptValidationError(CatalogValidationError):
    """Raised when the content of a prompt file is invalid."""


# Prompt file basenames: lowercase words joined by single hyphens, matching
# the kit-name convention (e.g. "release-checklist").
PROMPT_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

# The only frontmatter keys this hand-rolled parser recognizes. Anything
# else is a hard validation error — fail fast rather than silently drop
# unknown metadata (like :mod:`app.kit_index`).
_ALLOWED_FRONTMATTER_KEYS = {"title", "description"}


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """
    Parse an optional leading frontmatter block, returning ``(meta, body)``.

    A file with no leading ``---`` line has no frontmatter: ``({}, text)``
    is returned unchanged (body-only content is valid). A leading ``---``
    starts a frontmatter block that must close with another ``---`` line;
    each line inside is a flat ``key: value`` pair restricted to
    :data:`_ALLOWED_FRONTMATTER_KEYS`.

    :param text: Raw file content.
    :returns: ``(meta, body)`` where *meta* has only recognized keys.
    :raises PromptValidationError: If the frontmatter block never closes,
        contains a line with no ``:``, or an unrecognized key.
    """
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, text

    end_idx: int | None = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise PromptValidationError(
            "Frontmatter block is not closed with a '---' line"
        )

    meta: dict[str, str] = {}
    for line in lines[1:end_idx]:
        if not line.strip():
            continue
        if ":" not in line:
            raise PromptValidationError(
                f"Malformed frontmatter line (expected 'key: value'): {line!r}"
            )
        key, _, value = line.partition(":")
        key = key.strip()
        if key not in _ALLOWED_FRONTMATTER_KEYS:
            raise PromptValidationError(
                f"Unknown frontmatter key {key!r}; expected one of "
                f"{sorted(_ALLOWED_FRONTMATTER_KEYS)}"
            )
        meta[key] = value.strip()

    body = "\n".join(lines[end_idx + 1 :])
    return meta, body


@dataclass(frozen=True)
class PromptText:
    """
    What a prompt file holds.

    :param title: Frontmatter ``title``, or ``""`` if absent.
    :param description: Frontmatter ``description``, or ``""`` if absent.
    :param body: The instructions.
    """

    title: str
    description: str
    body: str


class PromptFile:
    """
    One prompt of a source. It is read at once, and never changes.
    """

    def __init__(self, file: SourceFile) -> None:
        """
        :param file: The Markdown file, named like the prompt.
        """
        self.path = file.path
        self.name = PurePosixPath(file.path).stem
        self._text: PromptText | None = None
        self._broken = ""
        try:
            meta, body = _parse_frontmatter(read_text(file))
        except UnreadableFileError as exc:
            self._broken = f"The file {exc}"
        except PromptValidationError as exc:
            self._broken = str(exc)
        else:
            self._text = PromptText(
                meta.get("title", ""), meta.get("description", ""), body
            )

    @property
    def text(self) -> PromptText:
        """
        The parsed file.

        :raises PromptValidationError: If it cannot be read, or its
            frontmatter is malformed.
        """
        if self._text is None:
            raise PromptValidationError(self._broken)
        return self._text

    @property
    def error(self) -> str | None:
        """Why the prompt cannot be served, ``None`` if it can."""
        return None if self._text else clipped(self._broken)


def find_prompts(folders: Folders) -> Iterator[PromptFile]:
    """
    Yield the prompts in any ``prompts`` folder of a source, ordered by path.

    Files whose names are not those of prompts, such as ``README.md``, are
    left out. Two prompts can have the same name.
    """
    found = [
        file
        for folder, files in folders.items()
        if folder.rpartition("/")[2] == "prompts"
        for name, file in files.items()
        if name.endswith(".md")
        and PROMPT_NAME.fullmatch(name.removesuffix(".md"))
    ]
    for file in sorted(found, key=lambda file: path_order(file.path)):
        yield PromptFile(file)
