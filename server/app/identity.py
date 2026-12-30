"""Per-request caller identity, propagated via a context variable.

Services and the FastMCP tool functions never receive the Starlette
``Request``, so who sends it must reach them another way. This module holds
that channel: :class:`~app.caller_middleware.CallerMiddleware` sets the caller
in the same task that runs the application, and everything below reads it with
the ``current_*`` functions.

Mirrors the correlation-id pattern in :mod:`app.logging_config`, but uses a
token-returning ``set``/``reset`` because ASGI apps can nest and each wrapper
must restore exactly the previous value on the way out.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextvars import ContextVar, Token
from types import MappingProxyType
from typing import Any

from purveyor.identity import Principal
from turnstile.identity import Caller

#: A role that everybody has in spaces who is signed in, whatever the provider
#: says. It is in no other list of roles.
EVERYBODY = "*"

# ``None`` outside an authenticated request: callers MUST treat that as
# "public only", with no roles and no rights.
_caller: ContextVar[Caller | None] = ContextVar("caller", default=None)


def set_caller(caller: Caller | None) -> Token[Caller | None]:
    """Bind the caller for the current task.

    :param caller: Who sends the request, or ``None`` for nobody.
    :returns: Reset token for :func:`reset_caller`.
    """
    return _caller.set(caller)


def reset_caller(token: Token[Caller | None]) -> None:
    """Restore the caller from before the matching :func:`set_caller`.

    :param token: The token returned by :func:`set_caller`.
    """
    _caller.reset(token)


def current_caller() -> Caller | None:
    """Return who sends the request, or ``None`` outside a request."""
    return _caller.get()


def current_principal() -> Principal | None:
    """Return the caller as the library for spaces knows them, or ``None``
    outside a request."""
    caller = _caller.get()
    if caller is None:
        return None
    user = caller.user
    return Principal(
        subject=user.id,
        display_name=user.display_name,
        roles=user.roles | {EVERYBODY},
        is_admin=user.is_admin,
    )


def current_sub() -> str | None:
    """Return the caller's user id, or ``None`` outside a request."""
    caller = _caller.get()
    return caller.user.id if caller else None


def current_label() -> str | None:
    """Return the caller's display name, or ``None`` outside a request."""
    caller = _caller.get()
    return caller.user.display_name if caller else None


def current_claims() -> Mapping[str, Any]:
    """Return the verified claims of the caller's provider token.

    :returns: The claims (read-only), empty for an agent token, for an
        auth-less server and outside a request.
    """
    caller = _caller.get()
    return MappingProxyType(dict(caller.claims) if caller else {})


def current_roles() -> frozenset[str]:
    """Return the caller's roles (empty outside a request)."""
    caller = _caller.get()
    return caller.user.roles if caller else frozenset()
