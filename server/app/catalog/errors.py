"""
What can go wrong when somebody asks for a kit or a prompt.

The kits (:mod:`app.kits`) and the prompts (:mod:`app.prompt_catalog`) have
errors of their own below these, and the REST API answers by the ones here.
"""

from __future__ import annotations

from collections.abc import Sequence


class CatalogNotFoundError(Exception):
    """Raised when a requested catalog entry (or a part of one) is missing."""


class CatalogValidationError(Exception):
    """Raised when the content of a catalog entry is invalid."""


class AmbiguousNameError(ValueError):
    """
    Raised for a bare name that several of the caller's spaces use.

    :param name: The name that was asked for.
    :param candidates: What to call them instead. All of them are visible to
        the caller, so the message gives nothing away.
    """

    def __init__(self, name: str, candidates: Sequence[str]) -> None:
        super().__init__(
            f"{name!r} is ambiguous, several spaces have it: use one of "
            f"{', '.join(candidates)}"
        )
        self.name = name
        self.candidates = tuple(candidates)
