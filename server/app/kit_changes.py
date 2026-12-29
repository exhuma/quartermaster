"""
What changed between two versions of a kit, from its ``CHANGELOG.md``.
"""

from __future__ import annotations

import re

from app.visibility import VisibleKit


def _parse_version_tuple(v: str) -> tuple[int, ...]:
    """
    Parse a version label into a comparable integer tuple.

    Accepts labels like ``"v1"``, ``"v1.2"``, ``"v1.2.3"``.

    :param v: Version string, optionally prefixed with ``"v"``.
    :returns: Tuple of integers, e.g. ``(1, 2, 3)``.
    """
    stripped = v.lstrip("v")
    parts = re.split(r"[.\-]", stripped)
    result: list[int] = []
    for part in parts:
        try:
            result.append(int(part))
        except ValueError:
            result.append(0)
    return tuple(result)


def _parse_changelog(content: str) -> dict[str, str]:
    """
    Parse a ``CHANGELOG.md`` into a mapping of version → section text.

    Version headings must match ``## v<version>`` (optionally followed
    by a title after the version), e.g.
    ``## v1.2.0 — Feature additions``.

    :param content: Full Markdown text of the changelog.
    :returns: Ordered mapping of version label (e.g. ``"v1.0.0"``)
        to the body text of that section, in document order.
    """
    result: dict[str, str] = {}
    current_version: str | None = None
    current_lines: list[str] = []
    for line in content.splitlines(keepends=True):
        # e.g. ## v1.2.0 or ## v2.0.0-rc1
        m = re.match(r"^## (v[\w.+-]+)", line)
        if m:
            if current_version is not None:
                result[current_version] = "".join(current_lines).strip()
            current_version = m.group(1)
            current_lines = []
        elif current_version is not None:
            current_lines.append(line)
    if current_version is not None:
        result[current_version] = "".join(current_lines).strip()
    return result


# Keywords that indicate an end-user-facing change (authentication,
# API shape, user flows, data model, etc.). Each entry is a deliberate whole
# word matched on word boundaries; ``user-facing`` is matched explicitly with
# a space-or-hyphen separator rather than a wildcard so it cannot match
# unrelated runs like "userXfacing".
_USER_FACING_RE = re.compile(
    r"\b("
    r"authentication|authorisation|authorization"
    r"|api|endpoint|endpoints|url|urls|route|routes"
    r"|password|passwords|token|tokens|session|sessions"
    r"|login|logout|signup|register"
    r"|breaking|interface"
    r"|schema|migration|migrations|database"
    r")\b"
    r"|\buser[ -]facing\b",
    re.IGNORECASE,
)


def compare_kit_versions(
    kit: VisibleKit, from_version: str, to_version: str
) -> dict:
    """
    Summarise changes between two kit versions using ``CHANGELOG.md``.

    Returns every section of the kit's changelog whose
    version label falls strictly after *from_version* and up to and
    including *to_version* (versions are compared semantically).
    The argument order does not matter: the function normalises the
    range so that the lower version is always the exclusive lower bound.

    A ``user_facing_warning`` flag is set when any returned section
    contains keywords associated with end-user impact (authentication,
    API routes, passwords, sessions, breaking changes, schema, etc.).

    :param kit: The kit.
    :param from_version: One end of the version range (exclusive), e.g.
        ``"v1.0.0"``.
    :param to_version: Other end of the version range (inclusive), e.g.
        ``"v2.0.0"``.
    :returns: Dict with keys:

        ``changes``
            List of ``{"version": str, "summary": str}`` dicts for
            each changelog section in the requested range, ordered
            from oldest to newest.

        ``user_facing_warning``
            ``True`` when any change section contains keywords
            suggesting an impact on end-users.

    :raises FileNotFoundError: If the kit has no ``CHANGELOG.md``.
    """
    changelog_path = kit.kit.path / "CHANGELOG.md"
    if not changelog_path.exists():
        raise FileNotFoundError(
            f"No CHANGELOG.md found for kit {kit.address!r}"
        )

    sections = _parse_changelog(
        changelog_path.read_text(encoding="utf-8", errors="replace")
    )

    from_tuple = _parse_version_tuple(from_version)
    to_tuple = _parse_version_tuple(to_version)

    # Normalise ordering so the range is always lo < v <= hi,
    # regardless of whether the caller passes (from, to) or (to, from).
    lo, hi = (
        (from_tuple, to_tuple)
        if from_tuple <= to_tuple
        else (to_tuple, from_tuple)
    )

    selected = {
        v: body
        for v, body in sections.items()
        if lo < _parse_version_tuple(v) <= hi
    }

    # Sort selected sections oldest → newest.
    ordered = dict(
        sorted(
            selected.items(),
            key=lambda kv: _parse_version_tuple(kv[0]),
        )
    )

    user_facing = any(
        bool(_USER_FACING_RE.search(body)) for body in ordered.values()
    )

    return {
        "changes": [
            {"version": v, "summary": body} for v, body in ordered.items()
        ],
        "user_facing_warning": user_facing,
    }
