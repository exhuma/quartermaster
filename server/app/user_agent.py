"""
Registered-User-Agent gate for client identification.

Every authenticated request must come from an identifiable client:

- **Browsers** (the web UI) send a ``User-Agent`` starting with
  ``Mozilla/…`` and are allowed by default — browsers cannot set a custom
  ``User-Agent`` from JavaScript.
- **Programmatic clients** (scripts hitting the REST API) send a custom
  ``User-Agent``, which a person must first register on the Connect page.
  An unregistered one is refused with **403** and a pointer to that page.

The gate covers **only the REST API** (``/api``). The MCP endpoint, the
health probe, the OAuth well-known documents, the Swagger docs and the
interface for runners are all exempt. This uniquely identifies REST
clients; it is not a strong security gate (a client may spoof a browser
``User-Agent``).
"""

from __future__ import annotations

import logging
import re

from starlette.middleware.base import (
    BaseHTTPMiddleware,
    RequestResponseEndpoint,
)
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.config import get_settings
from app.spaces import is_runner_path
from app.storage import client_registry

logger = logging.getLogger(__name__)

# Browser User-Agents conventionally begin with "Mozilla/<n>" (Chrome,
# Firefox, Safari, Edge all do). Non-browser clients (curl, httpx, node,
# coding-agent SDKs) do not, so they fall through to the registry check.
_BROWSER_UA_RE = re.compile(r"^Mozilla/\d", re.IGNORECASE)

# Swagger UI + its schema live under ``/api`` (so the root ``/docs`` is free
# for the rendered docs site) but must stay reachable by any client — Swagger
# was UA-exempt when it served from ``/docs``, and OpenAPI generators fetch the
# schema without a browser User-Agent. Exempt both explicitly.
_SWAGGER_PATHS = frozenset({"/api/docs", "/api/openapi.json"})


def _is_exempt(path: str) -> bool:
    """
    Return whether a request bypasses the User-Agent gate.

    The gate covers only the REST API, so anything outside ``/api`` (the
    MCP mount, health, well-known docs) is exempt, as are the Swagger docs
    and the interface for runners, which have tokens of their own.

    :param path: Request path.
    :returns: ``True`` if the request bypasses the gate.
    """
    return (
        not path.startswith("/api/")
        or path in _SWAGGER_PATHS
        or is_runner_path(path)
    )


class UserAgentMiddleware(BaseHTTPMiddleware):
    """Refuse requests from unregistered, non-browser User-Agents."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """
        Allow browsers and registered clients; refuse the rest.

        :param request: Incoming request.
        :param call_next: Downstream handler.
        :returns: The downstream response, or ``403`` for an
            unrecognised client.
        """
        if _is_exempt(request.url.path):
            return await call_next(request)

        user_agent = request.headers.get("user-agent", "")
        if _BROWSER_UA_RE.match(user_agent):
            return await call_next(request)

        settings = get_settings()
        if client_registry.is_registered(
            settings.client_registry_path, user_agent
        ):
            return await call_next(request)

        logger.info("Refused unregistered User-Agent: %r", user_agent)
        return JSONResponse(
            status_code=403,
            content={
                "detail": (
                    "Unrecognised client. Register its User-Agent on the "
                    f"Connect page, {settings.server_origin}/connect, then "
                    "retry. Browsers are allowed automatically."
                )
            },
        )
