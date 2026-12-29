"""
Reading kits: their sections, their files, and which version a caller is
served.

Which kits exist for a caller, and which kit an address (``name`` or
``space/name``) means, is decided in :mod:`app.visibility`. The functions here
take a kit found there, or the whole catalog. How a kit looks on disk is in
:mod:`app.kit_index`.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from app.catalog.errors import CatalogNotFoundError
from app.config import PinProfile, UnpinnedPolicy, get_settings
from app.identity import current_claims
from app.kit_files import kit_files
from app.kit_index import (
    BrokenKitError,
    KitApplicability,
    KitIndex,
    version_key,
)
from app.visibility import Through, VisibleCatalog, VisibleKit

logger = logging.getLogger(__name__)


class KitNotFoundError(CatalogNotFoundError):
    """
    Raised when a requested kit name does not match any known kit.

    :param name: The kit name that was requested.
    """

    def __init__(self, name: str) -> None:
        """
        Initialise the error with the missing kit name.

        :param name: Requested kit name.
        """
        super().__init__(f"Kit not found: {name!r}")
        self.name = name


class KitVersionNotFoundError(CatalogNotFoundError):
    """
    Raised when a requested version does not exist for a kit.

    :param name: The kit name.
    :param version: The requested version string, e.g. ``"v1"``.
    """

    def __init__(self, name: str, version: str) -> None:
        """
        Initialise the error with the kit name and missing version.

        :param name: Kit name.
        :param version: Requested version string.
        """
        super().__init__(f"Version {version!r} not found for kit {name!r}")
        self.name = name
        self.version = version


class KitSectionNotFoundError(CatalogNotFoundError):
    """
    Raised when a requested section id does not exist in a kit index.

    :param name: The kit name.
    :param unknown: The section ids that could not be resolved.
    :param valid: The valid section ids available for the kit.
    """

    def __init__(self, name: str, unknown: list[str], valid: list[str]) -> None:
        """
        Initialise the error with the kit name and section ids.

        :param name: Kit name.
        :param unknown: Section ids that were requested but not found.
        :param valid: Section ids that are available for the kit.
        """
        super().__init__(
            f"Unknown section(s) {unknown!r} for kit {name!r}; "
            f"valid sections: {valid!r}"
        )
        self.name = name
        self.unknown = unknown
        self.valid = valid


@dataclass(frozen=True)
class KitInfo:
    """
    What the lists of kits say about one kit.

    :param name: What the caller calls it (:attr:`VisibleKit.address`).
    :param space: The space it belongs to.
    :param description: The summary of its newest major.
    :param versions: Its majors, oldest first.
    :param through: The subscriptions that give it to the caller.
    :param mandatory: Whether its space points everybody at it.
    :param error: Why it cannot be served, ``None`` if it can. It is listed
        all the same, for those who can repair it.
    """

    name: str
    space: str
    description: str
    versions: tuple[str, ...]
    through: tuple[Through, ...]
    mandatory: bool
    error: str | None = None

    @property
    def latest_version(self) -> str:
        """The newest major."""
        return self.versions[-1]


def kit_info(kit: VisibleKit) -> KitInfo:
    """Describe a kit by its newest major."""
    error = kit.kit.error()
    return KitInfo(
        name=kit.address,
        space=kit.space,
        description="" if error else kit.kit.index(kit.kit.latest).summary,
        versions=tuple(kit.kit.majors),
        through=kit.through,
        mandatory=kit.mandatory,
        error=error,
    )


def find_kit(name: str, catalog: VisibleCatalog) -> VisibleKit:
    """
    Return the kit at an address.

    :param name: ``name`` or ``space/name``.
    :param catalog: What the caller sees.
    :raises KitNotFoundError: If the caller sees no kit there. The error is
        the same whether the kit is hidden or does not exist.
    :raises app.catalog.errors.AmbiguousNameError: If several kits have it.
    """
    kit = catalog.find_kit(name)
    if kit is None:
        raise KitNotFoundError(name)
    return kit


def _unknown_tools(applicability: KitApplicability) -> list[str]:
    """Return the kit's ``requires_tools`` missing from ``QM_KNOWN_TOOLS_FILE``.

    Empty when no known-tools file is configured (no check).
    """
    try:
        known = get_settings().known_tools
    except Exception:  # noqa: BLE001 - unconfigured env: no check
        return []
    if known is None:
        return []
    return [t for t in applicability.requires_tools if t not in known]


def usable_kits(
    catalog: VisibleCatalog,
) -> tuple[list[VisibleKit], list[dict[str, str]]]:
    """
    Return the kits that can be served, and what is wrong with the others.

    One kit that cannot be loaded must not take the others with it.

    :returns: ``(kits, warnings)``, each warning ``{"kit", "error"}``.
    """
    usable: list[VisibleKit] = []
    warnings: list[dict[str, str]] = []
    for kit in catalog.kits:
        error = kit.kit.error()
        if error is not None:
            warnings.append({"kit": kit.address, "error": error})
            continue
        if unknown := _unknown_tools(kit.kit.manifest):
            error = (
                f"requires_tools names tools unknown to this deployment: "
                f"{', '.join(unknown)}"
            )
            warnings.append({"kit": kit.address, "error": error})
        usable.append(kit)
    return usable, warnings


def index_of(kit: VisibleKit, version: str) -> KitIndex:
    """
    Return the index of one major of a kit.

    :raises KitVersionNotFoundError: If the kit has no such major.
    :raises BrokenKitError: If the major cannot be loaded.
    """
    if version not in kit.kit.majors:
        raise KitVersionNotFoundError(kit.address, version)
    return kit.kit.index(version)


def read_kit_outline(
    kit: VisibleKit, version: str | None = None
) -> dict[str, Any]:
    """
    Return a cheap section map for a kit without loading section bodies.

    Read this before :func:`read_kit` to decide which sections the
    current task needs, then pull only those.

    :param kit: The kit.
    :param version: Major version string; defaults to the latest.
    :returns: ``{name, version, summary, domains, sections}`` where
        *domains* lists the major's domain tags as written and each section
        is ``{id, title, gloss, always_load, bytes}``.
    :raises KitVersionNotFoundError: If *version* does not exist.
    :raises BrokenKitError: If the major cannot be loaded.
    """
    version = version or kit.kit.latest
    index = index_of(kit, version)
    return {
        "name": kit.address,
        "version": version,
        "summary": index.summary,
        "domains": list(index.domains),
        "sections": [
            {
                "id": s.id,
                "title": s.title,
                "gloss": s.gloss,
                "always_load": s.always_load,
                "bytes": kit.kit.section_file(version, s).stat().st_size,
            }
            for s in index.sections
        ],
    }


def read_kit(
    kit: VisibleKit,
    version: str | None = None,
    sections: list[str] | None = None,
) -> str:
    """
    Return the content of an instruction kit.

    :param kit: The kit.
    :param version: Major version string, e.g. ``"v1"``.  Defaults to
        the latest available version when omitted.
    :param sections: Optional list of section ids (see
        :func:`read_kit_outline`).  When omitted, all sections are
        concatenated in document order, the complete instructions.
        When given, only those sections are returned, in document order.
    :returns: UTF-8 Markdown for the requested sections.
    :raises KitVersionNotFoundError: If *version* does not exist.
    :raises KitSectionNotFoundError: If a requested section id is
        unknown for the kit.
    :raises BrokenKitError: If the kit cannot be loaded.
    """
    version = version or kit.kit.latest
    selected = index_of(kit, version).sections
    if sections is not None:
        valid = [s.id for s in selected]
        unknown = [s for s in sections if s not in valid]
        if unknown:
            raise KitSectionNotFoundError(kit.address, unknown, valid)
        selected = [s for s in selected if s.id in sections]
    files = [kit.kit.section_file(version, s) for s in selected]
    return "\n\n".join(section_body(f).strip("\n") for f in files) + "\n"


def read_kit_files(kit: VisibleKit, version: str) -> dict[str, bytes]:
    """
    Return the scripts and other files of a kit major, by path.

    :raises KitVersionNotFoundError: If *version* does not exist.
    """
    if version not in kit.kit.majors:
        raise KitVersionNotFoundError(kit.address, version)
    files = kit_files(kit.kit.majors[version])
    return {path: file.read_bytes() for path, file in files.items()}


def section_body(path: Path) -> str:
    """Return the text of a section file."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:  # changed since the check
        raise BrokenKitError(
            f"Section file {path.name!r} is unreadable"
        ) from exc


# ---------------------------------------------------------------------------
# Version pinning: effective-version resolution and version notes
# ---------------------------------------------------------------------------
#
# Whoever writes an agent's prompt owns its pins: the agent passes them on each
# call (from its system prompt, or from a repo's ``.quartermaster.toml`` when
# it has a workspace). An operator can add server-side pin profiles matched by
# a token claim. The agent-facing tools (``get_kit``, ``resolve_kits``)
# resolve an *effective* version: an explicit version, then a caller pin, then
# a profile pin, then the unpinned policy. A kit served below its newest major
# gets a short *note* on the newer one, which the agent reports after its work.


def _version_policy_for(kit: VisibleKit) -> dict[str, Any]:
    """
    Return the operator version policy for *kit*, ``{}`` without one.

    Settings access is tolerant of an unconfigured/invalid environment
    (mirrors the resolver's engine-config handling): any failure yields
    no policy rather than breaking a resolve.
    """
    try:
        return kit.rule(get_settings().version_policy()) or {}
    except Exception:  # noqa: BLE001 - never fail a resolve over the policy
        return {}


def _pin_context() -> tuple[PinProfile | None, UnpinnedPolicy]:
    """
    Return the caller's matching pin profile and the deployment default.

    The first profile whose claim matches the caller's token wins. Settings
    access is tolerant of an unconfigured environment (no profiles, the
    ``latest`` default); a broken profiles file already failed startup.

    :returns: ``(profile_or_None, deployment_unpinned_policy)``.
    """
    try:
        settings = get_settings()
        profiles = settings.pin_profiles
        default: UnpinnedPolicy = settings.unpinned_policy
    except Exception:  # noqa: BLE001 - unconfigured env: plain defaults
        return None, "latest"
    claims = current_claims()
    profile = next((p for p in profiles if p.matches(claims)), None)
    return profile, default


def _version_note(
    served: str, versions: list[str], policy: dict[str, Any]
) -> str | None:
    """
    Say that a newer major than the served one exists.

    Older majors are never mentioned: whoever gets the newest one has
    nothing to do.

    :param served: The major being served.
    :param versions: All available majors, oldest → newest.
    :param policy: The operator's version policy for the kit; deprecated
        majors are not offered.
    :returns: One sentence, or ``None`` when there is nothing newer.
    """
    deprecated = policy.get("deprecated", [])
    newer = [
        v for v in versions[versions.index(served) + 1 :] if v not in deprecated
    ]
    if not newer:
        return None
    state = "deprecated" if served in deprecated else "not the newest"
    return f"{served} is {state}; {newer[-1]} is available."


class EffectiveVersion(NamedTuple):
    """
    The version a caller is served, and why.

    :param version: The major version to serve.
    :param note: What the caller should know about the choice, or ``None``.
    :param pinned: Whether a valid pin (caller or profile) chose *version*.
    """

    version: str
    note: str | None
    pinned: bool


def resolve_effective_version(
    kit: VisibleKit,
    *,
    version: str | None = None,
    pin: str | None = None,
    pins: Mapping[str, str] | None = None,
) -> EffectiveVersion:
    """
    Resolve the version a caller should be served, plus any note on it.

    A kit that the caller has through a held subscription has only the held
    major here (:mod:`app.visibility`), so every rule chooses from that.

    Decision order:

    * an explicit *version* (validated) always wins;
    * otherwise the pin applies: the caller's, or failing that the
      matching pin profile's;
    * a pin to a major that does not exist (rolled back or removed) falls
      through to the next rule and is named in the note; it never raises,
      so a stale pin cannot brick a resolve;
    * the unpinned policy picks the **latest** or **earliest** major: the
      matching profile's ``unpinned`` if set, else ``QM_UNPINNED_POLICY``;
    * the operator's ``min_version`` floor then lifts an unpinned pick.
      Pins are not lifted.

    A kit served below its newest major gets a note, pinned or not, and so
    does one with a stale pin.

    :param kit: The kit.
    :param version: Explicit version override, if any.
    :param pin: The caller's pin for this kit, if any.
    :param pins: Or all their pins by kit address, to pick this kit's from.
    :returns: The served version, the note on it and whether a pin chose it.
    :raises KitVersionNotFoundError: If an explicit *version* is unknown.
    """
    versions = list(kit.kit.majors)

    # An explicit version is authoritative.
    if version is not None:
        if version not in versions:
            raise KitVersionNotFoundError(kit.address, version)
        return EffectiveVersion(version, None, pinned=False)

    pin = pin if pin is not None else kit.pin(pins or {})
    profile, unpinned = _pin_context()
    if profile is not None:
        pin = pin if pin is not None else kit.rule(profile.pins)
        unpinned = profile.unpinned or unpinned
    policy = _version_policy_for(kit)
    if pin is not None and pin in versions:
        note = _version_note(pin, versions, policy)
        return EffectiveVersion(pin, note, pinned=True)

    served = versions[0] if unpinned == "earliest" else versions[-1]
    floor = policy.get("min_version")
    if floor in versions:
        served = max(served, floor, key=version_key)

    note = _version_note(served, versions, policy)
    if pin is not None:
        stale = f"The pinned {pin} is not available; {served} is used instead."
        note = f"{stale} {note}" if note else stale
    return EffectiveVersion(served, note, pinned=False)
