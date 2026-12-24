"""
Domain ids: the names of catalog domains (:mod:`app.domains`).

A domain id is lowercase kebab-case, at most 64 characters. Ids appear in
a layer's ``catalog.toml`` and in the ``domains`` field of a kit major's
``instructions/index.toml``. This module only checks them; it imports
nothing from the application, so the kit loader (:mod:`app.kits`), the
domain registry and the kit write path can all use it.
"""

from __future__ import annotations

import re
from typing import Any

_DOMAIN_ID_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_MAX_DOMAIN_ID_LENGTH = 64


def validate_domain_id(value: Any, where: str) -> str:
    """
    Check that *value* is a domain id: lowercase kebab-case.

    :param value: The candidate id.
    :param where: What holds the id, for the error message.
    :returns: *value*.
    :raises ValueError: If *value* is not 1-64 lowercase letters and digits
        in hyphen-separated words.
    """
    if (
        not isinstance(value, str)
        or len(value) > _MAX_DOMAIN_ID_LENGTH
        or not _DOMAIN_ID_PATTERN.fullmatch(value)
    ):
        raise ValueError(
            f"{where} has an invalid domain id {value!r}: use lowercase "
            f"letters and digits in words joined by single hyphens"
        )
    return value


def coerce_domain_ids(raw: Any, *, kit_name: str) -> tuple[str, ...]:
    """
    Validate the optional ``domains`` field of a kit's ``index.toml``.

    :param raw: Raw field value.
    :param kit_name: Kit directory name (for error messages).
    :returns: The domain ids in index order.
    :raises ValueError: If the field is not a list of unique domain ids.
    """
    where = f"Index for kit {kit_name!r}: field 'domains'"
    if not isinstance(raw, list):
        raise ValueError(f"{where} must be a list of domain ids")
    ids = tuple(validate_domain_id(value, where) for value in raw)
    if len(set(ids)) != len(ids):
        raise ValueError(f"{where} lists a domain more than once")
    return ids


__all__ = ["coerce_domain_ids", "validate_domain_id"]
