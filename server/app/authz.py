"""Authorization: what a caller may do, decided from their roles.

The auth *middleware* proves who the caller is and reads their roles from the
token (:mod:`app.roles`); this module decides what those roles allow. It is
the single place that knows, so every surface — REST routers, the WebDAV write
gate — shares one definition.

Two roles matter. The **admin** role covers what belongs to everybody: the
company-wide catalogs and the server-wide functions. The **editor** role
covers a team's own catalog and only counts for members of that team; neither
role replaces the other.
"""

from __future__ import annotations

from collections.abc import Collection

from app.catalog.errors import CatalogAccessError
from app.config import KitLayerConfig, get_settings
from app.identity import current_roles


class AccessDeniedError(Exception):
    """Raised when the caller lacks the role an action needs (→ 403)."""


class PrivateKitAccessError(CatalogAccessError):
    """Raised when a caller references a private kit they do not own.

    Mapped to **404** (not 403) so the server never confirms that another
    user's private kit exists.
    """


def is_admin(roles: Collection[str]) -> bool:
    """Return whether *roles* include the admin role (``QM_ADMIN_ROLE``).

    :param roles: The caller's roles, e.g.
        :func:`app.identity.current_roles`.
    """
    return get_settings().admin_role in roles


def is_editor(roles: Collection[str]) -> bool:
    """Return whether *roles* include the editor role (``QM_EDITOR_ROLE``).

    This alone allows nothing: see :func:`may_edit_layer`.

    :param roles: The caller's roles.
    """
    return get_settings().editor_role in roles


def may_edit_layer(roles: Collection[str], layer: KitLayerConfig) -> bool:
    """Return whether *roles* allow changing *layer*.

    A company-wide layer needs the admin role; a team's layer needs the editor
    role and membership of that team. Whether the layer is read-only is a
    separate question.

    :param roles: The caller's roles.
    :param layer: The configured layer to change.
    """
    if layer.role is None:
        return is_admin(roles)
    return is_editor(roles) and layer.role in roles


def admin_required() -> AccessDeniedError:
    """Return the error for a caller without the admin role."""
    return AccessDeniedError(
        f"This requires the {get_settings().admin_role!r} role."
    )


def layer_right_required(layer: KitLayerConfig) -> AccessDeniedError:
    """Return the error for a caller who may see *layer* but not change it."""
    if layer.role is None:
        return admin_required()
    return AccessDeniedError(
        f"This requires the {get_settings().editor_role!r} role and "
        f"membership of the team {layer.name!r}."
    )


def foreign_kit_unchangeable() -> AccessDeniedError:
    """Return the error for changing a kit another team offers."""
    return AccessDeniedError(
        "This kit belongs to another team; only that team can change it."
    )


def require_admin() -> None:
    """FastAPI dependency letting only admins through.

    :raises AccessDeniedError: When the caller is not an admin (→ 403).
    """
    if not is_admin(current_roles()):
        raise admin_required()
