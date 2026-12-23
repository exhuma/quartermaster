"""
JWT authentication middleware.

Validates bearer tokens of the configured identity provider on every request
except those on public paths.  Uses PyJWKClient for automatic JWKS retrieval
and key rotation handling.
"""

from __future__ import annotations

import base64
import binascii
import logging
import math
from collections.abc import Awaitable, Callable, Collection, Mapping
from typing import Any

import httpx
import jwt
from jwt import PyJWKClient
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.authz import admin_required, is_admin
from app.config import Settings, get_settings
from app.dev_auth import decode_dev_token
from app.oidc import (
    PROVIDER_TIMEOUT_SECONDS,
    IDPUnavailableError,
    build_ssl_context,
    provider_metadata,
)
from app.roles import parse_claim_path, roles_from_claims
from app.storage import app_tokens

logger = logging.getLogger(__name__)


def _select_token_validation_mode(token: str, settings: Settings) -> str:
    """
    Choose a token validator from the **unverified** ``alg`` header.

    Routing is by algorithm only — validators are never tried in sequence
    (that would defeat the gating). HS256 is accepted *only* when a dev
    shared secret is configured; real RS256/ES256 tokens always go to the
    JWKS validator; anything else is rejected.

    :param token: The raw bearer token.
    :param settings: Application settings.
    :returns: ``"dev-shared-secret"`` or ``"oidc-jwks"``.
    :raises jwt.InvalidTokenError: For HS256 without a dev secret, or an
        unsupported algorithm.
    """
    alg = jwt.get_unverified_header(token).get("alg")
    if alg == "HS256":
        if not settings.dev_shared_secret:
            raise jwt.InvalidTokenError(
                "HS256 token received but dev secret is unset"
            )
        return "dev-shared-secret"
    if alg in ("RS256", "ES256"):
        return "oidc-jwks"
    raise jwt.InvalidTokenError(f"Unsupported token algorithm: {alg!r}")


# Paths that are exempt from authentication.
_PUBLIC_PATHS: frozenset[str] = frozenset(
    {
        "/health",
        "/livez",
        "/readyz",
        "/healthz",
        "/.well-known/oauth-protected-resource",
        "/.well-known/oauth-authorization-server",
        # Swagger UI + its schema. They live under ``/api`` (so the root
        # ``/docs`` is free for the rendered docs site) but stay public —
        # the API contract is discoverable exactly as it was when Swagger
        # served from ``/docs``.
        "/api/docs",
        "/api/openapi.json",
    }
)

# Only data surfaces are protected: the REST API, the MCP mount, and the
# WebDAV authoring endpoint. The web-UI shell (index.html, built assets,
# /config.js) and the OAuth/Swagger discovery docs are public — the SPA is
# just static JavaScript that then signs in at the identity provider;
# it must load before any token exists, and deep-link refreshes on
# client-side routes must serve the shell. ``/dav`` uses HTTP Basic
# (username:app-token) instead of bearer because OS mount clients cannot run
# an OIDC browser flow.
_PROTECTED_PREFIXES: tuple[str, ...] = ("/api", "/kits", "/dav")
_DAV_PREFIX = "/dav"
_METRICS_PATH = "/metrics"
_BASIC_CHALLENGE = 'Basic realm="Instructions WebDAV"'
# WebDAV methods that mutate the catalog. Read/discovery methods
# (GET/PROPFIND/OPTIONS/HEAD) stay open to any authenticated caller; these are
# gated to admins so nobody else's app token can write via the DAV mount
# (which bypasses the REST admin dependency entirely).
_DAV_WRITE_METHODS: frozenset[str] = frozenset(
    {"PUT", "DELETE", "MKCOL", "MOVE", "COPY", "PROPPATCH", "LOCK", "UNLOCK"}
)


def _requires_auth(path: str) -> bool:
    """
    Return whether *path* is a protected data surface.

    :param path: Request path.
    :returns: ``True`` for the REST API and the MCP mount, ``False`` for
        public paths (health, well-known, the SPA shell, Swagger docs).
    """
    if path in _PUBLIC_PATHS or path.startswith("/.well-known/"):
        return False
    return any(
        path == prefix or path.startswith(prefix + "/")
        for prefix in _PROTECTED_PREFIXES
    )


def _issued_at(claims: Mapping[str, Any]) -> float | None:
    """Return a token's ``iat``, ``None`` when it has no usable one."""
    try:
        issued = float(claims["iat"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return issued if math.isfinite(issued) else None


_COPILOT_CLIENT_ID_HEADER = "X-Client-Id"
_COPILOT_CLIENT_SECRET_HEADER = "X-Client-Secret"


def _set_identity(
    request: Request,
    sub: str,
    label: str,
    claims: Mapping[str, Any] | None = None,
    roles: Collection[str] = (),
) -> None:
    """
    Record the authenticated caller on the request for downstream consumers.

    Writes five attributes onto ``request.state`` (backed by
    ``scope["state"]``, which survives the dispatch into the mounted MCP app):

    - ``auth_subject`` — kept for back-compat; now the stable ``sub`` so app
      tokens minted going forward bind to the subject, not the username.
    - ``auth_sub`` — the stable IdP subject; the key for ownership.
    - ``auth_label`` — a human-readable label for UIs and logs.
    - ``auth_claims`` — the caller's validated claims, which server-side pin
      profiles match on. Callers without a token get ``{"sub": sub}``.
    - ``auth_roles`` — the caller's roles, on which :mod:`app.authz` decides.

    :param request: The incoming request.
    :param sub: Stable subject identifier for the caller.
    :param label: Human-readable label for the caller.
    :param claims: Validated token claims; ``None`` when the caller
        authenticated without a JWT.
    :param roles: The caller's roles.
    """
    request.state.auth_subject = sub
    request.state.auth_sub = sub
    request.state.auth_label = label
    request.state.auth_claims = dict(claims) if claims else {"sub": sub}
    request.state.auth_roles = frozenset(roles)


# Synthetic caller used when authentication is disabled (``QM_AUTH_DISABLED``).
# The whole deployment is a single trusted local operator; this stable subject
# is what metrics attribution, per-user memory, and the ``/api/me`` label key
# on. It holds every configured role, so every surface behaves as for a
# full-access user.
ANONYMOUS_SUBJECT = "local"
ANONYMOUS_LABEL = "local"


class NoAuthMiddleware(BaseHTTPMiddleware):
    """Middleware for auth-less mode: stamp a synthetic identity, no token work.

    Installed **instead of** :class:`JWTAuthMiddleware` when
    ``settings.auth_disabled`` is true (see ``app.main.create_app``). It never
    validates a token or constructs a JWKS client — it simply records the fixed
    :data:`ANONYMOUS_SUBJECT` and all roles on every request so downstream
    consumers (the identity middleware, REST routers, role checks) see a
    consistent caller. For trusted environments only; the app warns loudly
    at startup when enabled.
    """

    def __init__(self, app: ASGIApp, settings: Settings | None = None) -> None:
        """
        :param app: Inner ASGI application.
        :param settings: Optional Settings override; uses
            :func:`~app.config.get_settings` if not provided.
        """
        super().__init__(app)
        self._roles = (settings or get_settings()).all_roles

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Bind the synthetic local identity and pass the request through.

        :param request: Incoming HTTP request.
        :param call_next: Next middleware or route handler.
        :returns: The downstream response.
        """
        _set_identity(
            request, ANONYMOUS_SUBJECT, ANONYMOUS_LABEL, roles=self._roles
        )
        return await call_next(request)


class JWTAuthMiddleware(BaseHTTPMiddleware):
    """
    Starlette middleware that validates the identity provider's JWTs.

    Every request to a protected path must be authenticated by either:

    - a valid ``Authorization: Bearer <token>`` header, or
    - Copilot headers (``X-Client-Id`` and ``X-Client-Secret``),
      validated against the provider's token endpoint when enabled.

    Bearer tokens are validated against the provider's signing keys, which
    are cached for one hour (renewed automatically on key rotation), and must
    be issued by the configured issuer for the configured audience. The
    middleware reads the caller's roles from the token but leaves it to
    :mod:`app.authz` what they allow.
    """

    def __init__(
        self,
        app: ASGIApp,
        settings: Settings | None = None,
    ) -> None:
        """
        Initialise the middleware without contacting the provider.

        :param app: Inner ASGI application.
        :param settings: Optional Settings override; uses
            :func:`~app.config.get_settings` if not provided.
        """
        super().__init__(app)
        self._settings: Settings = settings or get_settings()
        self._www_authenticate = (
            'Bearer realm="Instructions MCP", '
            f'resource_metadata="{self._settings.oauth_metadata_url}", '
            f'scope="{" ".join(self._settings.oauth_scopes)}"'
        )
        self._ssl_context = build_ssl_context(self._settings)
        self._jwks_client: PyJWKClient | None = None
        self._copilot_auth_enabled = self._settings.copilot_auth_enabled
        self._role_paths = [
            parse_claim_path(path, self._settings.oidc_audience)
            for path in self._settings.role_claims
        ]

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """
        Authenticate the request and pass it through, or return 401.

        :param request: Incoming HTTP request.
        :param call_next: Next middleware or route handler.
        :returns: The downstream response, or a JSON error response on
            authentication failure.
        """
        try:
            return await self._authenticate(request, call_next)
        except app_tokens.OwnerAbsentError as exc:
            logger.info("App token rejected, owner absent: sub=%s", exc)
            basic = request.url.path.startswith((_DAV_PREFIX, _METRICS_PATH))
            return self._unauthorized(
                "This app token is inactive: its owner has not signed in for "
                f"{self._settings.app_token_max_absence_days} days. Sign in "
                "to Quartermaster again to reactivate it.",
                _BASIC_CHALLENGE if basic else self._www_authenticate,
            )

    async def _authenticate(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """
        Validate the bearer token and pass the request through, or
        return 401.

        :param request: Incoming HTTP request.
        :param call_next: Next middleware or route handler.
        :returns: The downstream response, or a 401 JSON response on
            authentication failure.
        :raises OwnerAbsentError: For an app token of an absent owner.
        """
        logger.debug(
            "%s %s (client: %s)",
            request.method,
            request.url.path,
            request.client.host if request.client else "unknown",
        )

        # The Prometheus pull endpoint is authenticated with app-token Basic
        # (Prometheus cannot run an OIDC browser flow) unless the operator
        # isolates it at the network layer via QM_METRICS_ALLOW_ANONYMOUS.
        # When the endpoint is not mounted, fall through so it 404s normally.
        if request.url.path == _METRICS_PATH:
            if (
                not self._settings.metrics_prometheus_enabled
                or self._settings.metrics_allow_anonymous
            ):
                return await call_next(request)
            return await self._handle_metrics(request, call_next)

        if not _requires_auth(request.url.path):
            logger.debug("Public path, skipping auth: %s", request.url.path)
            return await call_next(request)

        # WebDAV authoring uses HTTP Basic (username:app-token), since OS
        # mount clients cannot run an OIDC browser flow.
        if request.url.path.startswith(_DAV_PREFIX):
            return await self._handle_dav(request, call_next)

        auth_header = request.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:]
            try:
                # In a worker thread: it may have to fetch the provider's
                # metadata or keys, which must not hold up other requests.
                decoded = await run_in_threadpool(
                    self._validate_bearer_token, token
                )
            except jwt.ExpiredSignatureError:
                logger.info("Bearer token rejected: expired")
                return self._unauthorized(
                    "Token has expired", self._www_authenticate
                )
            except jwt.InvalidIssuerError:
                logger.warning(
                    "Token issuer validation failed (expected %r)",
                    self._settings.oidc_issuer,
                )
                return self._unauthorized(
                    "Invalid token issuer", self._www_authenticate
                )
            except jwt.InvalidAudienceError:
                logger.warning(
                    "Token audience validation failed (expected %r)",
                    self._settings.oidc_audience,
                )
                return self._unauthorized(
                    "Invalid token audience", self._www_authenticate
                )
            except jwt.PyJWTError as exc:
                # Not a valid JWT — it may instead be a long-lived app token
                # used as a bearer credential (e.g. opencode, whose OIDC
                # refresh is unreliable). App tokens are opaque random secrets,
                # not JWTs, so they always land here. This reuses the same
                # store and constant-time check as the DAV/metrics Basic path;
                # the token binds to its minting subject exactly like an OIDC
                # session, so ownership is unchanged.
                record = self._verify_app_token(token)
                if record:
                    logger.debug(
                        "User authenticated via app token: sub=%s",
                        record["user"],
                    )
                    self._set_app_token_identity(request, record)
                    return await call_next(request)
                # Log the detail, but never echo the raw exception text to the
                # client (module-auth-oidc-python).
                logger.warning("JWT validation failed: %s", exc)
                return self._unauthorized(
                    "Invalid token", self._www_authenticate
                )
            except Exception as exc:  # noqa: BLE001
                # Discovery and JWKS failures (network errors, unexpected
                # provider responses) must not silently pass.
                logger.warning(
                    "Token validation failed (identity provider): %s",
                    exc,
                    exc_info=True,
                )
                return self._unauthorized(
                    "Token validation failed", self._www_authenticate
                )

            # Expose the caller identity to routes (e.g. app-token minting)
            # and, via scope["state"], to IdentityMiddleware. Ownership keys
            # on the stable user id; the label is for UIs/logs only.
            sub = decoded[self._settings.oidc_user_id_claim]
            logger.debug("User authenticated via bearer token: sub=%s", sub)
            label = (
                decoded.get("preferred_username") or decoded.get("email") or sub
            )
            await self._set_login_identity(
                request, sub, label, decoded, decoded
            )
            return await call_next(request)

        if self._copilot_auth_enabled:
            has_headers = self._has_copilot_auth_headers(request)
            if has_headers:
                try:
                    issued = await self._validate_copilot_headers(request)
                    if issued is not None:
                        logger.debug(
                            "User authenticated via IDP-backed Copilot headers"
                        )
                        client_id = request.headers.get(
                            _COPILOT_CLIENT_ID_HEADER, ""
                        )
                        # The client id is also the ``azp`` of this client's
                        # own tokens, so a pin profile matching
                        # ``azp`` covers both ways the client authenticates.
                        await self._set_login_identity(
                            request,
                            client_id,
                            client_id,
                            {
                                self._settings.oidc_user_id_claim: client_id,
                                "azp": client_id,
                            },
                            issued,
                        )
                        return await call_next(request)
                except IDPUnavailableError:
                    return self._service_unavailable(
                        "Authentication service temporarily unavailable"
                    )
                return self._unauthorized(
                    "Invalid Copilot header credentials",
                    self._www_authenticate,
                )

        return self._unauthorized(
            "Missing or malformed Authorization header",
            self._www_authenticate,
        )

    async def _handle_dav(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """
        Authenticate a ``/dav`` request via HTTP Basic + app token.

        The Basic password is a per-user app token minted from the web UI.
        Credentials must travel over TLS.

        :param request: Incoming WebDAV request.
        :param call_next: Downstream WebDAV handler.
        :returns: The downstream response, or ``401``/``403``.
        """
        if self._settings.dav_require_tls and request.url.scheme != "https":
            return JSONResponse(
                status_code=403,
                content={"detail": "WebDAV requires HTTPS."},
            )
        record = self._verify_basic_app_token(request)
        if record:
            self._set_app_token_identity(request, record)
            writes = request.method.upper() in _DAV_WRITE_METHODS
            if writes and not is_admin(record["roles"]):
                return JSONResponse(
                    status_code=403, content={"detail": str(admin_required())}
                )
            return await call_next(request)
        return self._basic_unauthorized()

    async def _handle_metrics(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """
        Authenticate a ``/metrics`` request via HTTP Basic + app token.

        Uses the same per-user app tokens as ``/dav`` so a Prometheus scraper
        can authenticate via ``basic_auth``. Operators who would rather scrape
        over plain HTTP on an internal network can instead set
        ``QM_METRICS_ALLOW_ANONYMOUS`` (handled in ``dispatch``).

        :param request: Incoming scrape request.
        :param call_next: Downstream metrics handler.
        :returns: The downstream response, or ``401``.
        """
        record = self._verify_basic_app_token(request)
        if record:
            self._set_app_token_identity(request, record)
            return await call_next(request)
        return self._basic_unauthorized()

    def _roles(self, claims: Mapping[str, Any]) -> frozenset[str]:
        """
        Return the roles a token grants its bearer.

        :param claims: Validated token claims.
        :returns: The merged roles of all configured claims.
        """
        return roles_from_claims(claims, self._role_paths)

    async def _set_login_identity(
        self,
        request: Request,
        sub: str,
        label: str,
        claims: Mapping[str, Any],
        token: Mapping[str, Any],
    ) -> None:
        """
        Record a caller the identity provider vouched for.

        This is the login that keeps the caller's app tokens valid. Failing to
        store it must not fail the request.

        :param request: The incoming request.
        :param sub: Stable user id.
        :param label: Human-readable label for the caller.
        :param claims: The claims to attribute to the caller.
        :param token: Claims of the validated login token, which say what
            roles the caller has and since when.
        """
        roles = self._roles(token)
        issued = _issued_at(token)
        _set_identity(request, sub, label, claims, roles)
        request.state.auth_issued = issued
        try:
            await run_in_threadpool(
                app_tokens.record_login,
                self._settings.app_tokens_path,
                sub,
                label,
                roles,
                issued,
            )
        except (OSError, ValueError):
            logger.exception("Could not record the login of sub=%s", sub)

    def _verify_app_token(self, token: str) -> dict | None:
        """
        Return the record of a valid app token.

        :param token: Candidate plaintext token.
        :returns: The token record, or ``None`` when unknown.
        :raises OwnerAbsentError: If its owner has been absent for too long.
        """
        return app_tokens.verify(
            self._settings.app_tokens_path,
            token,
            self._settings.app_token_max_absence_days,
        )

    def _set_app_token_identity(
        self, request: Request, record: dict[str, Any]
    ) -> None:
        """
        Record the owner of a valid app token as the caller.

        :param request: The incoming request.
        :param record: The token's record: its owner and the owner's roles.
        """
        user = record["user"]
        _set_identity(
            request,
            user,
            user,
            {self._settings.oidc_user_id_claim: user},
            record["roles"],
        )
        request.state.auth_app_token = True

    def _verify_basic_app_token(self, request: Request) -> dict | None:
        """
        Return the app-token record for a Basic ``Authorization`` header.

        :param request: Incoming request.
        :returns: The token record, or ``None`` when absent/invalid.
        """
        header = request.headers.get("Authorization", "")
        if header.lower().startswith("basic "):
            token = self._basic_app_token(header)
            if token is not None:
                return self._verify_app_token(token)
        return None

    @staticmethod
    def _basic_app_token(header: str) -> str | None:
        """
        Extract the password (app token) from a Basic auth header.

        :param header: The ``Authorization`` header value.
        :returns: The decoded password, or ``None`` if malformed.
        """
        try:
            raw = base64.b64decode(header.split(" ", 1)[1].strip()).decode(
                "utf-8"
            )
        except (IndexError, binascii.Error, UnicodeDecodeError):
            return None
        _, sep, password = raw.partition(":")
        return password if sep else None

    @staticmethod
    def _basic_unauthorized() -> JSONResponse:
        """Return a ``401`` prompting for Basic WebDAV credentials."""
        return JSONResponse(
            status_code=401,
            content={
                "detail": (
                    "Invalid or missing WebDAV credentials. Use any "
                    "username and a valid app token as the password (mint "
                    "one in the web UI)."
                )
            },
            headers={"WWW-Authenticate": _BASIC_CHALLENGE},
        )

    def _validate_bearer_token(self, token: str) -> dict:
        """
        Validate a bearer token and return decoded claims.

        Routes by the unverified ``alg`` header: HS256 dev tokens to the
        dev-secret validator (only when configured), real RS256/ES256
        tokens to the JWKS validator. Both paths enforce the same
        ``iss``/``aud`` and return the same claim shape.

        :param token: Raw bearer token value.
        :returns: Decoded JWT claims, including a usable user id.
        :raises jwt.PyJWTError: If token validation fails.
        :raises IDPUnavailableError: If the provider's metadata is missing.
        """
        if _select_token_validation_mode(token, self._settings) == (
            "dev-shared-secret"
        ):
            claims = decode_dev_token(token, self._settings)
        else:
            claims = jwt.decode(
                token,
                self._signing_keys().get_signing_key_from_jwt(token).key,
                algorithms=["RS256", "ES256"],
                issuer=self._settings.oidc_issuer,
                audience=self._settings.oidc_audience,
                options={"require": ["exp"]},
            )
        user_id = claims.get(self._settings.oidc_user_id_claim)
        if not user_id or not isinstance(user_id, str):
            raise jwt.InvalidTokenError(
                f"Token has no {self._settings.oidc_user_id_claim!r} claim "
                f"(QM_OIDC_USER_ID_CLAIM)"
            )
        return claims

    def _signing_keys(self) -> PyJWKClient:
        """
        Return the provider's signing-key client, created on first use.

        :returns: The cached JWKS client.
        :raises IDPUnavailableError: If the provider's metadata is missing.
        """
        if self._jwks_client is None:
            self._jwks_client = PyJWKClient(
                provider_metadata(self._settings).jwks_uri,
                cache_keys=True,
                cache_jwk_set=True,
                lifespan=3600,
                timeout=PROVIDER_TIMEOUT_SECONDS,
                ssl_context=self._ssl_context,
            )
        return self._jwks_client

    @staticmethod
    def _has_copilot_auth_headers(request: Request) -> bool:
        """
        Return whether both fixed Copilot auth headers are present.

        :param request: Incoming HTTP request.
        :returns: ``True`` when both headers are present.
        """
        return (
            _COPILOT_CLIENT_ID_HEADER in request.headers
            and _COPILOT_CLIENT_SECRET_HEADER in request.headers
        )

    async def _validate_copilot_headers(
        self, request: Request
    ) -> dict[str, Any] | None:
        """
        Validate Copilot credentials against the IDP token endpoint.

        The token the IDP issues in return must be valid for this server, so
        a client registered for another application is not accepted.

        :param request: Incoming HTTP request.
        :returns: The claims of the issued token, or ``None`` when the
            credentials are not accepted.
        :raises IDPUnavailableError: If the IDP is unavailable.
        """
        client_id = request.headers.get(_COPILOT_CLIENT_ID_HEADER, "")
        client_secret = request.headers.get(_COPILOT_CLIENT_SECRET_HEADER, "")
        if not client_id or not client_secret:
            logger.debug("Missing fixed-header client credentials")
            return None

        token_request = {
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        }
        if self._settings.copilot_auth_scope:
            token_request["scope"] = self._settings.copilot_auth_scope
        provider = await run_in_threadpool(provider_metadata, self._settings)
        try:
            async with httpx.AsyncClient(
                verify=self._ssl_context or True,
                timeout=self._settings.copilot_auth_timeout_seconds,
            ) as client:
                response = await client.post(
                    provider.token_endpoint, data=token_request
                )
        except httpx.HTTPError as exc:
            logger.warning("IDP request failed: %s", exc)
            raise IDPUnavailableError("Unable to reach IDP") from exc

        if response.status_code == 200:
            try:
                return await run_in_threadpool(
                    self._validate_bearer_token,
                    response.json()["access_token"],
                )
            except (jwt.PyJWTError, ValueError, KeyError) as exc:
                logger.warning("Fixed-header client token rejected: %s", exc)
                return None
        if response.status_code in {400, 401, 403}:
            logger.info(
                "IDP rejected fixed-header credentials: status=%s",
                response.status_code,
            )
            return None
        logger.warning("IDP returned error status=%s", response.status_code)
        raise IDPUnavailableError("IDP returned server error")

    @staticmethod
    def _service_unavailable(detail: str) -> JSONResponse:
        """
        Build a 503 JSON response.

        :param detail: Human-readable explanation of the failure.
        :returns: :class:`~starlette.responses.JSONResponse` with HTTP
            status 503.
        """
        logger.debug("Authentication backend unavailable: %s", detail)
        return JSONResponse(
            {"detail": detail},
            status_code=503,
        )

    @staticmethod
    def _unauthorized(detail: str, www_authenticate: str = "") -> JSONResponse:
        """
        Build a 401 JSON response.

        :param detail: Human-readable explanation of the failure.
        :param www_authenticate: Value for the ``WWW-Authenticate``
            response header.  OAuth-aware clients (e.g. VS Code) use
            this to discover the protected-resource metadata URL and
            initiate an authorization flow automatically.
        :returns: :class:`~starlette.responses.JSONResponse` with HTTP
            status 401.
        """
        logger.debug("Authentication failed: %s", detail)
        if www_authenticate:
            logger.debug("WWW-Authenticate: %s", www_authenticate)
        headers = (
            {"WWW-Authenticate": www_authenticate} if www_authenticate else {}
        )
        return JSONResponse(
            {"detail": detail}, status_code=401, headers=headers
        )
