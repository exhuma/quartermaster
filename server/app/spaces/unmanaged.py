"""
Spaces that have lost their managers, and how they get a new one.

The library never lets the last manager leave, but it does not notice when
nobody who could manage a space comes back. A manager counts as gone when they
did not sign in for ``QM_APP_TOKEN_MAX_ABSENCE_DAYS``, the time after which
their app tokens stop as well.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from purveyor.errors import InvalidError, NotFoundError
from purveyor.identity import Principal
from purveyor.spaces.models import Member, RoleGrant, Space
from purveyor.spaces.service import MANAGE
from sqlalchemy import select
from sqlalchemy.orm import Session
from turnstile.identity import FIXED_USER
from turnstile.models import Account

from app.config import get_settings
from app.spaces.library import Library


def unmanaged_spaces(session: Session) -> Sequence[Space]:
    """Return the spaces that nobody who still signs in may manage."""
    people, roles = _present(session)
    managed = {
        space_id
        for space_id, subject, permissions in session.execute(
            select(Member.space_id, Member.subject, Member.permissions)
        )
        if MANAGE in permissions and subject in people
    } | {
        space_id
        for space_id, role, permissions in session.execute(
            select(RoleGrant.space_id, RoleGrant.role, RoleGrant.permissions)
        )
        if MANAGE in permissions and role in roles
    }
    spaces = session.scalars(select(Space).order_by(Space.slug))
    return [space for space in spaces if space.id not in managed]


def _present(session: Session) -> tuple[set[str], set[str]]:
    """Return the ids of the users who still sign in, and all their roles."""
    settings = get_settings()
    if settings.auth_disabled:
        return {FIXED_USER.id}, set(settings.all_roles)
    absence = timedelta(days=settings.app_token_max_absence_days)
    accounts = session.execute(
        select(Account.id, Account.roles).where(
            Account.last_seen_at >= datetime.now(UTC) - absence
        )
    ).all()
    return (
        {user_id for user_id, _ in accounts},
        {role for _, held in accounts for role in held},
    )


def appoint_manager(
    library: Library, admin: Principal, slug: str, user_id: str
) -> None:
    """
    Make a user the manager of a space that has none.

    :raises NotFoundError: If there is no such space, or somebody manages it.
    :raises InvalidError: If nobody with this id has ever signed in.
    """
    session = library.session
    if slug not in {space.slug for space in unmanaged_spaces(session)}:
        raise NotFoundError(f"there is no space {slug!r} without a manager")
    account = session.get(Account, user_id)
    if account is None:
        raise InvalidError("nobody with this user id has signed in")
    library.spaces.appoint_manager(
        admin, slug, subject=account.id, display_name=account.display_name
    )
