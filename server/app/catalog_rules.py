"""
The rules file of a kit layer: ``catalog.toml``.

Every kit layer may hold a ``catalog.toml`` at its root, company-wide
layers and teams' layers alike::

    mandatory = ["brand-colours", "programming/accessibility"]

    [offer]
    ux-principles = 2026-12-23

    [subscribe]
    "programming/accessibility" = "v1"

    [domains.software-development]
    description = "Writing and shipping software."

* ``mandatory``: kit addresses (``name`` or ``team/name``) the layer's
  audience must always be pointed at.
* ``offer``: the layer's *own* kits other teams may subscribe to, each with
  the day it was offered. An offer alone gives nobody the kit.
* ``subscribe``: the kits of other teams this team's agents get as well, by
  address (``team/name``), each with the major version they follow. It counts
  while the other team offers the kit (:mod:`app.visibility`).
* ``offer`` and ``subscribe`` are ignored in a company-wide layer, with a
  problem.
* ``domains``: the domain registry (:mod:`app.domains`); one
  ``[domains.<id>]`` table with a ``description`` per domain.

Reading never raises to serving code. A malformed part is treated as empty
and described in the returned problems, each naming the layer, and a file
that cannot be parsed (no valid TOML, larger than 256 KB, nested too deeply) is
empty as a whole: it is read while other teams are served, so nothing in it may
break their requests. The reading fails closed: a malformed ``offer``
offers nothing and a malformed ``subscribe`` subscribes to nothing.

Writing (:func:`update_rules`) edits the file under an exclusive lock and
replaces it atomically. It refuses a file it cannot parse, so it never
overwrites what it does not understand. Only the entries that change are
touched (with ``tomlkit``): comments, order and formatting of the rest stay.
The edited text is read back before it is written, so a flaw in the editing
can make a change fail but never damage the file.
"""

from __future__ import annotations

import fcntl
import os
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import tomlkit
from tomlkit.items import Array, Table

from app.catalog_files import (
    MAX_FILE_BYTES,
    UnreadableFileError,
    clipped,
    parse_toml,
    read_text,
)
from app.domain_ids import validate_domain_id
from app.storage.catalog_writes import atomic_write_text
from app.storage.kit_writes import validate_kit_name, validate_version

if TYPE_CHECKING:
    from app.config import KitLayerConfig

#: The rules file at the root of a kit layer.
CATALOG_FILENAME = "catalog.toml"

_TEAM_ID_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_KNOWN_KEYS = frozenset({"mandatory", "offer", "subscribe", "domains"})
#: The parts only a team's layer may have: tables with one line per kit.
_TEAM_TABLES = ("offer", "subscribe")


def validate_team_id(value: Any, where: str) -> str:
    """
    Check that *value* is a team id: a lowercase kebab-case layer name.

    :param value: The candidate id.
    :param where: What holds the id, for the error message.
    :returns: *value*.
    :raises ValueError: If *value* is not lowercase letters and digits in
        hyphen-separated words (so it never contains ``/``).
    """
    if not isinstance(value, str) or not _TEAM_ID_PATTERN.fullmatch(value):
        raise ValueError(
            f"{where} has an invalid team id {value!r}: use lowercase "
            f"letters and digits in words joined by single hyphens"
        )
    return value


def validate_address(value: Any, where: str) -> str:
    """
    Check that *value* is a kit address: ``name`` or ``team/name``.

    :param value: The candidate address.
    :param where: What holds the address, for the error message.
    :returns: *value*.
    :raises ValueError: If it is neither a kit name nor a team id and a kit
        name joined by one ``/``.
    """
    if not isinstance(value, str):
        raise ValueError(f"{where} has an invalid kit address {value!r}")
    team, slash, name = value.rpartition("/")
    try:
        if slash:
            validate_team_id(team, where)
        validate_kit_name(name)
    except ValueError as exc:
        raise ValueError(
            f"{where} has an invalid kit address {value!r}: use 'name' or "
            f"'team/name' in lowercase kebab-case"
        ) from exc
    return value


@dataclass(frozen=True)
class CatalogRules:
    """
    The parsed rules of one layer.

    :param mandatory: Kit addresses, in file order, without duplicates.
    :param offer: Own kit name -> the day it was offered (read-only view).
    :param subscribe: ``team/name`` of another team's kit -> the major
        version followed, e.g. ``v1`` (read-only view).
    :param domains: Domain id -> description (read-only view).
    """

    mandatory: tuple[str, ...] = ()
    offer: Mapping[str, date] = field(
        default_factory=lambda: MappingProxyType({})
    )
    subscribe: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    domains: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )


def read_rules(
    root: Path, *, layer: str, company_wide: bool
) -> tuple[CatalogRules, list[str]]:
    """
    Read the ``catalog.toml`` at the root of one layer.

    :param root: The layer root.
    :param layer: The layer's name, for the problems.
    :param company_wide: Whether the layer is company-wide (has no role):
        its ``offer`` and ``subscribe`` are ignored.
    :returns: ``(rules, problems)``: what could be read (everything empty
        when there is no file) and one message per ignored part, naming
        the layer.
    """
    path = root / CATALOG_FILENAME
    try:
        raw = parse_toml(_text(path))
    except UnreadableFileError as exc:
        return CatalogRules(), [_problem(layer, f"is ignored: it {exc}")]
    return _parse(raw, layer, company_wide)


def _text(path: Path) -> str:
    return read_text(path) if os.path.isfile(path) else ""


def _problem(layer: str, what: str) -> str:
    return f"{CATALOG_FILENAME} of layer {layer!r} {clipped(what)}"


def _parse(
    raw: dict[str, Any], layer: str, company_wide: bool
) -> tuple[CatalogRules, list[str]]:
    problems: list[str] = []

    def part[T](name: str, parse: Callable[[Any], T], empty: T) -> T:
        if name not in raw:
            return empty
        try:
            return parse(raw[name])
        except ValueError as exc:
            problems.append(_problem(layer, f"ignores '{name}': {exc}"))
            return empty

    mandatory: tuple[str, ...] = part("mandatory", _parse_mandatory, ())
    offer: dict[str, date] = part("offer", _parse_offer, {})
    subscribe: dict[str, str] = part("subscribe", _parse_subscribe, {})
    domains: dict[str, str] = part("domains", _parse_domains, {})
    if company_wide:
        for name, entries in (("offer", offer), ("subscribe", subscribe)):
            if entries:
                problems.append(
                    _problem(layer, f"ignores '{name}': it is for teams only")
                )
        offer, subscribe = {}, {}
    unknown = sorted(set(raw) - _KNOWN_KEYS)
    if unknown:
        problems.append(
            _problem(layer, f"ignores unknown keys: {', '.join(unknown)}")
        )
    rules = CatalogRules(
        mandatory,
        MappingProxyType(offer),
        MappingProxyType(subscribe),
        MappingProxyType(domains),
    )
    return rules, problems


def _parse_mandatory(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError("must be a list of kit addresses")
    addresses = [validate_address(v, "'mandatory'") for v in value]
    return tuple(dict.fromkeys(addresses))


def _parse_offer(value: Any) -> dict[str, date]:
    if not isinstance(value, dict):
        raise ValueError("must be a table of kit name = day")
    for name, day in value.items():
        _check_kit_name(name)
        if not isinstance(day, date) or isinstance(day, datetime):
            raise ValueError(
                f"{name!r} must be the day it was offered, without quotes, "
                f"like 2026-12-23"
            )
    return dict(value)


def _check_kit_name(name: str) -> None:
    try:
        validate_kit_name(name)
    except ValueError as exc:
        raise ValueError(f"{name!r} is not a kit name") from exc


def _parse_subscribe(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError('must be a table of "team/name" = "v1"')
    for address, major in value.items():
        if "/" not in validate_address(address, "'subscribe'"):
            raise ValueError(
                f"{address!r} must name another team's kit as 'team/name'"
            )
        try:
            validate_version(major if isinstance(major, str) else "")
        except ValueError as exc:
            raise ValueError(
                f"{address!r} needs a major version like 'v1', not {major!r}"
            ) from exc
    return dict(value)


def _parse_domains(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError("must be a table of domains")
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


def company_mandatory(layers: Iterable[KitLayerConfig]) -> frozenset[str]:
    """
    Return the kits that are mandatory for everyone.

    Those are the bare kit names in the ``mandatory`` lists of the
    company-wide layers among *layers*. Problems in the files are not
    reported here (:func:`read_rules` does that).

    :param layers: Configured kit layers (not a caller's private overlay).
    """
    names: set[str] = set()
    for layer in layers:
        if layer.company_wide:
            rules, _ = read_rules(
                layer.path, layer=layer.name, company_wide=True
            )
            names.update(a for a in rules.mandatory if "/" not in a)
    return frozenset(names)


# ---------------------------------------------------------------------------
# Changing the rules (pure)
# ---------------------------------------------------------------------------


def add_mandatory(rules: CatalogRules, address: str) -> CatalogRules:
    """
    Return *rules* with *address* mandatory (a no-op when it already is).

    :raises ValueError: If *address* is not ``name`` or ``team/name``.
    """
    validate_address(address, "mandatory entry")
    if address in rules.mandatory:
        return rules
    return replace(rules, mandatory=(*rules.mandatory, address))


def remove_mandatory(rules: CatalogRules, address: str) -> CatalogRules:
    """Return *rules* without *address* (a no-op when it is not there)."""
    return replace(
        rules, mandatory=tuple(a for a in rules.mandatory if a != address)
    )


def set_offer(rules: CatalogRules, kit: str, day: date | None) -> CatalogRules:
    """
    Return *rules* with *kit* offered since *day*.

    :param rules: The layer's rules.
    :param kit: One of the layer's own kits.
    :param day: ``None`` withdraws the offer (a no-op when there is none).
    :raises ValueError: If *kit* is not a kit name.
    """
    validate_kit_name(kit)
    return replace(rules, offer=_with(rules.offer, kit, day))


def set_subscription(
    rules: CatalogRules, address: str, major: str | None
) -> CatalogRules:
    """
    Return *rules* with a subscription to the kit at *address*.

    :param rules: The layer's rules.
    :param address: A kit of another team, ``team/name``.
    :param major: The major version to follow; ``None`` ends the subscription
        (a no-op when there is none).
    """
    return replace(rules, subscribe=_with(rules.subscribe, address, major))


def _with[T](
    table: Mapping[str, T], key: str, value: T | None
) -> Mapping[str, T]:
    changed = {k: v for k, v in table.items() if k != key or value is not None}
    if value is not None:
        changed[key] = value
    return MappingProxyType(changed)


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def _edited(text: str, new: CatalogRules) -> str:
    """Return the ``catalog.toml`` *text* changed to hold the ``mandatory``,
    ``offer`` and ``subscribe`` of *new*."""
    doc = tomlkit.parse(text)
    if "mandatory" in doc:
        _edit_array(doc.item("mandatory"), new.mandatory)
        edited = tomlkit.dumps(doc)
    elif new.mandatory:
        # At the very top: tomlkit would put it between the first table and
        # the comment above that table.
        head = tomlkit.dumps({"mandatory": list(new.mandatory)})
        edited = f"{head}\n{text}" if text else head
    else:
        edited = text
    for name in _TEAM_TABLES:
        edited = _edit_table(edited, name, getattr(new, name))
    return edited


def _edit_array(array: Any, wanted: tuple[str, ...]) -> None:
    """Remove and append entries so that *array* holds *wanted*."""
    assert isinstance(array, Array)
    present = [str(entry) for entry in array]
    for i in reversed(range(len(present))):
        if present[i] not in wanted:
            del array[i]
    for entry in wanted:
        if entry not in present:
            array.append(entry)


def _edit_table(text: str, name: str, wanted: Mapping[str, Any]) -> str:
    """Return *text* with its table *name* changed to *wanted*."""
    doc = tomlkit.parse(text)
    if name not in doc:
        if not wanted:
            return text
        doc[name] = dict(wanted)
        return tomlkit.dumps(doc)
    table: Any = doc.item(name)
    for key in list(table):
        if key not in wanted:
            del table[key]
        elif table[key] != wanted[key]:
            table[key] = wanted[key]
    new = {k: v for k, v in wanted.items() if k not in table}
    if not isinstance(table, Table):  # inline, or spread over the file
        table.update(new)
        return tomlkit.dumps(doc)
    before = table.as_string()
    table.update(new)
    after = table.as_string()
    edited = tomlkit.dumps(doc)
    # Blank lines and comments at the end of the table head the next one:
    # move the new kits, which tomlkit put below them, above.
    tail = _trailing_comments(before)
    if not (new and tail and after.startswith(before)):
        return edited  # nothing new, or in the right place already
    added = after.removeprefix(before)
    return edited.replace(after, before.removesuffix(tail) + added + tail, 1)


def _trailing_comments(table: str) -> str:
    """Return the blank and comment lines that end the text of a table."""
    lines = table.splitlines(keepends=True)
    end = len(lines)
    while end and lines[end - 1].lstrip()[:1] in ("", "#"):
        end -= 1
    return "".join(lines[end:])


def _says(text: str, rules: CatalogRules, before: Mapping[str, Any]) -> bool:
    """Return whether *text* holds *rules*, and *before* in all the rest."""
    try:
        after = parse_toml(text)
    except UnreadableFileError:
        return False
    known = {k: v for k, v in after.items() if k in _KNOWN_KEYS}
    found, problems = _parse(known, "", company_wide=False)
    edited = ("mandatory", *_TEAM_TABLES)
    return (
        not problems
        and set(found.mandatory) == set(rules.mandatory)
        and found.offer == rules.offer
        and found.subscribe == rules.subscribe
        and {k: v for k, v in after.items() if k not in edited}
        == {k: v for k, v in before.items() if k not in edited}
    )


def update_rules(
    root: Path, change: Callable[[CatalogRules], CatalogRules]
) -> CatalogRules:
    """
    Apply *change* to the ``catalog.toml`` of the layer at *root*.

    The read, the change and the write happen under an exclusive lock on
    the layer root (``flock``, so it also holds across server processes),
    and the file is replaced atomically. Only ``mandatory``, ``offer``
    and ``subscribe`` are written from the result of *change*. Everything else
    in the file stays as it is, comments included.

    The lock is advisory: it serialises writers that go through this
    function, not a person editing the file on the side.

    :param root: The layer root; a missing file counts as empty.
    :param change: Maps the current rules to the new ones (see
        :func:`add_mandatory`, :func:`remove_mandatory`,
        :func:`set_offer`, :func:`set_subscription`).
    :returns: The rules as written.
    :raises ValueError: If the existing file cannot be parsed, one of its
        parts is malformed, or the change would make it larger than a rules
        file may be: it is left untouched.
    :raises RuntimeError: If the edited text does not say what it should;
        the file is left untouched.
    """
    path = root / CATALOG_FILENAME
    fd = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            text = _text(path)
            raw = parse_toml(text)
        except UnreadableFileError as exc:
            raise ValueError(f"{CATALOG_FILENAME} {exc}") from exc
        known = {k: v for k, v in raw.items() if k in _KNOWN_KEYS}
        rules, problems = _parse(known, root.name, company_wide=False)
        if problems:
            raise ValueError(
                f"{CATALOG_FILENAME} is malformed, not changed: "
                + "; ".join(problems)
            )
        new = change(rules)
        if new != rules:
            edited = _edited(text, new)
            if len(edited.encode()) > MAX_FILE_BYTES:
                raise ValueError(
                    f"{CATALOG_FILENAME} not changed: it would be larger "
                    f"than {MAX_FILE_BYTES // 1024} KB"
                )
            if not _says(edited, new, raw):
                raise RuntimeError(
                    f"{CATALOG_FILENAME} not changed: the edited file would "
                    f"not hold the intended rules"
                )
            atomic_write_text(path, edited)
        return new
    finally:
        os.close(fd)


__all__ = [
    "CATALOG_FILENAME",
    "CatalogRules",
    "add_mandatory",
    "company_mandatory",
    "read_rules",
    "remove_mandatory",
    "set_offer",
    "set_subscription",
    "update_rules",
    "validate_address",
    "validate_team_id",
]
