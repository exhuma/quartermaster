"""
Spaces, the people in them, and invitations.

Thin routing layer: the library ``purveyor`` checks the permissions
(:mod:`app.spaces.library`). Reading what a space is and who is in it is for
everybody in the space; the rest needs a person who manages it.

URL shape:
  GET, POST        /api/spaces
  GET, PUT, DELETE /api/spaces/{space}
  GET              /api/spaces/{space}/members
  PUT, DELETE      /api/spaces/{space}/members/{user_id}
  GET, PUT, DELETE /api/spaces/{space}/roles        (?role= names one)
  GET, POST        /api/spaces/{space}/invitations
  DELETE           /api/spaces/{space}/invitations/{invitation_id}
  POST             /api/invitation-previews         → what a token offers
  POST             /api/memberships                 → accept an invitation
  GET              /api/unmanaged-spaces            (admins)
  PUT              /api/unmanaged-spaces/{space}/manager
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, Query, Response
from purveyor.spaces.models import Member, Space
from pydantic import BaseModel, ConfigDict, Field

from app.authz import require_admin, require_space_creator
from app.catalog.router_base import new_api_router
from app.spaces import unmanaged
from app.spaces.library import (
    Library,
    Person,
    Reader,
    Services,
    missing_is_fine,
)

router = new_api_router(prefix="/api", tags=["spaces"])

Permission = Literal["read", "manage"]
RoleName = Annotated[str, Query(description="Name of the role.")]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewSpace(_Body):
    """A new space."""

    slug: str = Field(
        description="1 to 63 lower-case letters, digits and hyphens. It can "
        "never be changed, or used for another space."
    )
    name: str
    description: str = ""


class SpaceChange(_Body):
    """Everything a manager can change about a space."""

    name: str
    description: str
    accepts_shared_runners: bool


class Permissions(_Body):
    """The permissions to give. They replace the present ones."""

    permissions: list[Permission] = Field(min_length=1)


class NewInvitation(Permissions):
    """A new invitation."""

    note: str = Field(default="", description="Shown to the managers only.")


class InvitationToken(_Body):
    """The secret part of an invitation link."""

    token: str = Field(max_length=200)


class NewManager(_Body):
    """The user who becomes a manager."""

    user_id: str = Field(min_length=1, max_length=255)


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SpaceName(_Out):
    """A space, as somebody outside of it may see it."""

    slug: str
    name: str


class SpaceOut(SpaceName):
    """A space, and what the caller may do in it."""

    description: str
    accepts_shared_runners: bool
    permissions: list[Permission]


class MemberOut(BaseModel):
    """A person in a space."""

    user_id: str
    display_name: str
    permissions: list[Permission]
    joined_at: datetime


class RoleOut(_Out):
    """A linked role of the identity provider."""

    role: str
    permissions: list[Permission]


class InvitationOut(_Out):
    """An open invitation."""

    id: uuid.UUID
    note: str
    permissions: list[Permission]
    expires_at: datetime


class CreatedInvitation(InvitationOut):
    """An invitation with its token, which cannot be read again."""

    token: str


class InvitationPreview(SpaceName):
    """What an invitation offers."""

    description: str
    permissions: list[Permission]
    expires_at: datetime


def _space(library: Library, user: Reader, space: Space) -> SpaceOut:
    held = library.spaces.permissions(user, space.id)
    return SpaceOut.model_validate(
        {
            "slug": space.slug,
            "name": space.name,
            "description": space.description,
            "accepts_shared_runners": space.accepts_shared_runners,
            "permissions": sorted(held),
        }
    )


def _member(member: Member) -> MemberOut:
    return MemberOut.model_validate(
        {
            "user_id": member.subject,
            "display_name": member.display_name,
            "permissions": member.permissions,
            "joined_at": member.joined_at,
        }
    )


@router.get("/spaces")
def list_spaces(user: Reader, library: Services) -> list[SpaceOut]:
    """List the spaces the caller is in."""
    return [
        _space(library, user, space)
        for space, _ in library.spaces.visible(user)
    ]


@router.post(
    "/spaces",
    status_code=201,
    dependencies=[Depends(require_space_creator)],
)
def create_space(
    body: NewSpace, user: Person, library: Services, response: Response
) -> SpaceOut:
    """Create a space. Its creator gets both permissions."""
    space = library.spaces.create(
        user, slug=body.slug, name=body.name, description=body.description
    )
    response.headers["Location"] = f"/api/spaces/{space.slug}"
    return _space(library, user, space)


@router.get("/spaces/{space}")
def get_space(space: str, user: Reader, library: Services) -> SpaceOut:
    """Return one space the caller is in."""
    return _space(library, user, library.spaces.get(user, space))


@router.put("/spaces/{space}")
def change_space(
    space: str, body: SpaceChange, user: Person, library: Services
) -> SpaceOut:
    """Change the name, the description and the use of shared runners."""
    changed = library.spaces.update(
        user,
        space,
        name=body.name,
        description=body.description,
        accepts_shared_runners=body.accepts_shared_runners,
    )
    return _space(library, user, changed)


@router.delete("/spaces/{space}", status_code=204)
def delete_space(space: str, user: Person, library: Services) -> None:
    """Delete a space with its sources and their files."""
    with missing_is_fine():
        library.spaces.delete(user, space)


@router.get("/spaces/{space}/members")
def list_members(
    space: str, user: Reader, library: Services
) -> list[MemberOut]:
    """List the people in a space by name."""
    return [_member(m) for m in library.spaces.members(user, space)]


@router.put("/spaces/{space}/members/{user_id}")
def change_member(
    space: str,
    user_id: str,
    body: Permissions,
    user: Person,
    library: Services,
) -> MemberOut:
    """Replace the permissions of a member. Only an invitation gives `read` to
    somebody else."""
    return _member(
        library.set_member_permissions(user, space, user_id, body.permissions)
    )


@router.delete("/spaces/{space}/members/{user_id}", status_code=204)
def remove_member(
    space: str, user_id: str, user: Person, library: Services
) -> None:
    """Remove a member. Everybody may remove themselves."""
    with missing_is_fine():
        library.spaces.remove_member(user, space, user_id)


@router.get("/spaces/{space}/roles")
def list_roles(space: str, user: Person, library: Services) -> list[RoleOut]:
    """List the linked roles, for the managers of the space."""
    library.spaces.managed(user, space)
    return [
        RoleOut.model_validate(grant)
        for grant in library.spaces.role_grants(user, space)
    ]


@router.put("/spaces/{space}/roles")
def link_role(
    space: str,
    role: RoleName,
    body: Permissions,
    user: Person,
    library: Services,
    response: Response,
) -> RoleOut:
    """Give everybody with a role these permissions; only for admins who
    manage the space."""
    grant, new = library.link_role(user, space, role, body.permissions)
    response.status_code = 201 if new else 200
    return RoleOut.model_validate(grant)


@router.delete("/spaces/{space}/roles", status_code=204)
def unlink_role(
    space: str, role: RoleName, user: Person, library: Services
) -> None:
    """Take the permissions of a role away; only for admins who manage the
    space."""
    with missing_is_fine():
        library.unlink_role(user, space, role)


@router.get("/spaces/{space}/invitations")
def list_invitations(
    space: str, user: Person, library: Services
) -> list[InvitationOut]:
    """List the open invitations, those that end soon first."""
    return [
        InvitationOut.model_validate(invitation)
        for invitation in library.spaces.invitations(user, space)
    ]


@router.post("/spaces/{space}/invitations", status_code=201)
def invite(
    space: str,
    body: NewInvitation,
    user: Person,
    library: Services,
    response: Response,
) -> CreatedInvitation:
    """Create an invitation that works once. Only this answer has its
    token."""
    invitation, token = library.spaces.invite(
        user, space, body.permissions, note=body.note
    )
    response.headers["Location"] = (
        f"/api/spaces/{space}/invitations/{invitation.id}"
    )
    shown = InvitationOut.model_validate(invitation).model_dump()
    return CreatedInvitation(**shown, token=token)


@router.delete("/spaces/{space}/invitations/{invitation_id}", status_code=204)
def withdraw_invitation(
    space: str, invitation_id: uuid.UUID, user: Person, library: Services
) -> None:
    """Withdraw an invitation, so that its token stops working."""
    with missing_is_fine():
        library.spaces.withdraw_invitation(user, space, invitation_id)


@router.post("/invitation-previews")
def preview_invitation(
    body: InvitationToken, _user: Person, library: Services
) -> InvitationPreview:
    """Return what an invitation offers, without accepting it."""
    space, invitation = library.spaces.invited_to(body.token)
    return InvitationPreview.model_validate(
        {
            "slug": space.slug,
            "name": space.name,
            "description": space.description,
            "permissions": invitation.permissions,
            "expires_at": invitation.expires_at,
        }
    )


@router.post("/memberships", status_code=201)
def accept_invitation(
    body: InvitationToken, user: Person, library: Services, response: Response
) -> SpaceOut:
    """Accept an invitation: become a member of its space."""
    space = library.spaces.accept_invitation(user, body.token)
    response.headers["Location"] = f"/api/spaces/{space.slug}"
    return _space(library, user, space)


@router.get("/unmanaged-spaces", dependencies=[Depends(require_admin)])
def list_unmanaged_spaces(library: Services) -> list[SpaceName]:
    """List the spaces whose managers do not sign in any more."""
    return [
        SpaceName.model_validate(space)
        for space in unmanaged.unmanaged_spaces(library.session)
    ]


@router.put(
    "/unmanaged-spaces/{space}/manager",
    status_code=204,
    dependencies=[Depends(require_admin)],
)
def appoint_manager(
    space: str, body: NewManager, user: Person, library: Services
) -> None:
    """Give a space without a manager a new one."""
    unmanaged.appoint_manager(library, user, space, body.user_id)
