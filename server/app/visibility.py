"""
Which kits and prompts a caller may see, and what they are called.

This module is the one place that decides it; every surface (MCP tools, skill
resources, REST, search, metrics) asks a :class:`VisibleCatalog`. What is not
in it does not exist for the caller, so callers of this module must answer for
it exactly as for a made-up name.

Visible are the kits and prompts of the spaces in which the caller has the
permission ``read``, as a member or through a role. Being an admin, or managing
a space, shows nothing by itself.

``space/name`` always addresses a kit. The bare ``name`` works as long as one
visible kit has it; otherwise the answer names the candidates
(:class:`~app.catalog.errors.AmbiguousNameError`). Lists show the shortest
address that works for the caller (:attr:`Entry.address`). The same holds for
prompts.

A request asks for its catalog once and hands it on, so that all of its answer
comes from one state of the spaces.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from sqlalchemy.orm import Session

from app.catalog.errors import AmbiguousNameError
from app.catalog_folder import CatalogFolder, SpaceCatalog
from app.config import get_settings
from app.database import get_engine
from app.identity import current_principal
from app.kit_index import Kit
from app.prompt_catalog import PromptFile
from app.spaces.content import visible_spaces


@dataclass(frozen=True)
class Entry:
    """
    One kit or prompt in a caller's catalog.

    :param name: Its name in its space.
    :param space: The address of the space; empty for a plain folder, which
        the tools for kit authors read.
    :param address: What the caller's listings call it: ``name`` when no other
        visible one has it, else ``space/name``.
    """

    name: str
    space: str
    address: str

    @property
    def key(self) -> str:
        """
        ``space/name``: the same for every caller, for records and caches.
        """
        return _key(self.space, self.name)

    @property
    def names(self) -> dict[str, str]:
        """What the REST API calls it."""
        return {
            "name": self.name,
            "space": self.space,
            "address": self.address,
        }


@dataclass(frozen=True)
class VisibleKit(Entry):
    """
    One kit in a caller's catalog.

    :param kit: Its files.
    :param mandatory: Whether its space points everybody at it.
    """

    kit: Kit
    mandatory: bool

    def pin(self, pins: Mapping[str, str]) -> str | None:
        """
        Return the caller's pin of the kit.

        A pin to a bare name that is ambiguous means no kit in particular, so
        it counts for none (:meth:`VisibleCatalog.ambiguous`).
        """
        return pins.get(self.key) or pins.get(self.address)

    def rule[T](self, by_name: Mapping[str, T]) -> T | None:
        """
        Return the operator's rule about the kit.

        The operator means every kit of a name by its bare name, and one of
        them by ``space/name``, which comes first.
        """
        return by_name.get(self.key) or by_name.get(self.name)


@dataclass(frozen=True)
class VisiblePrompt(Entry):
    """
    One prompt in a caller's catalog.

    :param prompt: Its file.
    """

    prompt: PromptFile


@dataclass(frozen=True)
class Domain:
    """
    A domain that a visible space declares.

    :param id: What the caller's answers call it: its id in the space, or
        ``space/id`` when several visible spaces declare the same id.
    :param name: Its id in the space.
    :param space: The address of the space.
    :param description: What the domain covers; contexts are matched against
        it.
    """

    id: str
    name: str
    space: str
    description: str

    @property
    def key(self) -> str:
        """``space/id``: the same for every caller, for records."""
        return _key(self.space, self.name)


class VisibleCatalog:
    """
    What one caller sees.
    """

    def __init__(self, spaces: Mapping[str, SpaceCatalog]) -> None:
        """
        :param spaces: The visible spaces by address.
        """
        self.spaces = spaces

    @cached_property
    def kits(self) -> tuple[VisibleKit, ...]:
        """The visible kits, sorted by name; broken ones as well."""
        addresses = _addresses((s, c.kits) for s, c in self.spaces.items())
        return tuple(
            VisibleKit(
                name,
                space,
                address,
                content.kits[name],
                name in content.mandatory,
            )
            for name, space, address in addresses
            for content in (self.spaces[space],)
        )

    @cached_property
    def prompts(self) -> tuple[VisiblePrompt, ...]:
        """The visible prompts, sorted by name; broken ones as well."""
        addresses = _addresses((s, c.prompts) for s, c in self.spaces.items())
        return tuple(
            VisiblePrompt(
                name, space, address, self.spaces[space].prompts[name]
            )
            for name, space, address in addresses
        )

    @cached_property
    def domains(self) -> dict[str, Domain]:
        """The domains of the visible spaces, by ``space/id``."""
        return {
            _key(space, name): Domain(
                address,
                name,
                space,
                self.spaces[space].domains[name],
            )
            for name, space, address in _addresses(
                (s, c.domains) for s, c in self.spaces.items()
            )
        }

    def domains_of(self, kit: VisibleKit, version: str) -> tuple[Domain, ...]:
        """Return what a major of *kit* is made for, as its own space declares
        it; tags that are not declared there do not count."""
        keys = (_key(kit.space, tag) for tag in kit.kit.index(version).domains)
        return tuple(self.domains[key] for key in keys if key in self.domains)

    def find_kit(self, address: str) -> VisibleKit | None:
        """
        Return the kit at *address*, ``None`` when there is none to see.

        :param address: ``name`` or ``space/name``.
        :raises AmbiguousNameError: For the bare name of several kits.
        """
        return _find(self._kits_by_address, address)

    def find_prompt(self, address: str) -> VisiblePrompt | None:
        """Return the prompt at *address*, like :meth:`find_kit`."""
        return _find(self._prompts_by_address, address)

    def ambiguous(self, names: Iterable[str]) -> dict[str, tuple[str, ...]]:
        """Return those *names* that several kits have, with the addresses to
        use instead."""
        found = {name: self._kits_by_address.get(name, []) for name in names}
        return {
            name: tuple(kit.key for kit in kits)
            for name, kits in found.items()
            if len(kits) > 1
        }

    @cached_property
    def _kits_by_address(self) -> dict[str, list[VisibleKit]]:
        return _by_address(self.kits)

    @cached_property
    def _prompts_by_address(self) -> dict[str, list[VisiblePrompt]]:
        return _by_address(self.prompts)


def _key(space: str, name: str) -> str:
    return f"{space}/{name}" if space else name


def _addresses(
    spaces: Iterable[tuple[str, Iterable[str]]],
) -> list[tuple[str, str, str]]:
    """Return ``(name, space, address)`` for all names, sorted."""
    holders: dict[str, list[str]] = defaultdict(list)
    for space, names in spaces:
        for name in names:
            holders[name].append(space)
    return [
        (name, space, name if len(holders[name]) == 1 else _key(space, name))
        for name in sorted(holders)
        for space in sorted(holders[name])
    ]


def _by_address[E: Entry](entries: Iterable[E]) -> dict[str, list[E]]:
    found: dict[str, list[E]] = defaultdict(list)
    for entry in entries:
        found[entry.name].append(entry)
        if entry.key != entry.name:
            found[entry.key].append(entry)
    return dict(found)


def _find[E: Entry](
    by_address: Mapping[str, list[E]], address: str
) -> E | None:
    found = by_address.get(address, [])
    if len(found) > 1:
        raise AmbiguousNameError(address, [entry.key for entry in found])
    return found[0] if found else None


def visible_catalog() -> VisibleCatalog:
    """
    Return what the caller of the request sees; nothing outside a request.
    """
    principal = current_principal()
    if principal is None:
        return VisibleCatalog({})
    with Session(get_engine(get_settings().database_path)) as session:
        return VisibleCatalog(visible_spaces(session, principal))


def folder_catalog(path: Path) -> VisibleCatalog:
    """
    Return a catalog of everything in a plain folder.

    The tools for kit authors use it: a folder has no space, so its kits have
    bare names only.
    """
    return VisibleCatalog({"": SpaceCatalog([CatalogFolder(path)])})


__all__ = [
    "Domain",
    "VisibleCatalog",
    "VisibleKit",
    "VisiblePrompt",
    "folder_catalog",
    "visible_catalog",
]
