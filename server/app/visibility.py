"""
Which kits a caller may see, and under which address.

This module is the one place that decides it; every surface (MCP tools,
skill resources, REST, WebDAV, metrics) asks a :class:`VisibleCatalog`. A
kit that is not in it does not exist for the caller, so callers of this
module must answer for it exactly as for a made-up name.

Visible are, for a :class:`Caller`:

* the **company-wide** layers (no ``role``), which shadow each other by
  whole kit name: the last layer holding a name owns it, and the
  ``binding`` sections of the layers below it survive;
* the layers of the caller's own **teams** (a layer whose ``role`` the
  caller holds). A team's kit is never merged with another layer's;
* single kits of other teams one of the caller's teams **subscribes** to, in
  the majors it follows, as long as the owning team **offers** them (both in
  the teams' ``catalog.toml``). The owning layer itself stays invisible;
* the caller's **private** overlay, which shadows the company-wide layers.

``team/name`` always addresses the kit of a team. The bare ``name`` belongs
to the first of: the private kit, the company-wide kit, the kit of the
caller's teams in config order, the subscribed kits in config order of the
owning team. A kit is listed once, under its bare name when it holds it and
as ``team/name`` otherwise (:attr:`VisibleKit.address`); lookups take both.

An offer nobody subscribed to is invisible in this sense: no agent hears of
it. A person may read it in the web UI before they subscribe, and that is what
a **browsing** caller (:func:`browsing_view`) is for: they also see what other
teams offer, in every major, always as ``team/name``. Nothing an agent uses
may ask for that view.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from functools import cached_property
from pathlib import Path
from typing import Any, Literal

from app.catalog.layering import CTX_SUBJECT, PRIVATE_LAYER_NAME
from app.catalog_rules import CATALOG_FILENAME, CatalogRules, read_rules
from app.config import KitLayerConfig
from app.identity import current_roles, current_sub

#: Major version label -> path of its ``instructions/index.toml``.
Versions = Mapping[str, Path]

#: ``own``: a kit of a layer the caller sees as a whole. ``subscribed``: one
#: of another team that a team of the caller subscribes to. ``offered``: one
#: another team offers and the caller sees only while browsing.
Relation = Literal["own", "subscribed", "offered"]


@dataclass(frozen=True)
class Caller:
    """
    Whose view of the catalog is wanted.

    :param subject: The stable subject whose private overlay takes part;
        ``None`` for a view without private kits.
    :param roles: The roles that decide on team membership.
    :param browsing: Whether a person looks at kits in the web UI, who may
        also read what other teams offer. Never set for an agent.
    """

    subject: str | None = None
    roles: frozenset[str] = frozenset()
    browsing: bool = False

    def is_member(self, layer: KitLayerConfig) -> bool:
        """Return whether *layer* belongs to one of the caller's teams."""
        return layer.role is not None and layer.role in self.roles

    def sees(self, layer: KitLayerConfig) -> bool:
        """Return whether the caller may see *layer* as a whole."""
        return layer.company_wide or self.is_member(layer)


#: Sees the company-wide kits and nothing else.
ANYBODY = Caller()


def as_caller(subject: Any = CTX_SUBJECT) -> Caller:
    """
    Turn the ``subject`` argument of the read functions into a caller.

    :param subject: ``CTX_SUBJECT`` for the request's caller, a
        :class:`Caller`, ``None`` for :data:`ANYBODY`, or a subject. A
        subject has the request's roles only when it is the request's
        caller, and no roles otherwise.
    """
    if isinstance(subject, Caller):
        return subject
    if subject is CTX_SUBJECT:
        return Caller(current_sub(), current_roles())
    if subject is None:
        return ANYBODY
    roles = current_roles() if subject == current_sub() else frozenset()
    return Caller(subject, roles)


def shared_view() -> Caller:
    """
    Return the request's caller without their private overlay.

    What the shared-kit REST routes work on: a private kit must not stand
    in for the shared one of the same name there.
    """
    return Caller(None, current_roles())


def browsing_view() -> Caller:
    """
    Return the request's caller as a person who looks at kits.

    :func:`shared_view` plus the offers of other teams: what the REST routes
    of a single kit and of the offers work on.
    """
    return Caller(None, current_roles(), browsing=True)


@dataclass(frozen=True)
class Offer:
    """
    A kit a team lets other teams subscribe to.

    :param layer: The owning team's layer.
    :param name: The kit's name there.
    :param since: The day it was offered.
    :param versions: Index paths by major, oldest first, of the majors that
        load; empty when there is no such kit (any more).
    """

    layer: KitLayerConfig
    name: str
    since: date
    versions: Versions

    @property
    def address(self) -> str:
        """What a subscription calls the kit: ``team/name``."""
        return f"{self.layer.name}/{self.name}"


@dataclass(frozen=True)
class VisibleKit:
    """
    One kit in a caller's catalog.

    :param name: The kit's name in its layer.
    :param address: What the caller's listings call it: ``name`` when the
        kit holds the bare name for this caller, else ``team/name``.
    :param layer: The owning layer.
    :param versions: Index paths by major, oldest first.
    :param stack: The layers whose ``binding`` sections may join the kit,
        lowest first; the owning layer is the last one.
    :param foreign: Whether the kit belongs to a team the caller is not in.
    :param followed: For a foreign kit, the majors the caller's teams
        subscribe to; empty for one they only see while browsing.
    """

    name: str
    address: str
    layer: KitLayerConfig
    versions: Versions
    stack: tuple[KitLayerConfig, ...]
    foreign: bool = False
    followed: tuple[str, ...] = ()

    @property
    def latest(self) -> str:
        """The newest major the caller is served: of a subscribed kit the
        newest they follow, else the newest there is."""
        return (self.followed or tuple(self.versions))[-1]

    @property
    def relation(self) -> Relation:
        """How the caller comes to see the kit."""
        if not self.foreign:
            return "own"
        return "subscribed" if self.followed else "offered"

    @property
    def private(self) -> bool:
        """Whether this is the caller's private kit."""
        return self.layer.name == PRIVATE_LAYER_NAME

    @property
    def team(self) -> str | None:
        """The id of the team owning the kit, ``None`` for the others."""
        return None if self.layer.company_wide else self.layer.name

    @property
    def addresses(self) -> tuple[str, ...]:
        """Every address of the kit, the listed one first."""
        if self.team is None:
            return (self.address,)
        return tuple(dict.fromkeys((self.address, f"{self.team}/{self.name}")))

    @property
    def key(self) -> str:
        """
        The same kit's identity for every caller, for records and caches.

        ``name`` for a company-wide kit, ``team/name`` for a team's and
        ``~<owner hash>/name`` for a private one. Unlike the address it
        never depends on who is asking.
        """
        if self.private:
            return f"~{self.layer.path.name}/{self.name}"
        return self.name if self.team is None else f"{self.team}/{self.name}"

    def lookup[T](self, by_address: Mapping[str, T]) -> T | None:
        """Return the entry *by_address* has for one of the kit's
        addresses (pins, version policies), the listed one first."""
        for address in self.addresses:
            if address in by_address:
                return by_address[address]
        return None


@dataclass(frozen=True)
class KitSource:
    """
    How kits are found in a layer (implemented by :mod:`app.kits`).

    :param scan: ``root -> {kit name: versions}`` for a whole layer.
    :param scan_kit: ``(root, name) -> versions`` for one kit, empty when
        the layer does not hold it.
    :param tags: The domain tags of the major with the index at a path;
        ``None`` when it cannot be loaded in full (its index, its section
        files and the kit's manifest).
    """

    scan: Callable[[Path], Mapping[str, Versions]]
    scan_kit: Callable[[Path, str], Versions]
    tags: Callable[[Path, str], tuple[str, ...] | None]


_UNSAFE_NAME = re.compile(r"[/\\\0]")


def split_address(address: str) -> tuple[str | None, str] | None:
    """
    Split a kit address into ``(team, name)``.

    :param address: ``name`` or ``team/name``.
    :returns: The parts, *team* being ``None`` for a bare name, or ``None``
        when *address* cannot name a kit (so it never reaches a path).
    """
    team, slash, name = address.partition("/")
    if not slash:
        team, name = "", address
    if name in ("", ".", "..") or _UNSAFE_NAME.search(name):
        return None
    if slash and not team:
        return None
    return (team or None), name


class VisibleCatalog:
    """
    What one caller sees of the kit layers, read as it is asked for.

    Built per call and never kept: it holds what it read from disk, for one
    caller. Looking up one kit does not scan the layers.

    :param caller: Whose view this is.
    :param configured: Every configured kit layer, base to overlay.
    :param private: The caller's private layers (none or one).
    :param source: How to find kits in a layer.
    """

    def __init__(
        self,
        caller: Caller,
        configured: Sequence[KitLayerConfig],
        private: Sequence[KitLayerConfig],
        source: KitSource,
    ) -> None:
        self.caller = caller
        self._configured = tuple(configured)
        self._private = tuple(private)
        self._source = source
        self._scans: dict[Path, Mapping[str, Versions]] = {}
        self._rules: dict[Path, tuple[CatalogRules, list[str]]] = {}
        self._tagged: dict[Path, tuple[str, ...] | None] = {}
        #: The company-wide layers, base to overlay.
        self.company = tuple(x for x in configured if x.company_wide)
        #: The layers of the caller's own teams, in config order.
        self.teams = tuple(x for x in configured if caller.is_member(x))
        #: The configured layers the caller may see as a whole.
        self.layers = tuple(x for x in configured if caller.sees(x))

    @property
    def configured(self) -> tuple[KitLayerConfig, ...]:
        """Every configured kit layer, base to overlay, also those the
        caller may not see. Use it for names and titles only."""
        return self._configured

    # -- reading layers ------------------------------------------------------

    def _versions(self, layer: KitLayerConfig, name: str) -> Versions:
        scanned = self._scans.get(layer.path)
        if scanned is not None:
            return scanned.get(name, {})
        return self._source.scan_kit(layer.path, name)

    def _scan(self, layer: KitLayerConfig) -> Mapping[str, Versions]:
        if layer.path not in self._scans:
            self._scans[layer.path] = self._source.scan(layer.path)
        return self._scans[layer.path]

    def _read_rules(
        self, layer: KitLayerConfig
    ) -> tuple[CatalogRules, list[str]]:
        if layer.path not in self._rules:
            self._rules[layer.path] = read_rules(
                layer.path, layer=layer.name, company_wide=layer.company_wide
            )
        return self._rules[layer.path]

    def rules(self, layer: KitLayerConfig) -> CatalogRules:
        """Return the ``catalog.toml`` rules of a layer the caller sees."""
        return self._read_rules(layer)[0]

    def for_audience_of(self, layer: KitLayerConfig) -> VisibleCatalog:
        """
        Return what the audience of *layer* sees.

        That is everybody for a company-wide layer, and for a team's layer
        somebody who is in that team and no other, whatever the caller of
        this catalog sees besides. It shares what was read from disk.
        """
        if layer.role is None:
            return self.for_everybody()
        return self._for(Caller(None, frozenset({layer.role})))

    def for_everybody(self) -> VisibleCatalog:
        """Return what everybody sees: the company-wide kits only."""
        return self._for(ANYBODY)

    def _for(self, caller: Caller) -> VisibleCatalog:
        view = VisibleCatalog(caller, self._configured, (), self._source)
        view._scans, view._rules = self._scans, self._rules
        view._tagged = self._tagged
        return view

    # -- looking kits up -----------------------------------------------------

    def layer(self, name: str) -> KitLayerConfig | None:
        """Return the configured layer *name* if the caller may see it."""
        return next((x for x in self.layers if x.name == name), None)

    def layer_at(self, root: Path) -> KitLayerConfig | None:
        """Return the layer at *root* if the caller may see it as a whole,
        their private layer included."""
        return next(
            (
                x
                for x in (*self.layers, *self._private)
                if x.path.resolve() == root.resolve()
            ),
            None,
        )

    def hides(self, root: Path) -> bool:
        """Return whether *root* is that of a layer the caller may not see."""
        return any(
            x.path.resolve() == root.resolve()
            for x in self._configured
            if not self.caller.sees(x)
        )

    def find(self, address: str) -> VisibleKit | None:
        """
        Return the kit at *address*, ``None`` when there is none to see.

        :param address: ``name`` or ``team/name``.
        """
        parts = split_address(address)
        if parts is None:
            return None
        team, name = parts
        return self._bare(name) if team is None else self._of_team(team, name)

    def _of_team(self, team: str, name: str) -> VisibleKit | None:
        """Return the kit *name* of *team*, own or foreign."""
        for candidate in self._team_kits(name):
            if candidate.team == team:
                held = self._bare(name)
                if held is not None and held.team == team:
                    return held
                return candidate
        return None

    def _bare(self, name: str) -> VisibleKit | None:
        """Return the kit the bare *name* belongs to."""
        base = self._layered(name)
        if base is not None:
            return base
        # What is merely offered never takes a bare name.
        first = next(
            (k for k in self._team_kits(name) if not k.foreign or k.followed),
            None,
        )
        return None if first is None else replace(first, address=name)

    def _layered(self, name: str) -> VisibleKit | None:
        """Return the private or company-wide kit *name*."""
        stack = (*self.company, *self._private)
        for i in range(len(stack) - 1, -1, -1):
            if versions := self._versions(stack[i], name):
                return VisibleKit(
                    name, name, stack[i], versions, stack[: i + 1]
                )
        return None

    def _team_kits(self, name: str) -> Iterator[VisibleKit]:
        """Yield the teams' kits called *name*, own teams first, each
        addressed ``team/name``."""
        for layer in self.teams:
            if versions := self._versions(layer, name):
                yield _team_kit(layer, name, versions)
        for layer in self._foreign_layers:
            if name in self._offered_here(layer):
                kit = self._foreign_kit(layer, name)
                if kit is not None:
                    yield kit

    # -- kits of other teams ------------------------------------------------

    @cached_property
    def _subscriptions(self) -> Mapping[str, frozenset[str]]:
        """The majors the caller's teams subscribe to, by ``team/name``."""
        found: dict[str, frozenset[str]] = {}
        for team in self.teams:
            for address, major in self.rules(team).subscribe.items():
                found[address] = found.get(address, frozenset()) | {major}
        return found

    @cached_property
    def _foreign_layers(self) -> tuple[KitLayerConfig, ...]:
        """The other teams' layers the caller may see single kits of, in
        config order."""
        return tuple(
            layer
            for layer in self._configured
            if not self.caller.sees(layer) and self._offered_here(layer)
        )

    def _offered_here(self, layer: KitLayerConfig) -> tuple[str, ...]:
        """Return the names of the kits *layer* offers that the caller gets
        to see: those subscribed to, or all for a browsing caller."""
        prefix = f"{layer.name}/"
        wanted = {a for a in self._subscriptions if a.startswith(prefix)}
        if not (wanted or self.caller.browsing):
            return ()
        return tuple(
            name
            for name in self.rules(layer).offer
            if self.caller.browsing or prefix + name in wanted
        )

    def _foreign_kit(
        self, layer: KitLayerConfig, name: str
    ) -> VisibleKit | None:
        versions = self._healthy(layer, name)
        majors = self._subscriptions.get(f"{layer.name}/{name}", frozenset())
        followed = tuple(v for v in versions if v in majors)
        if not self.caller.browsing:
            versions = {v: versions[v] for v in followed}
        if not versions:
            return None
        kit = _team_kit(layer, name, versions)
        return replace(kit, foreign=True, followed=followed)

    @cached_property
    def offers(self) -> tuple[Offer, ...]:
        """
        What every team offers, in config order, whether or not the caller
        sees it. For people only: an agent must not hear of an offer.
        """
        return tuple(
            Offer(layer, name, since, self._healthy(layer, name))
            for layer in self._configured
            if layer.role is not None
            for name, since in self.rules(layer).offer.items()
        )

    def subscribers(self, address: str) -> dict[str, str]:
        """
        Return the teams that subscribe to a kit.

        :param address: The kit, ``team/name``.
        :returns: The major each follows, by team id in config order.
        """
        return {
            layer.name: major
            for layer in self._configured
            if layer.role is not None
            and layer.name != address.partition("/")[0]
            and (major := self.rules(layer).subscribe.get(address))
        }

    def _healthy(self, layer: KitLayerConfig, name: str) -> Versions:
        """Return the majors that load. A broken one is the owning team's
        to see and to fix, so for the others it does not exist."""
        return {
            version: path
            for version, path in self._versions(layer, name).items()
            if self._tags(path, name) is not None
        }

    def _tags(self, path: Path, name: str) -> tuple[str, ...] | None:
        """Return the domain tags of the major at *path*, ``None`` for one
        that does not load."""
        if path not in self._tagged:
            self._tagged[path] = self._source.tags(path, name)
        return self._tagged[path]

    # -- the whole catalog ---------------------------------------------------

    @cached_property
    def kits(self) -> tuple[VisibleKit, ...]:
        """Every visible kit once, sorted by name, the holder of the bare
        name first."""
        names: set[str] = set()
        for layer in (*self.company, *self.teams, *self._private):
            names.update(self._scan(layer))
        for layer in self._foreign_layers:
            names.update(self._offered_here(layer))
        found: list[VisibleKit] = []
        for name in sorted(names):
            held = self._bare(name)
            if held is not None:
                found.append(held)
            found.extend(
                k
                for k in self._team_kits(name)
                if held is None or k.team != held.team
            )
        return tuple(found)

    @cached_property
    def by_key(self) -> Mapping[str, VisibleKit]:
        """The visible kits by :attr:`VisibleKit.key`."""
        return {kit.key: kit for kit in self.kits}

    @property
    def domain_layers(self) -> tuple[KitLayerConfig, ...]:
        """
        The layers whose domains all count for the caller, lowest first:
        those the caller sees as a whole and the private one. More come with
        other teams' kits, see :attr:`foreign_domains`.
        """
        return (*self.layers, *self._private)

    @cached_property
    def foreign_domains(self) -> Mapping[str, str]:
        """
        The domains that come with kits of other teams, id to description.

        Only the ids those kits are tagged with, without those a layer of
        :attr:`domain_layers` declares: a team neither gives another team's
        domains a new meaning nor shows it all of its own. Of several teams
        that declare an id, the first in config order counts.
        """
        declared = {
            domain_id
            for layer in self.domain_layers
            for domain_id in self.rules(layer).domains
        }
        found: dict[str, str] = {}
        for layer in self._foreign_layers:
            tags = {
                tag
                for name in self._offered_here(layer)
                if (kit := self._foreign_kit(layer, name)) is not None
                for path in kit.versions.values()
                for tag in self._tags(path, name) or ()
            }
            for domain_id, description in self.rules(layer).domains.items():
                if domain_id in tags - declared:
                    found.setdefault(domain_id, description)
        return found

    @property
    def problems(self) -> list[str]:
        """What is wrong with the ``catalog.toml`` files, for the layers
        the caller sees as a whole only."""
        found: list[str] = []
        for layer in (*self.layers, *self._private):
            found.extend(self.problems_of(layer))
        return found

    def problems_of(self, layer: KitLayerConfig) -> list[str]:
        """Return what is wrong with the ``catalog.toml`` of one layer the
        caller sees as a whole."""
        found = list(self._read_rules(layer)[1])
        rules = self.rules(layer)
        where = f"{CATALOG_FILENAME} of layer {layer.name!r}"
        found.extend(
            f"{where} offers {name!r}, but the layer has no such kit"
            for name in rules.offer
            if not self._versions(layer, name)
        )
        found.extend(
            f"{where} subscribes to {address!r}, which is its own kit"
            for address in rules.subscribe
            if address.partition("/")[0] == layer.name
        )
        return found


def _team_kit(
    layer: KitLayerConfig, name: str, versions: Versions
) -> VisibleKit:
    return VisibleKit(name, f"{layer.name}/{name}", layer, versions, (layer,))


__all__ = [
    "ANYBODY",
    "Caller",
    "KitSource",
    "Offer",
    "Relation",
    "VisibleCatalog",
    "VisibleKit",
    "as_caller",
    "browsing_view",
    "shared_view",
    "split_address",
]
