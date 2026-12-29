"""
The rules file of a kit catalog: ``catalog.toml``.

A repository of kits may hold it in any folder::

    mandatory = ["brand-colours", "accessibility"]

    [offer]
    ux-principles = 2026-12-23

    [domains.software-development]
    description = "Writing and shipping software."

* ``mandatory``: kits that everybody who gets the catalog's kits must always
  be pointed at.
* ``offer``: kits that others may take, each with the day it was offered, or
  ``offer = "all"`` above the tables: every kit of the space, now and later.
  An offer alone gives nobody the kit.
* ``domains``: what the kits are made for (:mod:`app.domain_matching`); one
  ``[domains.<id>]`` table with a ``description`` per domain.

Reading never raises to serving code. A malformed part is treated as empty
and described in the returned problems. A file that cannot be parsed (no valid
TOML, larger than 256 KB, nested too deeply, beyond the limit for the whole
source) is empty as a whole.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from types import MappingProxyType
from typing import Any

from app.catalog_files import (
    SourceFile,
    UnreadableFileError,
    clipped,
    parse_toml,
    read_text,
)
from app.domain_ids import validate_domain_id
from app.kit_index import is_kit_name

CATALOG_FILENAME = "catalog.toml"

_KNOWN_KEYS = frozenset({"mandatory", "offer", "domains"})

#: Offers every kit, in place of a table.
_ALL = "all"


@dataclass(frozen=True)
class CatalogRules:
    """
    The parsed rules of one file.

    :param mandatory: Kit names, in file order, without duplicates.
    :param offer: Kit name -> the day it was offered (read-only view).
    :param offers_all: Whether every kit of the space is offered.
    :param domains: Domain id -> description (read-only view).
    """

    mandatory: tuple[str, ...] = ()
    offer: Mapping[str, date] = field(
        default_factory=lambda: MappingProxyType({})
    )
    domains: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    offers_all: bool = False


def read_rules(file: SourceFile) -> tuple[CatalogRules, list[str]]:
    """
    Read one ``catalog.toml``.

    :param file: The file.
    :returns: ``(rules, problems)``: what could be read, and one message per
        ignored part, without the name of the file.
    """
    try:
        raw = parse_toml(read_text(file))
    except UnreadableFileError as exc:
        return CatalogRules(), [f"the file is ignored: it {exc}"]
    problems: list[str] = []

    def part[T](name: str, parse: Callable[[Any], T], empty: T) -> T:
        if name not in raw:
            return empty
        try:
            return parse(raw[name])
        except ValueError as exc:
            problems.append(clipped(f"'{name}' is ignored: {exc}"))
            return empty

    mandatory: tuple[str, ...] = part("mandatory", _parse_mandatory, ())
    offers_all = raw.get("offer") == _ALL
    offer: dict[str, date] = (
        {} if offers_all else part("offer", _parse_offer, {})
    )
    domains: dict[str, str] = part("domains", _parse_domains, {})
    if misplaced := _keys_in_tables(raw.get("domains")):
        problems.append(
            f"{', '.join(misplaced)} below a [domains.…] table belongs to "
            f"this table and has no effect: move it above the first table"
        )
    unknown = sorted(set(raw) - _KNOWN_KEYS)
    if unknown:
        problems.append(
            clipped(f"unknown keys are ignored: {', '.join(unknown)}")
        )
    rules = CatalogRules(
        mandatory,
        MappingProxyType(offer),
        MappingProxyType(domains),
        offers_all,
    )
    return rules, problems


def _parse_mandatory(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError("it must be a list of kit names")
    for name in value:
        _check_kit_name(name)
    return tuple(dict.fromkeys(value))


def _parse_offer(value: Any) -> dict[str, date]:
    if not isinstance(value, dict):
        raise ValueError('it must be "all" or a table of kit name = day')
    for name, day in value.items():
        _check_kit_name(name)
        if not isinstance(day, date) or isinstance(day, datetime):
            raise ValueError(
                f"{name!r} must be the day it was offered, without quotes, "
                f"like 2026-12-23"
            )
    return dict(value)


def _keys_in_tables(domains: Any) -> list[str]:
    """Return the keys for the whole file that somebody wrote below a
    ``[domains.<id>]`` table, where TOML makes them a part of it."""
    tables = domains.values() if isinstance(domains, dict) else ()
    keys = {key for table in tables if isinstance(table, dict) for key in table}
    return sorted(repr(key) for key in keys & {"mandatory", "offer"})


def _check_kit_name(name: Any) -> None:
    if not isinstance(name, str) or not is_kit_name(name):
        raise ValueError(f"{name!r} is not the name of a kit in the same space")


def _parse_domains(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError("it must be a table of domains")
    declared: dict[str, str] = {}
    for domain_id, entry in value.items():
        validate_domain_id(domain_id, "'domains'")
        description = (
            entry.get("description") if isinstance(entry, dict) else ""
        )
        if not isinstance(description, str) or not description.strip():
            raise ValueError(
                f"domain {domain_id!r} needs a non-empty 'description'"
            )
        declared[domain_id] = description.strip()
    return declared


__all__ = ["CATALOG_FILENAME", "CatalogRules", "read_rules"]
