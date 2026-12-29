"""
What spaces offer to each other, and what they subscribe to.

Thin routing layer over :mod:`app.services.subscription_service`. Everything
here is for people: an agent must not hear of an offer that none of its spaces
took. To read an offered kit, see :mod:`app.routers.kits_admin`.

URL shape:
  GET          /api/offers                                  → by space
  GET          /api/spaces/{space}/subscriptions
  PUT, DELETE  /api/spaces/{space}/subscriptions/{provider}
  GET          /api/spaces/{space}/subscribers              (managers)
"""

from datetime import date
from typing import Any

from fastapi import Response
from pydantic import BaseModel, ConfigDict, Field

from app.catalog.router_base import new_api_router
from app.kits import KitInfo
from app.services import subscription_service as svc
from app.spaces.library import Person, Services, missing_is_fine

router = new_api_router(prefix="/api", tags=["subscriptions"])


class SubscriptionBody(BaseModel):
    """
    Everything a space takes from another one.
    """

    model_config = ConfigDict(extra="forbid")

    everything: bool = Field(
        description="Take every kit that the space offers, now and later."
    )
    kits: dict[str, str | None] = Field(
        default={},
        description="Single kits, each with the major version to hold it at, "
        "such as `v1`, or null to follow new ones. With `everything`, only "
        "the held ones count.",
    )


class KitOut(BaseModel):
    """
    What the lists say about a kit of another space.
    """

    name: str
    description: str
    versions: list[str]
    latest_version: str
    mandatory: bool
    error: str | None


class OfferedKitOut(KitOut):
    """
    A kit that a space offers.
    """

    since: date | None = Field(
        description="The day of the offer; null when the space offers all."
    )


class OfferOut(BaseModel):
    """
    The kits that a space offers.
    """

    space: str
    space_name: str
    kits: list[OfferedKitOut]


class SubscribedKitOut(BaseModel):
    """
    A kit in a subscription.
    """

    name: str
    held: str | None
    state: svc.State = Field(
        description="Only an available kit reaches agents."
    )
    description: str
    versions: list[str]
    mandatory: bool
    error: str | None


class SubscriptionOut(BaseModel):
    """
    What a space takes from another one.
    """

    provider: str
    provider_name: str | None = Field(
        description="Null when the space offers nothing, or is gone."
    )
    everything: bool
    kits: list[SubscribedKitOut]


class SubscriberOut(BaseModel):
    """
    A space that subscribes.
    """

    name: str


def _kit(info: KitInfo) -> dict[str, Any]:
    return {
        "name": info.name,
        "description": info.description,
        "versions": list(info.versions),
        "latest_version": info.latest_version,
        "mandatory": info.mandatory,
        "error": info.error,
    }


def _subscription(taken: svc.SubscriptionInfo) -> SubscriptionOut:
    return SubscriptionOut(
        provider=taken.provider,
        provider_name=taken.provider_name,
        everything=taken.everything,
        kits=[
            SubscribedKitOut(
                name=kit.name,
                held=kit.held,
                state=kit.state,
                description=kit.info.description if kit.info else "",
                versions=list(kit.info.versions) if kit.info else [],
                mandatory=bool(kit.info and kit.info.mandatory),
                error=kit.error,
            )
            for kit in taken.kits
        ],
    )


@router.get("/offers")
def list_offers(_user: Person, library: Services) -> list[OfferOut]:
    """
    List the spaces that offer kits to others, with these kits.
    """
    return [
        OfferOut(
            space=offer.space,
            space_name=offer.space_name,
            kits=[OfferedKitOut(**_kit(k.info), since=k.since) for k in kits],
        )
        for offer, kits in svc.list_offers(library.session)
    ]


@router.get("/spaces/{space}/subscriptions")
def list_subscriptions(
    space: str, user: Person, library: Services
) -> list[SubscriptionOut]:
    """
    List what a space takes from others, for everybody in it.
    """
    return [
        _subscription(taken)
        for taken in svc.list_subscriptions(library, user, space)
    ]


@router.put("/spaces/{space}/subscriptions/{provider}")
def subscribe(
    space: str,
    provider: str,
    body: SubscriptionBody,
    user: Person,
    library: Services,
    response: Response,
) -> SubscriptionOut:
    """
    Subscribe a space to another one, or replace what it takes from it.
    """
    taken, new = svc.subscribe(
        library,
        user,
        space,
        provider,
        everything=body.everything,
        kits=body.kits,
    )
    response.status_code = 201 if new else 200
    return _subscription(taken)


@router.delete("/spaces/{space}/subscriptions/{provider}", status_code=204)
def unsubscribe(
    space: str, provider: str, user: Person, library: Services
) -> None:
    """
    End what a space takes from another one.
    """
    with missing_is_fine():
        svc.unsubscribe(library, user, space, provider)


@router.get("/spaces/{space}/subscribers")
def list_subscribers(
    space: str, user: Person, library: Services
) -> list[SubscriberOut]:
    """
    List the spaces that subscribe to a space, for its managers.
    """
    return [
        SubscriberOut(name=name)
        for name in svc.subscriber_names(library, user, space)
    ]
