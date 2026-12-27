"""Private-prompt API (owner-scoped), read-only.

A private prompt is a Markdown file visible only to its owner. These routes
are gated by **ownership**, not a role: any authenticated user may
read their own private prompts. Every read is
confined to the caller's private root (``private_root_for(sub)``) by passing
``root=`` to the shared :mod:`app.services.prompt_catalog_service`
functions. Mirrors ``app.routers.private_kits``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request, status

from app.catalog.router_base import new_api_router
from app.private_prompts import private_root_for
from app.prompt_catalog import list_private_prompts
from app.services import prompt_catalog_service as svc

router = new_api_router(prefix="/api/private-prompts", tags=["private-prompts"])


def _subject(request: Request) -> str:
    """Return the authenticated caller's stable subject, or 401."""
    sub = getattr(request.state, "auth_sub", "") or ""
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No authenticated user.",
        )
    return sub


def _root(request: Request) -> Path:
    """Return the caller's owner-scoped private-prompt root."""
    return private_root_for(_subject(request))


@router.get("")
def list_own_private_prompts(request: Request) -> list[dict[str, Any]]:
    """List the caller's own private prompts (never anyone else's)."""
    prompts = list_private_prompts(_subject(request))
    return [
        {
            "name": p.name,
            "title": p.title,
            "description": p.description,
            "broken": p.broken,
            "error": p.error,
        }
        for p in prompts
    ]


@router.get("/{name}")
def get_private_prompt(name: str, request: Request) -> dict[str, Any]:
    """Return detail for one of the caller's private prompts (404 otherwise)."""
    return svc.get_prompt_detail(name, root=_root(request))
