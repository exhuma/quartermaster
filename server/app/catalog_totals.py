"""
How much there is in the kits of all spaces: totals without any names, for the
people who run the server (:mod:`app.telemetry`, and the daily figures of
:mod:`app.observability.local_store`).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import astuple, dataclass

from purveyor.spaces.models import Space
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.kits import read_kit, usable_kits
from app.spaces.content import catalog_states, catalogs
from app.tokens import count_tokens
from app.visibility import VisibleCatalog


@dataclass(frozen=True)
class CatalogTotals:
    """Kits, their sections, and the tokens of these."""

    kits: int = 0
    sections: int = 0
    total_tokens: int = 0
    always_load_tokens: int = 0


def catalog_totals() -> CatalogTotals:
    """Count the newest major of every kit that can be served."""
    global _counted
    with _transaction() as session:
        states = catalog_states(session)
    counted = {
        state: _counted.get(state) or _count(space)
        for space, state in states.items()
    }
    _counted = counted
    figures = zip(*(astuple(counted[state]) for state in states.values()))
    return CatalogTotals(*map(sum, figures))


def each_space() -> Iterator[VisibleCatalog]:
    """
    Yield the kits of all spaces, one space after another.

    For totals and caches only. What a caller gets is
    :func:`app.visibility.visible_catalog`. Each space has a short transaction
    of its own, and memory for one at a time is enough.
    """
    with _transaction() as session:
        spaces = catalog_states(session)
    for space in spaces:
        yield _of_space(space)


#: The figures of each state that a space has now. Reading all kits again for
#: each of the figures would take too long on a large server.
_counted: dict[tuple[str, ...], CatalogTotals] = {}


def _count(space: str) -> CatalogTotals:
    kits, _warnings = usable_kits(_of_space(space))
    sections = [
        (section.always_load, count_tokens(read_kit(kit, None, [section.id])))
        for kit in kits
        for section in kit.kit.index(kit.kit.latest).sections
    ]
    return CatalogTotals(
        len(kits),
        len(sections),
        sum(tokens for _, tokens in sections),
        sum(tokens for always, tokens in sections if always),
    )


def _of_space(space: str) -> VisibleCatalog:
    with _transaction() as session:
        found = session.scalars(select(Space).where(Space.slug == space)).all()
        return VisibleCatalog(catalogs(session, found))


def _transaction() -> Session:
    return Session(get_engine(get_settings().database_path))
