"""
What spaces offer to each other, and what they take: for people only.

An offer gives nobody a kit. The manager of a space subscribes the space to
it; what its readers then get is decided in :mod:`app.visibility`. Offers and
subscriptions are shown in the web UI and never to an agent.

What a subscription cannot give (any more) stays in it and is shown with the
reason. A space that offers nothing answers like one that does not exist, so
nobody learns here which spaces there are, or whether one was deleted.
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from purveyor.errors import InvalidError, NotFoundError
from purveyor.identity import Principal
from purveyor.spaces.models import Space
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kits import KitInfo, kit_info
from app.spaces.library import Library
from app.spaces.subscriptions import Subscription
from app.visibility import SpaceOffer, space_offers

logger = logging.getLogger(__name__)

#: Whether a kit of a subscription reaches agents: ``available``, or the space
#: does not offer it (any more), or it lost the major that it is held at.
State = Literal["available", "not_offered", "version_missing"]


@dataclass(frozen=True)
class OfferedKit:
    """
    A kit that a space offers.

    :param info: What the lists say about it.
    :param since: The day of the offer; ``None`` when the space offers all.
    """

    info: KitInfo
    since: date | None


@dataclass(frozen=True)
class SubscribedKit:
    """
    A kit in a subscription.

    :param held: The major it is held at; ``None`` if it follows new ones.
    :param info: What the lists say about it, with all its majors; ``None``
        when it is not offered.
    :param error: Why the major that agents would get cannot be loaded.
    """

    name: str
    held: str | None
    state: State
    info: KitInfo | None
    error: str | None


@dataclass(frozen=True)
class SubscriptionInfo:
    """
    What a space takes from one other space.

    :param provider_name: ``None`` when the provider offers nothing.
    :param kits: Those it takes now, and those it asks for in vain.
    """

    provider: str
    provider_name: str | None
    everything: bool
    kits: Sequence[SubscribedKit]


def list_offers(
    session: Session,
) -> list[tuple[SpaceOffer, list[OfferedKit]]]:
    """Return every space that offers kits, with these, by address."""
    return [
        (
            offer,
            [
                OfferedKit(kit_info(kit), offer.since[kit.name])
                for kit in offer.catalog.kits
            ],
        )
        for offer in space_offers(session).values()
    ]


def list_subscriptions(
    library: Library, user: Principal, slug: str
) -> list[SubscriptionInfo]:
    """
    Return the subscriptions of a space, for everybody in it.
    """
    space = library.spaces.get(user, slug)
    subscriptions = library.session.scalars(
        select(Subscription)
        .where(Subscription.space_id == space.id)
        .order_by(Subscription.provider)
    ).all()
    offers = space_offers(library.session, [s.provider for s in subscriptions])
    return [_described(s, offers.get(s.provider)) for s in subscriptions]


def _described(
    subscription: Subscription, offer: SpaceOffer | None
) -> SubscriptionInfo:
    names = set(subscription.kits)
    if offer and subscription.everything:
        names |= set(offer.since)
    return SubscriptionInfo(
        provider=subscription.provider,
        provider_name=offer.space_name if offer else None,
        everything=subscription.everything,
        kits=[
            _subscribed_kit(name, subscription.kits.get(name), offer)
            for name in sorted(names)
        ],
    )


def _subscribed_kit(
    name: str, held: str | None, offer: SpaceOffer | None
) -> SubscribedKit:
    kit = offer.catalog.find_kit(name) if offer else None
    if kit is None:
        return SubscribedKit(name, held, "not_offered", None, None)
    if held is not None and held not in kit.kit.majors:
        return SubscribedKit(name, held, "version_missing", kit_info(kit), None)
    error = kit.kit.error(held)
    return SubscribedKit(name, held, "available", kit_info(kit), error)


def subscribe(
    library: Library,
    user: Principal,
    slug: str,
    provider: str,
    *,
    everything: bool,
    kits: Mapping[str, str | None],
) -> tuple[SubscriptionInfo, bool]:
    """
    Subscribe a space to another one, or replace such a subscription.

    What is already in the subscription can stay, also when it is not offered
    any more.

    :param slug: The space that subscribes.
    :param provider: The space that offers the kits.
    :param everything: Take every kit it offers, now and later.
    :param kits: Single kits, with the major to hold each at, or ``None``.
    :returns: The subscription, and whether it is new.
    :raises NotFoundError: If the user cannot see the space, or *provider*
        offers nothing.
    :raises InvalidError: If a kit is not offered, or lacks the major.
    """
    space = library.spaces.managed(user, slug)
    if not everything and not kits:
        raise InvalidError("choose at least one kit, or everything")
    if provider == slug:
        raise InvalidError("a space has its own kits without a subscription")
    session = library.session
    stored = session.get(Subscription, (space.id, provider))
    offer = space_offers(session, [provider]).get(provider)
    if offer is None and stored is None:
        raise NotFoundError(f"there is no space {provider!r} that offers kits")
    known = stored.kits if stored else {}
    for name, held in kits.items():
        if name not in known or known[name] != held:
            _check_offered(offer, provider, name, held)
    if everything:  # Then a single kit without a major says nothing new.
        kits = {name: held for name, held in kits.items() if held}
    if stored is None:
        session.add(
            Subscription(
                space_id=space.id,
                provider=provider,
                everything=everything,
                kits=dict(kits),
            )
        )
    else:
        stored.everything = everything
        stored.kits = dict(kits)
    session.flush()
    logger.info(
        "Subscription changed",
        extra={"user.id": user.subject, "space": slug, "provider": provider},
    )
    changed = session.get_one(Subscription, (space.id, provider))
    return _described(changed, offer), stored is None


def _check_offered(
    offer: SpaceOffer | None, provider: str, name: str, held: str | None
) -> None:
    kit = offer.catalog.find_kit(name) if offer else None
    if kit is None or kit.name != name:
        raise InvalidError(f"{provider!r} does not offer a kit {name!r}")
    if held is not None and held not in kit.kit.majors:
        raise InvalidError(f"the kit {name!r} has no version {held!r}")


def unsubscribe(
    library: Library, user: Principal, slug: str, provider: str
) -> None:
    """End the subscription of a space to another one, if there is one."""
    space = library.spaces.managed(user, slug)
    stored = library.session.get(Subscription, (space.id, provider))
    if stored is not None:
        library.session.delete(stored)
        logger.info(
            "Subscription ended",
            extra={
                "user.id": user.subject,
                "space": slug,
                "provider": provider,
            },
        )


def subscriber_names(
    library: Library, user: Principal, slug: str
) -> Sequence[str]:
    """
    Return the names of the spaces that subscribe to a space, for its
    managers. They learn nothing else about these.
    """
    library.spaces.managed(user, slug)
    return library.session.scalars(
        select(Space.name)
        .join(Subscription, Subscription.space_id == Space.id)
        .where(Subscription.provider == slug)
        .order_by(Space.name)
    ).all()
