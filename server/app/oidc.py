"""
The identity provider's metadata, for MCP clients and the health check.

The sign-in library reads the metadata for itself (:mod:`app.sign_in`). MCP
clients that sign in on their own ask this server for the provider's
endpoints, so it reads the document at
``<issuer>/.well-known/openid-configuration``, too. It is fetched when it
is first needed, never at startup, and kept for the life of the process. A
failed fetch is not kept, so the next request tries again.
"""

from __future__ import annotations

import httpx
from pydantic import BaseModel
from turnstile.tls import trust

from app.config import Settings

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
            verify=trust(settings.extra_ca_certs),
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
