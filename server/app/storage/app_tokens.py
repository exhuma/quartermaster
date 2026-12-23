"""
File-backed registry of per-user application tokens for WebDAV access.

OS WebDAV mount dialogs speak HTTP Basic, which cannot carry an OIDC
browser flow. A user therefore mints a long-lived **app token** from the
web UI (while authenticated via OIDC) and uses it as the Basic password
when mounting the kit catalog. Tokens are bound to the minting user, stored
**hashed** (only the hash is persisted; the plaintext is shown once), and
individually revocable.

This is a server-issued credential bound to the OIDC identity at mint time
— deliberately self-contained rather than an offline-token /
introspection round-trip per WebDAV request. Records:
``{"id", "user", "user_label", "label", "token_hash", "created",
"last_login", "roles"}``.

A token works only while its owner keeps signing in at the identity provider:
``last_login`` is the owner's latest login, and :func:`verify` rejects the
token once that is too long ago. Using the token never counts as a login.

A token carries no roles of its own: ``roles`` are the ones its owner had at
their latest login. A record without them grants none.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.roles import role_names
from app.storage.kit_writes import atomic_write_text

# Serialises read-modify-write cycles, so that recording a login cannot bring
# back a token revoked at the same moment.
_write_lock = threading.Lock()

# How old a recorded login may get before the next one is written again.
_LOGIN_RESOLUTION = timedelta(hours=1)


class OwnerAbsentError(Exception):
    """The token is genuine, but its owner has not signed in for too long."""


def _now() -> str:
    """Return the current time as stored in the registry."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def _older_than(timestamp: str | None, age: timedelta) -> bool:
    """Return whether *timestamp* is missing, or further back than *age*."""
    if not timestamp:
        return True
    return datetime.now(UTC) - datetime.fromisoformat(timestamp) > age


def _hash(token: str) -> str:
    """Return the SHA-256 hex digest of *token*."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _load(path: Path) -> list[dict[str, Any]]:
    """Load all token records (empty if the file is absent)."""
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, list) else []


def _save(path: Path, records: list[dict[str, Any]]) -> None:
    """Persist *records* atomically."""
    atomic_write_text(path, json.dumps(records, indent=2) + "\n")


def _public(record: dict[str, Any]) -> dict[str, Any]:
    """Return a record without the secret hash, safe to return to clients."""
    return {
        "id": record["id"],
        "user": record["user"],
        "user_label": record.get("user_label", ""),
        "label": record.get("label", ""),
        "created": record.get("created", ""),
        "last_login": record.get("last_login", ""),
    }


def mint(
    path: Path,
    user: str,
    label: str = "",
    user_label: str = "",
    roles: Collection[str] = (),
) -> tuple[dict[str, Any], str]:
    """
    Create a new app token for *user*, who must have just signed in.

    :param path: Registry file path.
    :param user: Owning user identifier (from the OIDC token).
    :param label: Optional human-readable label.
    :param user_label: Display name of the owner.
    :param roles: The roles the owner is signed in with.
    :returns: ``(public_record, plaintext_token)``. The plaintext is shown
        once and never stored.
    """
    token = secrets.token_urlsafe(32)
    now = _now()
    record = {
        "id": secrets.token_hex(6),
        "user": user,
        "user_label": user_label,
        "label": label,
        "token_hash": _hash(token),
        "created": now,
        "last_login": now,
        "roles": sorted(roles),
    }
    with _write_lock:
        _save(path, [*_load(path), record])
    return _public(record), token


def record_login(
    path: Path, user: str, user_label: str, roles: Collection[str]
) -> None:
    """
    Note that *user* signed in at the identity provider.

    Writes only when the user owns tokens and their recorded login is more
    than an hour old or has other roles: a role taken away must not live on
    in the tokens.

    :param path: Registry file path.
    :param user: User identifier from the provider's token.
    :param user_label: Display name of the user.
    :param roles: The roles in the provider's token.
    """
    current = sorted(roles)

    def outdated(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            r
            for r in records
            if r.get("user") == user
            and (
                r.get("roles") != current
                or _older_than(r.get("last_login"), _LOGIN_RESOLUTION)
            )
        ]

    if not outdated(_load(path)):
        return
    with _write_lock:
        records = _load(path)
        for record in outdated(records):
            record.update(
                last_login=_now(), user_label=user_label, roles=current
            )
        _save(path, records)


def start_absence_period(path: Path) -> None:
    """
    Count the absence of owners without a recorded login from now.

    Tokens minted before logins were recorded get the full period once: the
    start is stored, so a restart does not extend it.

    :param path: Registry file path.
    """
    with _write_lock:
        records = _load(path)
        unknown = [r for r in records if not r.get("last_login")]
        for record in unknown:
            record["last_login"] = _now()
        if unknown:
            _save(path, records)


def list_all(path: Path) -> list[dict[str, Any]]:
    """
    List every user's tokens (public fields only; never the hash).

    :param path: Registry file path.
    :returns: All public token records.
    """
    return [_public(r) for r in _load(path)]


def list_for(path: Path, user: str) -> list[dict[str, Any]]:
    """
    List a user's tokens (public fields only; never the hash).

    :param path: Registry file path.
    :param user: Owning user identifier.
    :returns: Public token records owned by *user*.
    """
    return [_public(r) for r in _load(path) if r.get("user") == user]


def verify(
    path: Path, token: str, max_absence_days: int
) -> dict[str, Any] | None:
    """
    Return the record matching *token*, or ``None``.

    Uses a constant-time comparison against every stored hash.

    :param path: Registry file path.
    :param token: Candidate plaintext token (the Basic password).
    :param max_absence_days: Days the owner may go without signing in.
    :returns: The matching public record plus the owner's ``roles``, or
        ``None``.
    :raises OwnerAbsentError: If the owner has been absent for longer.
    """
    if not token:
        return None
    candidate = _hash(token)
    for record in _load(path):
        if secrets.compare_digest(record.get("token_hash", ""), candidate):
            if _older_than(
                record.get("last_login"), timedelta(days=max_absence_days)
            ):
                raise OwnerAbsentError(record["user"])
            return {
                **_public(record),
                "roles": role_names(record.get("roles")),
            }
    return None


def revoke(path: Path, token_id: str, user: str | None) -> bool:
    """
    Revoke a token by id. Idempotent.

    :param path: Registry file path.
    :param token_id: Token id to revoke.
    :param user: Remove the token only if this user owns it; ``None`` removes
        it whoever the owner is (admins).
    :returns: ``True`` if a token was removed.
    """
    with _write_lock:
        records = _load(path)
        remaining = [
            r
            for r in records
            if r.get("id") != token_id
            or (user is not None and r.get("user") != user)
        ]
        if len(remaining) != len(records):
            _save(path, remaining)
            return True
    return False
