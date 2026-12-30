"""
What spaces take from the kits that other spaces offer.
"""

import uuid

from purveyor.spaces.models import Space
from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Subscription(Base):
    """
    What a space takes from one other space, the *provider*.

    The provider is a short name and no reference: it outlives its space, so
    that the managers of the subscriber see why the kits are gone. No later
    space can get the name of a deleted one.

    *everything* means every kit the provider offers, now and later. *kits*
    has single ones by name, each with the major version it is held at, or
    ``None`` to follow new ones. With *everything*, it has only held kits.
    """

    __tablename__ = "subscription"
    __table_args__ = (Index("subscription_to_provider", "provider"),)

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(Space.id, ondelete="CASCADE", name="subscription_of_space"),
        primary_key=True,
    )
    provider: Mapped[str] = mapped_column(String(63), primary_key=True)
    everything: Mapped[bool]
    kits: Mapped[dict[str, str | None]] = mapped_column(JSON)

    def takes(self, kit: str) -> bool:
        """
        Return whether it includes *kit*, if the provider offers that.
        """
        return self.everything or kit in self.kits
