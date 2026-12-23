"""
Which layers a caller reaches over WebDAV, and which they may change.

:class:`LayerGuard` stands in front of the WebDAV app and settles access for
every request, by the caller :mod:`app.identity` carries:

* the company-wide layers and the layers of the caller's own teams are there;
  any other layer answers exactly like one that does not exist. Single kits
  other teams offer are not on WebDAV;
* a method that is not known to only read needs the right to change the layer
  (:func:`app.authz.may_edit_layer`), the same as over REST;
* COPY and MOVE need it for the layer in the ``Destination`` header too, and
  both ends in one layer.

The guard hands the WebDAV app a ``Destination`` it has spelt out itself, so
the two cannot read one header differently.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple
from urllib.parse import quote, unquote, urlparse, urlunparse

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.authz import layer_right_required, may_edit_layer
from app.config import KitLayerConfig
from app.identity import current_roles
from app.visibility import shared_view

_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "PROPFIND"})
_COPYING_METHODS = frozenset({"COPY", "MOVE"})


class _Refused(Exception):
    """The request is answered here, with this status and detail."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class _Place(NamedTuple):
    """A layer and the path inside it (empty for the layer itself)."""

    layer: KitLayerConfig
    path: str


class LayerGuard:
    """
    ASGI wrapper that lets a request through to the layers of its caller.

    :param app: The WebDAV app, mounted under *mount_path*.
    :param layers: The layers it serves.
    :param mount_path: URL prefix of the mount, e.g. ``/dav``.
    :param single: Whether the only layer sits at the root of the mount
        instead of under its name.
    """

    def __init__(
        self,
        app: ASGIApp,
        layers: Sequence[KitLayerConfig],
        mount_path: str,
        *,
        single: bool,
    ) -> None:
        self._app = app
        # wsgidav compares the layer segment without regard to case.
        self._layers = {layer.name.lower(): layer for layer in layers}
        self._mount = mount_path
        self._only = layers[0] if single else None

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """Pass the request on, or answer it when access is refused."""
        if scope["type"] == "http":
            try:
                scope = self._admit(scope)
            except _Refused as refused:
                response = JSONResponse(
                    {"detail": refused.detail}, status_code=refused.status
                )
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)

    def _admit(self, scope: Scope) -> Scope:
        """Return the scope to pass on.

        :raises _Refused: If the caller may not do this.
        """
        path = scope["path"].removeprefix(scope.get("root_path", ""))
        method = scope["method"].upper()
        source = self._place(path)
        if method in _READ_METHODS:
            return scope
        self._require_right(source.layer)
        if method not in _COPYING_METHODS:
            return scope
        headers = []
        for name, value in scope["headers"]:
            if name.lower() == b"destination":
                value = self._destination(value.decode("latin-1"), source)
            headers.append((name, value))
        return {**scope, "headers": headers}

    def _place(self, path: str) -> _Place:
        """Resolve a decoded *path* below the mount for the caller.

        :raises _Refused: 404 when it is in no layer the caller sees.
        """
        parts = path.split("/")[1:]
        if any(part in (".", "..") for part in parts):
            raise _Refused(400, "Dot segments are not allowed in a path.")
        if self._only is not None:
            layer: KitLayerConfig | None = self._only
        else:
            layer = self._layers.get(parts[0].lower()) if parts else None
            parts = parts[1:]
        if layer is None or not shared_view().sees(layer):
            raise _Refused(404, "Not Found")
        return _Place(layer, "/".join(parts))

    def _destination(self, header: str, source: _Place) -> bytes:
        """Check a ``Destination`` header and return it in canonical form.

        It is unquoted before it is split, as wsgidav does. Scheme and host
        are left for wsgidav to compare.

        :raises _Refused: If the caller may not write there.
        """
        try:
            url = urlparse(unquote(header), allow_fragments=False)
        except ValueError as exc:
            raise _Refused(400, "Malformed Destination header.") from exc
        prefix = url.path[: len(self._mount)]
        below = url.path[len(self._mount) :]
        if prefix.lower() != self._mount.lower() or below[:1] != "/":
            raise _Refused(502, f"The destination is not below {self._mount}.")
        target = self._place(below)
        self._require_right(target.layer)
        if target.layer is not source.layer:
            raise _Refused(502, "Copying between layers is not supported.")
        if not target.path:
            raise _Refused(403, "The destination is the root of a layer.")
        share = "" if self._only is not None else f"/{target.layer.name}"
        path = quote(f"{self._mount}{share}/{target.path}")
        canonical = urlunparse((url.scheme, url.netloc, path, "", "", ""))
        return canonical.encode("latin-1", "replace")

    @staticmethod
    def _require_right(layer: KitLayerConfig) -> None:
        if not may_edit_layer(current_roles(), layer):
            raise _Refused(403, str(layer_right_required(layer)))
