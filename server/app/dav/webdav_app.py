"""
Embedded WebDAV endpoint for authoring the kit catalog.

Mounts a ``wsgidav`` filesystem provider (bridged to ASGI via ``a2wsgi``)
over the **same** kit roots the MCP reads — so a file written through a
mounted drive is visible to the next ``get_kit`` call with no restart (kit
reads are uncached). Cross-OS native mounting (macOS Finder, Windows
"Map network drive", Linux GVfs/davfs2) plus ``rclone`` as a fallback.

Authentication is handled **upstream** by ``JWTAuthMiddleware`` (HTTP Basic
``username:app-token`` on the ``/dav`` prefix), so wsgidav itself runs with
anonymous access — it never sees credentials it would need to validate. What
the authenticated caller reaches and may change is decided in front of it, by
:class:`app.dav.access.LayerGuard`.

**Single-layer mode** (``QM_KITS_ROOT`` only):
  The catalog is exposed at ``/dav/`` — the same URL structure as before.

**Multi-layer mode** (``QM_KIT_LAYERS_FILE`` TOML or ``QM_KIT_LAYERS`` JSON):
  Each named layer is exposed at ``/dav/{layer_name}/``. The bare ``/dav/``
  is not a collection and answers 404, so a client mounts one layer.

Layer resolution mirrors :class:`app.config.Settings` precedence
(``QM_KIT_LAYERS_FILE`` → ``QM_KITS_ROOT``) and reuses the same TOML parser,
so the file schema is defined in exactly one place. The env is read directly
(rather than via a full ``Settings``) so mounting ``/dav`` at import time does
not force validation of unrelated settings.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from a2wsgi import WSGIMiddleware
from fastapi import FastAPI
from starlette.types import ASGIApp
from wsgidav.fs_dav_provider import FilesystemProvider
from wsgidav.wsgidav_app import WsgiDAVApp

from app.config import KitLayerConfig, load_layers_from_toml
from app.dav.access import LayerGuard

logger = logging.getLogger(__name__)

DAV_MOUNT_PATH = "/dav"


def _resolve_layers() -> list[KitLayerConfig]:
    """
    Resolve kit layers from the environment for WebDAV mounting.

    Follows the same precedence as :class:`app.config.Settings`:
    ``QM_KIT_LAYERS_FILE`` (TOML) → ``QM_KITS_ROOT`` (single catalog).

    :raises RuntimeError: If no usable kit-catalog env var is set.
    """
    layers_file = os.environ.get("QM_KIT_LAYERS_FILE")
    if layers_file:
        return load_layers_from_toml(Path(layers_file))

    kits_root = os.environ.get("QM_KITS_ROOT")
    if kits_root:
        return [KitLayerConfig(name="default", path=Path(kits_root))]

    raise RuntimeError(
        "No kit catalog configured for WebDAV. Set either "
        "QM_KIT_LAYERS_FILE or QM_KITS_ROOT "
        "(a local checkout in dev, or the mounted volume in production, "
        "e.g. /data/kits) — the catalog is not bundled with this server."
    )


def _is_single(layers: list[KitLayerConfig]) -> bool:
    """Return whether the only layer is served at the root of the mount."""
    return len(layers) == 1 and layers[0].name == "default"


def build_dav_asgi(
    layers: list[KitLayerConfig],
    mount_path: str = DAV_MOUNT_PATH,
) -> ASGIApp:
    """
    Build the WebDAV ASGI application over one or more kit layers.

    In single-layer mode (one entry named ``"default"`` from
    ``QM_KITS_ROOT``), the provider is mounted at ``"/"`` so the URL
    structure is identical to the pre-layering layout (``/dav/<kit>/``).

    In multi-layer mode, each layer is mounted at ``"/{name}/"`` within
    the WebDAV namespace, so each layer's kits appear under
    ``/dav/{layer_name}/<kit>/``.

    :param layers: The kit layers; their WebDAV read-only flag applies.
    :param mount_path: URL prefix the app is mounted under. wsgidav uses
        this to emit correctly-prefixed ``href``\\s in ``PROPFIND``
        responses.
    :returns: An ASGI app: wsgidav, bridged by a2wsgi, behind the access
        guard.
    """
    single = _is_single(layers)
    provider_mapping = {
        "/" if single else f"/{layer.name}/": FilesystemProvider(
            str(layer.path), readonly=layer.webdav_readonly
        )
        for layer in layers
    }

    config = {
        "provider_mapping": provider_mapping,
        "mount_path": mount_path,
        # Anonymous: authentication is enforced upstream in the FastAPI
        # middleware (Basic username:app-token on /dav).
        "simple_dc": {"user_mapping": {"*": True}},
        "verbose": 0,
        "logging": {"enable": False},
        "dir_browser": {"enable": False},
    }
    # a2wsgi's WSGIMiddleware is a valid ASGI app at runtime; its own type
    # hints do not say so.
    bridged: ASGIApp = WSGIMiddleware(WsgiDAVApp(config))  # type: ignore[assignment]
    return LayerGuard(bridged, layers, mount_path, single=single)


def mount_dav(app: FastAPI) -> None:
    """
    Mount the WebDAV app at ``/dav`` over the configured kit catalog.

    Reads layer configuration from the environment; see module docstring
    for URL mapping in single- vs multi-layer mode.

    :param app: The FastAPI application.
    """
    layers = _resolve_layers()
    app.mount(DAV_MOUNT_PATH, build_dav_asgi(layers))
    if _is_single(layers):
        logger.info(
            "WebDAV authoring mounted at %s over %s",
            DAV_MOUNT_PATH,
            layers[0].path,
        )
    else:
        for layer in layers:
            logger.info(
                "WebDAV layer %r mounted at %s/%s/ over %s (readonly=%s)",
                layer.name,
                DAV_MOUNT_PATH,
                layer.name,
                layer.path,
                layer.webdav_readonly,
            )
