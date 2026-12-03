"""
OpenID Connect discovery for the configured identity provider.

The endpoints and signing keys come from the provider's own metadata at
``<issuer>/.well-known/openid-configuration``. The metadata is fetched when it
is first needed, never at startup, and kept for the life of the process. A
failed fetch is not kept, so the next request tries again.
"""

from __future__ import annotations

import logging
import ssl

import httpx
from pydantic import BaseModel

from app.config import Settings

logger = logging.getLogger(__name__)

#: Upper bound for one request to the identity provider.
PROVIDER_TIMEOUT_SECONDS = 5.0


class IDPUnavailableError(Exception):
    """Raised when the identity provider cannot be used right now."""


class ProviderMetadata(BaseModel):
    """
    The part of the provider's discovery document Quartermaster uses.
    """

    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str


_metadata: dict[str, ProviderMetadata] = {}


def build_ssl_context(settings: Settings) -> ssl.SSLContext | None:
    """
    Build the TLS context for outbound calls to the identity provider.

    Precedence:

    - ``tls_insecure_skip_verify`` → a context that verifies neither the
      certificate nor the hostname. **POC/testing only**; logs a warning.
    - ``tls_ca_bundle`` → trust the given PEM CA bundle (e.g. a private CA).
    - otherwise → ``None`` so callers use their default system trust store.

    :param settings: Application settings.
    :returns: An :class:`ssl.SSLContext`, or ``None`` for default behaviour.
    """
    if settings.tls_insecure_skip_verify:
        logger.warning(
            "TLS verification DISABLED for identity provider calls "
            "(QM_TLS_INSECURE_SKIP_VERIFY=true). Never use this in production."
        )
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context
    if settings.tls_ca_bundle:
        return ssl.create_default_context(cafile=str(settings.tls_ca_bundle))
    return None


def provider_metadata(settings: Settings) -> ProviderMetadata:
    """
    Return the identity provider's metadata, fetching it on first use.

    :param settings: Application settings.
    :returns: The validated metadata.
    :raises IDPUnavailableError: If the metadata cannot be fetched, is
        malformed, or belongs to another issuer than the configured one.
    """
    issuer = settings.oidc_issuer
    if issuer in _metadata:
        return _metadata[issuer]
    url = f"{issuer.rstrip('/')}/.well-known/openid-configuration"
    try:
        response = httpx.get(
            url,
            timeout=PROVIDER_TIMEOUT_SECONDS,
            verify=build_ssl_context(settings) or True,
        )
        response.raise_for_status()
        metadata = ProviderMetadata.model_validate_json(response.content)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise IDPUnavailableError(
            f"Cannot read the provider metadata at {url}: {exc}"
        ) from exc
    if metadata.issuer != issuer:
        raise IDPUnavailableError(
            f"The provider metadata at {url} names the issuer "
            f"{metadata.issuer!r}, but QM_OIDC_ISSUER is {issuer!r}"
        )
    _metadata[issuer] = metadata
    return metadata
