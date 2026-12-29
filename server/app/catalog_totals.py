"""
How much there is in the kits of all spaces: totals without any names, for the
people who run the server (:mod:`app.telemetry`, and the daily figures of
:mod:`app.observability.local_store`).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from purveyor.spaces.models import Space
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.kits import read_kit, usable_kits
from app.spaces.content import catalogs
from app.tokens import count_tokens
from app.visibility import VisibleCatalog, VisibleKit


@dataclass(frozen=True)
class CatalogTotals:
    """Kits, their sections, and the tokens of these."""

    kits: int = 0
    sections: int = 0
    total_tokens: int = 0
    always_load_tokens: int = 0


def catalog_totals() -> CatalogTotals:
    """Count the newest major of every kit that can be served."""
    kits, _warnings = usable_kits(whole_catalog())
    counted = [_counted(kit) for kit in kits]
    return CatalogTotals(
        len(kits),
        sum(sections for sections, _, _ in counted),
        sum(tokens for _, tokens, _ in counted),
        sum(tokens for _, _, tokens in counted),
    )


def whole_catalog() -> VisibleCatalog:
    """
    Return the kits of all spaces.

    For totals and caches only. What a caller gets is
    :func:`app.visibility.visible_catalog`.
    """
    with Session(get_engine(get_settings().database_path)) as session:
        spaces = session.scalars(select(Space)).all()
        return VisibleCatalog(catalogs(session, spaces))


@lru_cache(maxsize=4096)
def _counted(kit: VisibleKit) -> tuple[int, int, int]:
    """Return the sections, tokens and always-loaded tokens of a kit, whose
    files never change (:mod:`app.spaces.content`)."""
    sections = kit.kit.index(kit.kit.latest).sections
    tokens = {s.id: count_tokens(read_kit(kit, None, [s.id])) for s in sections}
    always = sum(tokens[s.id] for s in sections if s.always_load)
    return len(sections), sum(tokens.values()), always
