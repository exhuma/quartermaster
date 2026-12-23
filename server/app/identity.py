"""Per-request caller identity, propagated via context variables.

The authenticated caller's stable subject (`sub`), a human-readable label,
the caller's validated token claims and their roles are resolved by
:class:`~app.auth.JWTAuthMiddleware` and stored on ``request.state``. REST
route handlers can read them directly from the request, but the services below
them, the WebDAV app and the FastMCP tool functions never receive the
Starlette ``Request`` — so identity must reach them another way.

This module holds that channel: :class:`~contextvars.ContextVar` values that
:class:`~app.identity_middleware.IdentityMiddleware` sets **in the same task
that runs the application** (plain ASGI, not a ``BaseHTTPMiddleware`` whose
downstream runs in a separate task where the contextvar would not propagate).
Kit discovery/read helpers fall back to
:func:`current_sub` so that owner-scoped private kits surface for the caller
without threading a ``subject`` argument through every call site.

Mirrors the correlation-id pattern in :mod:`app.logging_config`, but uses
token-returning ``set``/``reset`` because ASGI apps can nest and each wrapper
must restore exactly the previous value on the way out.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from contextvars import ContextVar, Token
from types import MappingProxyType
from typing import Any

# The caller's stable user id (claim ``QM_OIDC_USER_ID_CLAIM``). ``None``
# outside an authenticated request — callers MUST treat that as "public only".
_auth_sub: ContextVar[str | None] = ContextVar("auth_sub", default=None)
# A human-readable label (preferred_username/email/sub) for UIs and logs.
_auth_label: ContextVar[str | None] = ContextVar("auth_label", default=None)
# The caller's validated token claims (read-only). Server-side pin profiles
# match on them; empty outside an authenticated request.
_NO_CLAIMS: Mapping[str, Any] = MappingProxyType({})
_auth_claims: ContextVar[Mapping[str, Any]] = ContextVar(
    "auth_claims", default=_NO_CLAIMS
)
# The caller's roles, on which app.authz decides. Empty outside an
# authenticated request: no roles, no rights.
_auth_roles: ContextVar[frozenset[str]] = ContextVar(
    "auth_roles", default=frozenset()
)


IdentityTokens = tuple[Token, Token, Token, Token]


def set_identity(
    sub: str | None,
    label: str | None,
    claims: Mapping[str, Any] | None = None,
    roles: Collection[str] = (),
) -> IdentityTokens:
    """Bind the current task's caller identity.

    :param sub: Stable IdP subject, or ``None`` for an unauthenticated caller.
    :param label: Human-readable label, or ``None``.
    :param claims: The caller's validated token claims, or ``None`` for none.
    :param roles: The caller's roles.
    :returns: Reset tokens for :func:`reset_identity`.
    """
    return (
        _auth_sub.set(sub),
        _auth_label.set(label),
        _auth_claims.set(MappingProxyType(dict(claims or {}))),
        _auth_roles.set(frozenset(roles)),
    )


def reset_identity(tokens: IdentityTokens) -> None:
    """Restore the identity captured before the matching :func:`set_identity`.

    :param tokens: The tokens returned by :func:`set_identity`.
    """
    sub_token, label_token, claims_token, roles_token = tokens
    _auth_sub.reset(sub_token)
    _auth_label.reset(label_token)
    _auth_claims.reset(claims_token)
    _auth_roles.reset(roles_token)


def current_sub() -> str | None:
    """Return the caller's stable subject, or ``None`` outside a request."""
    return _auth_sub.get()


def current_label() -> str | None:
    """Return the caller's display label, or ``None`` outside a request."""
    return _auth_label.get()


def current_claims() -> Mapping[str, Any]:
    """Return the caller's validated token claims (empty outside a request)."""
    return _auth_claims.get()


def current_roles() -> frozenset[str]:
    """Return the caller's roles (empty outside a request)."""
    return _auth_roles.get()
