"""
Which kits and prompts a caller may see, and what they are called.

This module is the one place that decides it; every surface (MCP tools, skill
resources, REST, search, metrics) asks a :class:`VisibleCatalog`. What is not
in it does not exist for the caller, so callers of this module must answer for
it exactly as for a made-up name.

Visible are the kits and prompts of the spaces in which the caller has the
permission ``read``, as a member or through a role, and the kits that these
spaces subscribe to. Being an admin, or managing a space, shows nothing by
itself.

A subscription gives a kit only while its own space offers it, and nothing
else of that space (:class:`~app.catalog_folder.SharedCatalog`). One that is
held at a major gives that major alone: for the caller, the kit has no other.
Who gets a kit in several ways has all the majors of all of them.

An offer that none of these spaces took is not in the catalog of the caller.
People can look at offers (:func:`space_offers`), agents never.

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
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from pathlib import Path

from purveyor.spaces.models import Space
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.errors import AmbiguousNameError
from app.catalog_folder import CatalogFolder, SharedCatalog, SpaceCatalog
from app.config import get_settings
from app.database import get_engine
from app.folder_files import folder_files
from app.identity import current_principal
from app.kit_index import Kit
from app.prompt_catalog import PromptFile
from app.spaces.content import catalogs, readable_spaces
from app.spaces.subscriptions import Subscription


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
class Through:
    """
    A subscription that gives the caller a kit.

    :param space: The space of the caller that subscribes.
    :param held: The major it holds the kit at, ``None`` if it follows new
        ones.
    """

    space: str
    held: str | None


@dataclass(frozen=True)
class VisibleKit(Entry):
    """
    One kit in a caller's catalog.

    :param kit: Its files; only the majors that the caller gets.
    :param mandatory: Whether its space points everybody at it.
    :param through: The subscriptions that give it to the caller; empty for a
        kit of a space that the caller reads.
    """

    kit: Kit
    mandatory: bool
    through: tuple[Through, ...] = ()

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

    def __init__(
        self,
        spaces: Mapping[str, SpaceCatalog | SharedCatalog],
        through: Mapping[str, Sequence[Through]] | None = None,
    ) -> None:
        """
        :param spaces: What the caller sees of each space, by address.
        :param through: The subscriptions that give a kit, by ``space/name``.
        """
        self.spaces = spaces
        self._through = through or {}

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
                tuple(self._through.get(_key(space, name), ())),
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
        spaces = readable_spaces(session, principal)
        own = catalogs(session, spaces)
        others, through = _subscribed(session, spaces)
        return VisibleCatalog({**others, **own}, through)


def _subscribed(
    session: Session, spaces: Sequence[Space]
) -> tuple[dict[str, SharedCatalog], dict[str, list[Through]]]:
    """
    Return what some spaces get from others through their subscriptions.

    A space that is among *spaces* itself is left out: whoever reads it has
    all of it. So is one that gives nothing (any more).

    :returns: ``(kits by space, subscriptions by space/name)``.
    """
    subscribers = {space.id: space.slug for space in spaces}
    by_provider: dict[str, list[Subscription]] = defaultdict(list)
    for subscription in session.scalars(
        select(Subscription).where(
            Subscription.space_id.in_(subscribers),
            Subscription.provider.not_in(subscribers.values()),
        )
    ):
        by_provider[subscription.provider].append(subscription)
    providers = session.scalars(
        select(Space).where(Space.slug.in_(by_provider))
    ).all()

    shared: dict[str, SharedCatalog] = {}
    through: dict[str, list[Through]] = defaultdict(list)
    for provider, catalog in catalogs(session, providers).items():
        taken: dict[str, set[str] | None] = {}
        for name in catalog.offered:
            ways = [
                Through(subscribers[s.space_id], s.kits.get(name))
                for s in by_provider[provider]
                if s.takes(name)
                and s.kits.get(name) in (None, *catalog.kits[name].majors)
            ]
            if ways:
                held = {way.held for way in ways}
                taken[name] = None if None in held else {v for v in held if v}
                through[_key(provider, name)] = sorted(
                    ways, key=lambda way: way.space
                )
        if taken:
            shared[provider] = catalog.shared(taken)
    return shared, dict(through)


@dataclass(frozen=True)
class SpaceOffer:
    """
    What one space offers to all others.

    :param space: The address of the space.
    :param space_name: Its name.
    :param catalog: The offered kits and nothing else of the space.
    :param since: The day of each offer by kit, ``None`` for one that is
        offered with all others.
    """

    space: str
    space_name: str
    catalog: VisibleCatalog
    since: Mapping[str, date | None]


def space_offers(
    session: Session, only: Iterable[str] | None = None
) -> dict[str, SpaceOffer]:
    """
    Return what spaces offer, by address; those that offer nothing are left
    out, exactly like those that do not exist.

    For people only. The caller of this must make sure that no agent gets any
    of it (:func:`app.authz.require_person`).

    :param only: The spaces to look at; ``None`` for all.
    """
    query = select(Space).order_by(Space.slug)
    if only is not None:
        query = query.where(Space.slug.in_([*only]))
    spaces = {space.slug: space for space in session.scalars(query)}
    return {
        slug: SpaceOffer(
            space=slug,
            space_name=spaces[slug].name,
            catalog=VisibleCatalog(
                {slug: catalog.shared(dict.fromkeys(catalog.offered))}
            ),
            since=catalog.offered,
        )
        for slug, catalog in catalogs(session, [*spaces.values()]).items()
        if catalog.offered
    }


def offered_catalog(space: str) -> VisibleCatalog:
    """
    Return the kits that a space offers, to read them before subscribing.

    For people only, like :func:`space_offers`.
    """
    with Session(get_engine(get_settings().database_path)) as session:
        offer = space_offers(session, [space]).get(space)
    return offer.catalog if offer else VisibleCatalog({})


def folder_catalog(path: Path) -> VisibleCatalog:
    """
    Return a catalog of everything in a plain folder.

    The tools for kit authors use it: a folder has no space, so its kits have
    bare names only.
    """
    return VisibleCatalog(
        {"": SpaceCatalog([CatalogFolder(folder_files(path))])}
    )


__all__ = [
    "Domain",
    "SpaceOffer",
    "Through",
    "VisibleCatalog",
    "VisibleKit",
    "VisiblePrompt",
    "folder_catalog",
    "offered_catalog",
    "space_offers",
    "visible_catalog",
]
