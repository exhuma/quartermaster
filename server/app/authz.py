"""Authorization: what a caller may do.

The sign-in proves who the caller is and reads their roles from the claims of
the provider (:mod:`app.sign_in`); this module decides what that allows. It is
the single place that knows, so all routes share one definition.

**Agents manage nothing**: whatever changes something or shows data of admins
needs a person, signed in with a browser. Beyond that the **admin** role covers
the server-wide functions. It gives no kits: what somebody may do in a space is
decided by the space (:mod:`app.spaces.library`), and what they may read by
:mod:`app.visibility`.
"""

from __future__ import annotations

from app.config import get_settings
from app.identity import current_caller, current_roles


class AccessDeniedError(Exception):
    """Raised when the caller may not do this (→ 403)."""


def is_person() -> bool:
    """Return whether a person sends the request, and not an agent."""
    caller = current_caller()
    return caller is not None and caller.in_person


def is_admin() -> bool:
    """Return whether the caller is a person with the role
    ``QM_ADMIN_ROLE``."""
    caller = current_caller()
    return caller is not None and caller.user.is_admin


def require_person() -> None:
    """FastAPI dependency letting only people through, no agents.

    :raises AccessDeniedError: When an agent sends the request (→ 403).
    """
    if not is_person():
        raise AccessDeniedError(
            "Agents cannot do this. Use the web interface in a browser."
        )


def may_create_spaces() -> bool:
    """Return whether the caller is a person who may create spaces: with one
    of the roles in ``QM_SPACE_CREATOR_ROLES``, or anybody if it is empty."""
    wanted = get_settings().space_creator_roles
    return is_person() and (
        not wanted or not wanted.isdisjoint(current_roles())
    )


def require_space_creator() -> None:
    """FastAPI dependency letting only those through who may create spaces.

    :raises AccessDeniedError: When the caller may not (→ 403).
    """
    require_person()
    if not may_create_spaces():
        raise AccessDeniedError("Your roles do not let you create spaces.")


def require_admin() -> None:
    """FastAPI dependency letting only admins through.

    :raises AccessDeniedError: When the caller is not an admin (→ 403).
    """
    require_person()
    if not is_admin():
        raise AccessDeniedError(
            f"This requires the {get_settings().admin_role!r} role."
        )
