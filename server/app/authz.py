"""Authorization: what a caller may do.

The sign-in proves who the caller is and reads their roles from the claims of
the provider (:mod:`app.sign_in`); this module decides what that allows. It is
the single place that knows, so all routes share one definition.

**Agents manage nothing**: whatever changes something or shows data of admins
needs a person, signed in with a browser. Beyond that two roles matter. The
**admin** role covers what belongs to everybody: the company-wide catalogs and
the server-wide functions. The **editor** role covers a team's own catalog and
only counts for members of that team; neither role replaces the other.
"""

from __future__ import annotations

from app.catalog.errors import CatalogAccessError
from app.config import KitLayerConfig, get_settings
from app.identity import current_caller, current_roles


class AccessDeniedError(Exception):
    """Raised when the caller may not do this (→ 403)."""


class PrivateKitAccessError(CatalogAccessError):
    """Raised when a caller references a private kit they do not own.

    Mapped to **404** (not 403) so the server never confirms that another
    user's private kit exists.
    """


def is_person() -> bool:
    """Return whether a person sends the request, and not an agent."""
    caller = current_caller()
    return caller is not None and caller.in_person


def is_admin() -> bool:
    """Return whether the caller is a person with the role
    ``QM_ADMIN_ROLE``."""
    caller = current_caller()
    return caller is not None and caller.user.is_admin


def is_editor() -> bool:
    """Return whether the caller is a person with the role
    ``QM_EDITOR_ROLE``.

    This alone allows nothing: see :func:`may_edit_layer`.
    """
    return is_person() and get_settings().editor_role in current_roles()


def may_edit_layer(layer: KitLayerConfig) -> bool:
    """Return whether the caller may change *layer*.

    A company-wide layer needs an admin; a team's layer needs an editor who is
    a member of that team. Whether the layer is read-only is a separate
    question.

    :param layer: The configured layer to change.
    """
    if layer.role is None:
        return is_admin()
    return is_editor() and layer.role in current_roles()


def layer_right_required(layer: KitLayerConfig) -> AccessDeniedError:
    """Return the error for a caller who may see a team's *layer* but not
    change it."""
    return AccessDeniedError(
        f"This requires the {get_settings().editor_role!r} role and "
        f"membership of the team {layer.name!r}."
    )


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
