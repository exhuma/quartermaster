"""ASGI middleware that carries the caller's identity into every surface.

:class:`~app.auth.JWTAuthMiddleware` resolves the caller and writes
``auth_sub``/``auth_label``/``auth_claims``/``auth_roles`` onto
``request.state``, which Starlette backs with ``scope["state"]``. This
middleware reads that dict and binds the context variables of
:mod:`app.identity`, so the REST routes, the WebDAV app and the MCP tools all
learn the caller the same way.

Why plain ASGI and not ``BaseHTTPMiddleware``: the latter runs its downstream
in a separate anyio task, so any :class:`~contextvars.ContextVar` set inside
``dispatch`` does not reliably reach the application. It must therefore be the
**innermost** middleware: everything below it (threads of sync routes and of
the WebDAV app included) then runs in a copy of the context set here.
"""

from __future__ import annotations

from starlette.types import ASGIApp, Receive, Scope, Send

from app.identity import reset_identity, set_identity


class IdentityMiddleware:
    """Bind caller identity from ``scope["state"]`` around the wrapped app."""

    def __init__(self, app: ASGIApp) -> None:
        """
        :param app: The ASGI application to delegate to once identity is
            bound.
        """
        self.app = app

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """Set identity contextvars for HTTP requests, then delegate.

        Non-HTTP scopes (``lifespan``, ``websocket``) pass straight through so
        the wrapped app's own lifespan/handshake handling is untouched.
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        state = scope.get("state") or {}
        tokens = set_identity(
            state.get("auth_sub"),
            state.get("auth_label"),
            state.get("auth_claims"),
            state.get("auth_roles", ()),
        )
        try:
            await self.app(scope, receive, send)
        finally:
            reset_identity(tokens)
