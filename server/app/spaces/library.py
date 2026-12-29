"""
The services of the library ``purveyor``, for the routes that use them.

The library decides who may do what in a space: whoever has no permission in
one gets the error of a space that does not exist. What it cannot know is
decided here and in :mod:`app.authz`: who may create spaces, that only admins
link roles, and that managers cannot give the kits to somebody who never
agreed.
"""

from __future__ import annotations

import contextlib
from collections.abc import Collection, Iterator
from typing import Annotated

from fastapi import Depends
from purveyor.cipher import Cipher
from purveyor.errors import ConflictError, NotFoundError
from purveyor.identity import Principal
from purveyor.runners.service import RunnerService
from purveyor.sources.service import SourceService
from purveyor.spaces.models import Member, RoleGrant
from purveyor.spaces.service import SpacePolicy, SpaceService
from sqlalchemy.orm import Session, sessionmaker

from app import authz
from app.config import get_settings
from app.database import get_engine
from app.identity import current_caller
from app.spaces.runners import space_cipher

#: The kits and prompts of the space reach the agents of whoever has it. The
#: library adds a permission of its own, to manage the space.
READ = "read"

POLICY = SpacePolicy(permissions=frozenset({READ}))


class Library:
    """The services over one session, whose transaction the caller ends."""

    def __init__(self, session: Session, cipher: Cipher) -> None:
        """
        :param session: What the services read from and write to.
        :param cipher: Encrypts the access tokens of sources.
        """
        self.session = session
        self.spaces = SpaceService(session, POLICY)
        self.sources = SourceService(session, self.spaces, cipher)
        self.runners = RunnerService(session, self.spaces)

    def set_member_permissions(
        self,
        user: Principal,
        slug: str,
        member_id: str,
        permissions: Collection[str],
    ) -> Member:
        """
        Replace the permissions of a member.

        Nobody's agents get the kits of a space without that person agreeing,
        so only an invitation gives :data:`READ` to somebody else.

        :raises ConflictError: If *permissions* would do that.
        """
        # Its lock comes first: they may give the permission up right now.
        space = self.spaces.managed(user, slug)
        member = self.session.get(Member, (space.id, member_id))
        if (
            member is not None
            and member_id != user.subject
            and READ in permissions
            and READ not in member.permissions
        ):
            raise ConflictError(
                "nobody gets the kits of a space without agreeing: "
                "send this person an invitation"
            )
        return self.spaces.set_member_permissions(
            user, slug, member_id, permissions
        )

    def link_role(
        self,
        user: Principal,
        slug: str,
        role: str,
        permissions: Collection[str],
    ) -> tuple[RoleGrant, bool]:
        """
        Give everybody with *role* these permissions, replacing older ones.

        :returns: The link, and whether it is new.
        """
        self._require_linking(user, slug)
        known = {g.role for g in self.spaces.role_grants(user, slug)}
        grant = self.spaces.link_role(user, slug, role, permissions)
        return grant, role not in known

    def unlink_role(self, user: Principal, slug: str, role: str) -> None:
        """Take away what *role* gives in the space."""
        self._require_linking(user, slug)
        self.spaces.unlink_role(user, slug, role)

    def _require_linking(self, user: Principal, slug: str) -> None:
        """
        Check that *user* is an admin and manages the space.

        A linked role puts the kits of a space into the agents of people who
        never agreed to that. Managers alone must not be able to do this.

        :raises app.authz.AccessDeniedError: For a manager who is no admin.
        """
        self.spaces.managed(user, slug)
        authz.require_admin()


def open_library() -> Iterator[Library]:
    """
    FastAPI dependency: the services, in a transaction that ends with the
    route. An error undoes everything.
    """
    settings = get_settings()
    engine = get_engine(settings.database_path)
    with sessionmaker(engine).begin() as session:
        yield Library(session, space_cipher(settings))


def _caller() -> Principal:
    """FastAPI dependency: who sends the request, or whose agent does."""
    caller = current_caller()
    if caller is None:
        raise authz.AccessDeniedError("Sign in first.")
    user = caller.user
    return Principal(
        subject=user.id,
        display_name=user.display_name,
        roles=user.roles,
        is_admin=user.is_admin,
    )


def _person(user: Annotated[Principal, Depends(_caller)]) -> Principal:
    """FastAPI dependency: the person who sends the request, never an agent."""
    authz.require_person()
    return user


@contextlib.contextmanager
def missing_is_fine() -> Iterator[None]:
    """Make a deletion succeed for what does not exist, or is hidden."""
    with contextlib.suppress(NotFoundError):
        yield


Services = Annotated[Library, Depends(open_library, scope="function")]
#: Whoever is signed in, themselves or through an agent.
Reader = Annotated[Principal, Depends(_caller)]
#: Only a person, as for everything that manages a space.
Person = Annotated[Principal, Depends(_person)]
