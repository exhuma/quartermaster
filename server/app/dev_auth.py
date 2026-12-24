"""
Dev-only authentication bypass (module-dev-auth-bypass).

Lets the app run locally and in E2E without standing up an identity provider, by
accepting **self-minted HS256 dev tokens** alongside real RS256/ES256 IdP
tokens. The two halves are independent and both default off:

- ``dev_shared_secret`` gates HS256 *acceptance* in the middleware — unset
  means HS256 is rejected outright (the safe default).
- ``dev_auth_enabled`` gates whether the ``/auth/dev/*`` token-minting
  router is mounted at all (see ``app.routers.auth_dev``).

Dev tokens are **not** a separate identity path: they carry the same
``iss``/``aud`` as real tokens and flow through the exact same validation,
so dev and prod behave identically. None of this is reachable in production
as long as the deploy invariants hold (both settings unset).
"""

from __future__ import annotations

import time

import jwt

from app.config import Settings
from app.roles import claims_with_roles, parse_claim_path

ALGORITHM = "HS256"
_DEFAULT_TTL_SECONDS = 12 * 60 * 60


def mint_dev_token(
    settings: Settings,
    *,
    sub: str = "dev-user",
    username: str = "dev",
    ttl_seconds: int = _DEFAULT_TTL_SECONDS,
) -> str:
    """
    Mint an HS256 dev token signed with the dev shared secret.

    The token carries the same ``iss``, ``aud`` and user id claim as a real
    provider token, so it satisfies the identical validation contract. It
    lists its roles (``QM_DEV_ROLES``, by default all) in the first of
    ``QM_ROLE_CLAIMS``.

    :param settings: Application settings (must have ``dev_shared_secret``).
    :param sub: Subject claim for the dev identity.
    :param username: ``preferred_username`` claim.
    :param ttl_seconds: Token lifetime.
    :returns: A signed HS256 JWT.
    :raises RuntimeError: If the dev shared secret is not configured.
    """
    secret = settings.dev_shared_secret
    if not secret:
        raise RuntimeError("dev_shared_secret is not configured")
    roles = settings.dev_roles
    if roles is None:
        roles = sorted(settings.all_roles)
    path = parse_claim_path(settings.role_claims[0], settings.oidc_audience)
    now = int(time.time())
    payload: dict[str, object] = {
        **claims_with_roles(path, roles),
        "iss": settings.oidc_issuer,
        "aud": settings.oidc_audience,
        "sub": sub,
        settings.oidc_user_id_claim: sub,
        "preferred_username": username,
        "scope": "openid profile email",
        "iat": now,
        "exp": now + ttl_seconds,
    }
    return jwt.encode(payload, secret, algorithm=ALGORITHM)


def decode_dev_token(token: str, settings: Settings) -> dict:
    """
    Validate an HS256 dev token, enforcing the same ``iss``/``aud``.

    :param token: The HS256 token.
    :param settings: Application settings (provides secret, issuer, audience).
    :returns: Decoded claims.
    :raises jwt.PyJWTError: If validation fails.
    """
    secret = settings.dev_shared_secret
    if not secret:
        raise jwt.InvalidKeyError("dev_shared_secret is not configured")
    return jwt.decode(
        token,
        secret,
        algorithms=[ALGORITHM],
        issuer=settings.oidc_issuer,
        audience=settings.oidc_audience,
    )


def _main() -> None:
    """CLI: print a dev token for scripts/E2E (requires the dev secret)."""
    from app.config import get_settings

    settings = get_settings()
    if not settings.dev_shared_secret:
        raise SystemExit(
            "DEV_SHARED_SECRET is not set; cannot mint a dev token."
        )
    print(mint_dev_token(settings))


if __name__ == "__main__":
    _main()
