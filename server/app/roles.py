"""
Roles of a caller, read from the claims of their token.

Identity providers put roles in different places, so the operator names them
as claim paths (``QM_ROLE_CLAIMS``). This module only extracts names; what a
role allows is decided in :mod:`app.authz`.

A path lists the keys down to the claim, separated by dots:
``realm_access.roles``. A dot that belongs to a key is written ``\\.``
(``https://example\\.com/roles``). ``{audience}`` stands for
``QM_OIDC_AUDIENCE`` within a key and never splits it, whatever it contains.
"""

import re
from collections.abc import Collection, Iterable, Mapping
from typing import Any

ClaimPath = tuple[str, ...]

_AUDIENCE = "{audience}"


def parse_claim_path(path: str, audience: str) -> ClaimPath:
    """
    Split a configured claim path into its keys.

    :param path: The path as configured, e.g. ``realm_access.roles``.
    :param audience: What ``{audience}`` stands for.
    :returns: The keys from the top of the token to the claim.
    :raises ValueError: If the path has an empty key.
    """
    keys = [
        key.replace("\\.", ".").replace(_AUDIENCE, audience)
        for key in re.split(r"(?<!\\)\.", path)
    ]
    if not all(keys):
        raise ValueError(f"Claim path {path!r} has an empty key.")
    return tuple(keys)


def role_names(value: object) -> frozenset[str]:
    """
    Return the role names in a claim value.

    :param value: A list of names or a single name.
    :returns: The names; anything that is not a non-empty string is ignored.
    """
    items = value if isinstance(value, list) else [value]
    return frozenset(i for i in items if isinstance(i, str) and i)


def roles_from_claims(
    claims: Mapping[str, Any], paths: Iterable[ClaimPath]
) -> frozenset[str]:
    """
    Merge the roles found at *paths*.

    :param claims: Validated token claims.
    :param paths: Where to look; a path the token does not have adds nothing.
    :returns: The caller's roles.
    """
    roles: frozenset[str] = frozenset()
    for path in paths:
        value: Any = claims
        for key in path:
            value = value.get(key) if isinstance(value, Mapping) else None
        roles |= role_names(value)
    return roles


def claims_with_roles(
    path: ClaimPath, roles: Collection[str]
) -> dict[str, Any]:
    """
    Build the claims that carry *roles* at *path*.

    :param path: Where the roles belong.
    :param roles: The role names.
    :returns: Claims that :func:`roles_from_claims` reads the roles from.
    """
    claims: Any = sorted(roles)
    for key in reversed(path):
        claims = {key: claims}
    return claims
