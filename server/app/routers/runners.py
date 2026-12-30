"""
The runners: programs that read the sources of spaces.

Thin routing layer over the library ``purveyor``. The runners of a space
belong to the people who manage it, the shared ones to the admins. The
interface that the runners themselves use is at
:data:`app.spaces.RUNNER_PREFIX`.

URL shape:
  GET, POST /api/spaces/{space}/runners
  DELETE    /api/spaces/{space}/runners/{runner_id}
  GET, POST /api/shared-runners              (admins)
  DELETE    /api/shared-runners/{runner_id}  (admins)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Depends, Response
from purveyor.builtin import BUILT_IN_ID
from purveyor.errors import ConflictError
from purveyor.runners.capabilities import EVERY_SPACE, Offer
from purveyor.runners.models import Runner
from purveyor.runners.service import capabilities
from pydantic import BaseModel, ConfigDict, Field

from app.authz import require_admin
from app.catalog.router_base import new_api_router
from app.config import get_settings
from app.spaces.library import Person, Services, missing_is_fine

router = new_api_router(prefix="/api", tags=["runners"])
for_admins = [Depends(require_admin)]

#: A runner asks for work at least every half a minute.
_SILENCE = timedelta(minutes=2)


class NewRunner(BaseModel):
    """A new runner."""

    model_config = ConfigDict(extra="forbid")

    name: str


class RunnerOut(BaseModel):
    """A runner and what it can read."""

    id: uuid.UUID
    name: str
    shared: bool = Field(description="Whether it works for every space.")
    built_in: bool = Field(description="Whether this server starts it.")
    online: bool = Field(description="Whether it asked for work lately.")
    created_at: datetime
    last_seen_at: datetime | None
    adapters: list[str]
    hosts: list[str] = Field(description="Servers it may read from.")
    folders: list[str]
    credentials: list[str] = Field(description="Names of access tokens.")


class CreatedRunner(RunnerOut):
    """A new runner with its token, which cannot be read again."""

    token: str


def _described(runner: Runner, space: str | None = None) -> RunnerOut:
    """Describe a runner, with only what *space* may use of it if given."""
    able = capabilities(runner)
    allowed = {space, EVERY_SPACE}

    def names(offers: tuple[Offer, ...]) -> list[str]:
        return sorted(
            offer.name
            for offer in offers
            if space is None or not allowed.isdisjoint(offer.spaces)
        )

    seen = runner.last_seen_at
    return RunnerOut(
        id=runner.id,
        name=runner.name,
        shared=runner.shared,
        built_in=runner.id == BUILT_IN_ID,
        online=seen is not None and datetime.now(UTC) - seen < _SILENCE,
        created_at=runner.created_at,
        last_seen_at=seen,
        adapters=sorted(able.adapters),
        hosts=names(able.hosts),
        folders=names(able.folders),
        credentials=names(able.credentials),
    )


@router.get("/spaces/{space}/runners")
def list_space_runners(
    space: str, user: Person, library: Services
) -> list[RunnerOut]:
    """List the runners that may work for a space: its own, and the shared
    ones if it accepts them."""
    return [_described(r, space) for r in library.runners.usable(user, space)]


@router.post("/spaces/{space}/runners", status_code=201)
def create_space_runner(
    space: str,
    body: NewRunner,
    user: Person,
    library: Services,
    response: Response,
) -> CreatedRunner:
    """Create a runner for a space. Only this answer has its token."""
    runner, token = library.runners.create(user, space, name=body.name)
    response.headers["Location"] = f"/api/spaces/{space}/runners/{runner.id}"
    return CreatedRunner(**_described(runner).model_dump(), token=token)


@router.delete("/spaces/{space}/runners/{runner_id}", status_code=204)
def delete_space_runner(
    space: str, runner_id: uuid.UUID, user: Person, library: Services
) -> None:
    """Delete a runner of a space. Its token stops working at once."""
    with missing_is_fine():
        library.runners.delete(user, space, runner_id)


@router.get("/shared-runners", dependencies=for_admins)
def list_shared_runners(user: Person, library: Services) -> list[RunnerOut]:
    """List the shared runners."""
    return [_described(runner) for runner in library.runners.shared(user)]


@router.post("/shared-runners", status_code=201, dependencies=for_admins)
def create_shared_runner(
    body: NewRunner, user: Person, library: Services, response: Response
) -> CreatedRunner:
    """Create a runner for all spaces that accept shared runners."""
    runner, token = library.runners.create_shared(user, name=body.name)
    response.headers["Location"] = f"/api/shared-runners/{runner.id}"
    return CreatedRunner(**_described(runner).model_dump(), token=token)


@router.delete(
    "/shared-runners/{runner_id}", status_code=204, dependencies=for_admins
)
def delete_shared_runner(
    runner_id: uuid.UUID, user: Person, library: Services
) -> None:
    """Delete a shared runner. Its token stops working at once."""
    if runner_id == BUILT_IN_ID and get_settings().built_in_runner:
        raise ConflictError(
            "the built-in runner is on: the operator has to set "
            "QM_BUILT_IN_RUNNER=false first"
        )
    library.runners.delete_shared(user, runner_id)
