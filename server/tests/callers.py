"""Set who calls, for tests that need no request."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from contextvars import Token
from typing import Any

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send
from turnstile.identity import Caller, Principal

from app.identity import reset_caller, set_caller

ADMIN = "ai-skill-admin"
EDITOR = "ai-skill-editor"


def set_identity(
    sub: str | None,
    label: str | None = None,
    claims: Mapping[str, Any] | None = None,
    roles: Collection[str] = (),
    *,
    in_person: bool = True,
) -> Token[Caller | None]:
    """Make *sub*, by default in person, the caller of what follows."""
    return set_caller(
        Caller(
            user=Principal(
                id=sub or "somebody",
                display_name=label or "",
                roles=frozenset(roles),
                is_admin=in_person and ADMIN in roles,
            ),
            in_person=in_person,
            claims=claims or {},
        )
    )


reset_identity = reset_caller


class ActingAs:
    """ASGI middleware: the header ``X-Test-Sub`` names the caller."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        sub = Headers(scope=scope).get("X-Test-Sub")
        token = set_identity(sub) if sub else set_caller(None)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_caller(token)
