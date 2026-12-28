"""ASGI middleware that finds out who sends a request.

It asks the sign-in (:mod:`app.sign_in`) and binds the caller to the context
variable of :mod:`app.identity`, so that the REST routes and the MCP tools
learn it the same way. Requests to a protected path without a valid sign-in
end here.

Why plain ASGI and not ``BaseHTTPMiddleware``: the latter runs its downstream
in a separate anyio task, so any :class:`~contextvars.ContextVar` set inside
``dispatch`` does not reliably reach the application. It must therefore be the
**innermost** middleware: everything below it (threads of sync routes
included) then runs in a copy of the context set here.
"""

from __future__ import annotations

import base64
import binascii
import logging
from collections.abc import Callable
from dataclasses import replace

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from turnstile.errors import (
    ForbiddenError,
    UnauthorizedError,
    UnavailableError,
)
from turnstile.identity import Caller
from turnstile.web import SignIn

from app.config import Settings
from app.identity import reset_caller, set_caller
from app.spaces import is_runner_path

logger = logging.getLogger(__name__)

# Only data surfaces are protected: the REST API and the MCP mount. The web UI
# shell and the discovery documents are public: they must load before anybody
# is signed in. The routes below ``/auth`` check their callers themselves.
_PROTECTED = ("/api", "/kits")
# Swagger UI and its schema live under ``/api`` (so that the root ``/docs`` is
# free for the rendered docs site), but the API contract is public.
_PUBLIC = frozenset({"/api/docs", "/api/openapi.json"})
_METRICS = "/metrics"
_BASIC_CHALLENGE = 'Basic realm="Instructions metrics"'


def _is_protected(path: str) -> bool:
    """Return whether *path* belongs to the REST API or the MCP mount."""
    if path in _PUBLIC or is_runner_path(path):
        return False
    return any(
        path == prefix or path.startswith(f"{prefix}/") for prefix in _PROTECTED
    )


class CallerMiddleware:
    """
    Bind the caller around the wrapped app, or answer 401, 403 or 503.

    ``/metrics`` takes an agent token as the password of HTTP Basic, because
    Prometheus cannot sign in any other way.
    """

    def __init__(
        self, app: ASGIApp, sign_in: SignIn, settings: Settings
    ) -> None:
        """
        :param app: The ASGI application to delegate to.
        :param sign_in: Recognises the callers.
        :param settings: Application settings.
        """
        self.app = app
        self._sign_in = sign_in
        # Whoever reaches a server without sign-in has the rights of all teams.
        self._fixed_roles = (
            settings.all_roles if settings.auth_disabled else None
        )
        self._protects_metrics = (
            settings.metrics_prometheus_enabled
            and not settings.metrics_allow_anonymous
            and not settings.auth_disabled
        )
        self._bearer_challenge = {
            "WWW-Authenticate": (
                'Bearer realm="Instructions MCP", '
                f'resource_metadata="{settings.oauth_metadata_url}", '
                f'scope="{" ".join(settings.oauth_scopes)}"'
            )
        }

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """Handle HTTP requests; pass other scopes straight through."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        caller = None
        if self._protects_metrics and request.url.path == _METRICS:
            caller = await self._find(
                request, self._scraper, {"WWW-Authenticate": _BASIC_CHALLENGE}
            )
        elif _is_protected(request.url.path):
            caller = await self._find(
                request, self._caller, self._bearer_challenge
            )
        if isinstance(caller, JSONResponse):
            await caller(scope, receive, send)
            return
        token = set_caller(caller)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_caller(token)

    async def _find(
        self,
        request: Request,
        ask: Callable[[Request], Caller],
        challenge: dict[str, str],
    ) -> Caller | JSONResponse:
        """
        Return who sends *request*, or the answer that refuses it.

        :param request: The incoming request.
        :param ask: Names the caller. It runs in a worker thread, as it may
            have to wait for the database or the identity provider.
        :param challenge: Headers that say how to sign in.
        """
        try:
            return await run_in_threadpool(ask, request)
        except UnauthorizedError as error:
            return _refusal(401, error, challenge)
        except ForbiddenError as error:
            return _refusal(403, error)
        except UnavailableError as error:
            logger.warning("Sign-in unavailable: %s", error)
            return _refusal(503, error)

    def _caller(self, request: Request) -> Caller:
        """Return who sends a request to the API or the MCP endpoint."""
        caller = self._sign_in.caller(request)
        if self._fixed_roles is None:
            return caller
        user = replace(caller.user, roles=self._fixed_roles)
        return replace(caller, user=user)

    def _scraper(self, request: Request) -> Caller:
        """Return whose agent token is the password of a metrics request."""
        scheme, _, value = request.headers.get("Authorization", "").partition(
            " "
        )
        try:
            if scheme.lower() != "basic":
                raise UnauthorizedError("an agent token is needed")
            _, _, password = (
                base64.b64decode(value, validate=True).decode().partition(":")
            )
        except (binascii.Error, UnicodeDecodeError) as error:
            raise UnauthorizedError("malformed credentials") from error
        return self._sign_in.agent(password)


def _refusal(
    status: int, error: Exception, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status, headers)
