"""
Encryption keys, derived from ``QM_ENCRYPTION_KEY``.

A library that encrypts secrets does not mark whose they are. Two of them
with the same key could read each other's, so each gets a key of its own.
"""

from __future__ import annotations

import base64

from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import SecretStr

_LENGTH = 32


def derived_key(encryption_key: SecretStr, purpose: str) -> str:
    """
    Derive the key of one library.

    :param encryption_key: The value of ``QM_ENCRYPTION_KEY``.
    :param purpose: Name of the library.
    :returns: 32 bytes in url-safe Base64, always the same for the same
        arguments.
    :raises ValueError: If *encryption_key* is not usable.
    """
    try:
        secret = base64.urlsafe_b64decode(encryption_key.get_secret_value())
    except ValueError:
        secret = b""
    if len(secret) != _LENGTH:
        raise ValueError(
            f"QM_ENCRYPTION_KEY must be {_LENGTH} bytes in url-safe Base64."
        )
    derived = HKDF(
        algorithm=SHA256(), length=_LENGTH, salt=None, info=purpose.encode()
    ).derive(secret)
    return base64.urlsafe_b64encode(derived).decode()
