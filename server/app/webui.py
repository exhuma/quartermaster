"""
Serve the built single-page web UI.

The shell and its assets are public: the SPA is static JavaScript, and it must
load before anybody is signed in. It holds no configuration of the deployment;
it asks ``/auth/session`` who is signed in and ``/api`` for the rest. When
``settings.webui_dist`` does not exist (local dev, tests) nothing is mounted
and the API/MCP are unaffected.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import _WEBUI_DIST_DEFAULT

logger = logging.getLogger(__name__)


def _dist_dir() -> Path:
    """
    Resolve the web-UI build directory without constructing Settings.

    Reading the env var directly keeps app construction free of the
    required-settings validation.

    :returns: The configured (or default) ``webui_dist`` path.
    """
    return Path(os.environ.get("QM_WEBUI_DIST", str(_WEBUI_DIST_DEFAULT)))


def mount_webui(app: FastAPI) -> None:
    """
    Mount the SPA and its assets when a build exists.

    :param app: The FastAPI application.
    """
    dist = _dist_dir()
    index_file = dist / "index.html"
    if not index_file.is_file():
        logger.info("Web UI not mounted: no build at %s", dist)
        return

    assets_dir = dist / "assets"
    if assets_dir.is_dir():
        app.mount(
            "/assets",
            StaticFiles(directory=assets_dir),
            name="webui-assets",
        )

    async def _serve_index() -> FileResponse:
        return FileResponse(index_file, headers={"Cache-Control": "no-store"})

    app.add_api_route(
        "/", _serve_index, methods=["GET"], include_in_schema=False
    )

    # SPA history-mode fallback: any other path returns the shell so
    # client-side routes survive a full-page refresh. Paths of the API, the
    # sign-in and MCP are excluded so an unknown one still yields a real 404.
    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> FileResponse:
        if full_path.partition("/")[0] in ("api", "auth", "kits"):
            raise HTTPException(status_code=404)
        return FileResponse(index_file, headers={"Cache-Control": "no-store"})

    logger.info("Web UI mounted from %s", dist)
