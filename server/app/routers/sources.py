"""
The sources of a space: where its kits and prompts come from.

Thin routing layer over the library ``purveyor``, for people who manage the
space. A change queues a sync, and the next runner that can read the source
takes it.

URL shape:
  GET, POST   /api/spaces/{space}/sources
  PUT, DELETE /api/spaces/{space}/sources/{source_id}
  POST        /api/spaces/{space}/sources/{source_id}/syncs → read it now
  PUT         /api/spaces/{space}/source-order
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import Response
from purveyor.sources.models import Source
from purveyor.sources.service import (
    NO_CREDENTIAL,
    Credential,
    RunnerCredential,
    StoredCredential,
)
from pydantic import BaseModel, ConfigDict, Field

from app.catalog.router_base import new_api_router
from app.spaces.library import Library, Person, Services, missing_is_fine
from app.spaces.source_state import Activity, Status, source_states

router = new_api_router(prefix="/api/spaces/{space}", tags=["sources"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoCredential(_Body):
    """The source can be read without an access token."""

    kind: Literal["none"]


class RunnerCredentialName(_Body):
    """An access token that only the runner knows, by its name there."""

    kind: Literal["runner"]
    name: str


class StoredToken(_Body):
    """An access token that the server stores encrypted."""

    kind: Literal["stored"]
    token: str = Field(min_length=1, max_length=4000, repr=False)


class SourceChange(_Body):
    """What a manager can change about a source."""

    name: str
    settings: dict[str, Any] = Field(
        description="`git`: url, ref, path. `gitlab`: url, groups, projects, "
        "ref, path. `folder`: folder, path."
    )
    credential: (
        Annotated[
            NoCredential | RunnerCredentialName | StoredToken,
            Field(discriminator="kind"),
        ]
        | None
    ) = Field(default=None, description="Null keeps the present one.")
    runner_id: uuid.UUID | None = Field(
        default=None, description="Null: any runner that can read it."
    )
    interval_seconds: int = Field(
        default=300, ge=60, le=30 * 24 * 3600, description="Between two syncs."
    )


class NewSource(SourceChange):
    """A new source."""

    adapter: Literal["git", "gitlab", "folder"]


class SourceOrder(_Body):
    """The new order of the sources."""

    order: list[uuid.UUID] = Field(description="Every source, once.")


class CredentialOut(BaseModel):
    """How a source is read. Never the token itself."""

    kind: str
    name: str | None = Field(description="The name at the runner.")


class ProblemOut(BaseModel):
    """Something that is wrong with the files of a source."""

    code: str
    subject: str
    message: str


class SourceOut(BaseModel):
    """A source and how it is doing."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    adapter: str
    settings: dict[str, Any]
    credential: CredentialOut
    runner_id: uuid.UUID | None
    interval_seconds: int
    activity: Activity
    waiting_for_runner: bool
    last_sync_at: datetime | None
    last_success_at: datetime | None
    last_status: Status
    problems: list[ProblemOut]
    files: int


def _described(library: Library, sources: list[Source]) -> list[SourceOut]:
    states = source_states(library.session, sources)
    return [
        SourceOut.model_validate(
            {
                "id": source.id,
                "name": source.name,
                "adapter": source.adapter,
                "settings": source.settings,
                "credential": _credential_out(source),
                "runner_id": source.runner_id,
                "interval_seconds": source.interval_seconds,
                **{
                    name: getattr(states[source.id], name)
                    for name in states[source.id].__dataclass_fields__
                },
            }
        )
        for source in sources
    ]


def _credential_out(source: Source) -> CredentialOut:
    kind = source.credential_kind
    return CredentialOut(
        kind=kind, name=source.credential if kind == "runner" else None
    )


def _credential(
    given: NoCredential | RunnerCredentialName | StoredToken | None,
) -> Credential | None:
    match given:
        case RunnerCredentialName():
            return RunnerCredential(given.name)
        case StoredToken():
            return StoredCredential(given.token)
        case NoCredential():
            return NO_CREDENTIAL
        case _:
            return None


@router.get("/sources")
def list_sources(
    space: str, user: Person, library: Services
) -> list[SourceOut]:
    """List the sources of a space in their order."""
    return _described(library, list(library.sources.list(user, space)))


@router.post("/sources", status_code=201)
def add_source(
    space: str,
    body: NewSource,
    user: Person,
    library: Services,
    response: Response,
) -> SourceOut:
    """Add a source after the others and queue its first sync."""
    source = library.sources.add(
        user,
        space,
        name=body.name,
        adapter=body.adapter,
        settings=body.settings,
        credential=_credential(body.credential) or NO_CREDENTIAL,
        runner_id=body.runner_id,
        interval=timedelta(seconds=body.interval_seconds),
    )
    response.headers["Location"] = f"/api/spaces/{space}/sources/{source.id}"
    return _described(library, [source])[0]


@router.put("/sources/{source_id}")
def change_source(
    space: str,
    source_id: uuid.UUID,
    body: SourceChange,
    user: Person,
    library: Services,
) -> SourceOut:
    """Change a source and queue a sync."""
    source = library.sources.update(
        user,
        space,
        source_id,
        name=body.name,
        settings=body.settings,
        credential=_credential(body.credential),
        runner_id=body.runner_id,
        interval=timedelta(seconds=body.interval_seconds),
    )
    return _described(library, [source])[0]


@router.delete("/sources/{source_id}", status_code=204)
def remove_source(
    space: str, source_id: uuid.UUID, user: Person, library: Services
) -> None:
    """Remove a source with the files that came from it."""
    with missing_is_fine():
        library.sources.remove(user, space, source_id)


@router.post("/sources/{source_id}/syncs", status_code=202)
def sync_source(
    space: str, source_id: uuid.UUID, user: Person, library: Services
) -> SourceOut:
    """Queue a sync, unless one is waiting already."""
    library.sources.sync_now(user, space, source_id)
    return next(
        source
        for source in list_sources(space, user, library)
        if source.id == source_id
    )


@router.put("/source-order")
def reorder_sources(
    space: str, body: SourceOrder, user: Person, library: Services
) -> list[SourceOut]:
    """Put the sources in an order."""
    library.sources.reorder(user, space, body.order)
    return list_sources(space, user, library)
