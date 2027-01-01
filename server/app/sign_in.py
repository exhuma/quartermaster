"""
Sign-in through the ``turnstile`` library, built from the settings.

The library runs the whole sign-in: the OpenID Connect flow, the browser
sessions, the check against requests of other websites, the access tokens of
agents and the agent tokens, with its routes below ``/auth``. This module
hands it the settings; :mod:`app.caller_middleware` asks it who sends a
request, and :mod:`app.authz` decides what they may do.
"""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlparse

from sqlalchemy.orm import sessionmaker
from turnstile.cipher import Cipher
from turnstile.claims import ClaimNames
from turnstile.provider import ProviderSettings
from turnstile.sessions import Lifetimes
from turnstile.tls import trust
from turnstile.web import SignIn, SignInSettings

from app.config import Settings
from app.database import get_engine
from app.keys import derived_key

#: What must be known about the identity provider.
_PROVIDER_SETTINGS = (
    "oidc_issuer",
    "oidc_audience",
    "oidc_client_id",
    "oidc_client_secret",
)

#: Names under which a server without sign-in answers in any case.
_LOCAL_NAMES = frozenset({"localhost", "127.0.0.1", "::1"})


class SignInConfigurationError(ValueError):
    """Raised at startup when nobody could sign in with these settings."""


def build_sign_in(settings: Settings) -> SignIn:
    """
    Build the sign-in. This contacts neither the provider nor the database.

    :param settings: Application settings.
    :returns: The sign-in with its routes.
    :raises SignInConfigurationError: If a setting is missing or unusable.
    """
    _check_complete(settings)
    provider = None
    host = urlparse(settings.resource_base_url).hostname
    try:
        key = derived_key(settings.encryption_key, "turnstile")
        if not settings.auth_disabled:
            provider = _provider(settings)
        return SignIn(
            SignInSettings(
                name="quartermaster",
                title="Quartermaster",
                database=sessionmaker(get_engine(settings.database_path)),
                cipher=Cipher(key),
                provider=provider,
                fixed_user=settings.auth_disabled,
                fixed_user_hosts=_LOCAL_NAMES | ({host} if host else set()),
                lifetimes=Lifetimes(
                    idle=timedelta(minutes=settings.session_idle_minutes),
                    longest=timedelta(hours=settings.session_max_hours),
                ),
                absence=timedelta(days=settings.app_token_max_absence_days),
            )
        )
    except ValueError as exc:
        raise SignInConfigurationError(
            f"The sign-in is not configured correctly: {exc}"
        ) from exc


def _check_complete(settings: Settings) -> None:
    """
    Check that nothing is missing without which nobody could sign in.

    :raises SignInConfigurationError: Naming every variable that is missing.
    """
    provider = () if settings.auth_disabled else _PROVIDER_SETTINGS
    missing = [
        name
        for name in (*provider, "encryption_key")
        if not getattr(settings, name)
    ]
    if missing:
        raise SignInConfigurationError(
            "The sign-in is not configured. Set "
            + ", ".join(f"QM_{name.upper()}" for name in missing)
            + "."
        )


def _provider(settings: Settings) -> ProviderSettings:
    """Describe the identity provider, and this server as its client."""
    # A dot in the audience belongs to the key, it does not split the path.
    audience = settings.oidc_audience.replace(".", "\\.")
    return ProviderSettings(
        issuer=settings.oidc_issuer,
        audience=settings.oidc_audience,
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret.get_secret_value(),
        scope=settings.oidc_scope,
        claims=ClaimNames(
            user_id=settings.oidc_user_id_claim,
            roles=tuple(
                path.replace("{audience}", audience)
                for path in settings.role_claims
            ),
            admin_roles=frozenset({settings.admin_role}),
            required_roles=settings.sign_in_roles,
        ),
        tls=trust(settings.extra_ca_certs),
    )
