"""
FastMCP provider serving kit majors as skills (SEP-2640).

:class:`KitSkillProvider` builds on FastMCP's
:class:`~fastmcp.skills.provider.SkillManifestProvider`, which registers the
Skills extension (``skills/list``, ``skills/get``) and serves each skill file
as a resource. Three things differ from the stock provider:

- **Targeted lookups.** ``skills/get`` and ``resources/read`` resolve only the
  one kit major their URI names (see :mod:`app.skills.catalog`), instead of
  loading every manifest of the catalog on each request.
- **Listing is a deployment choice.** ``QM_SKILLS_LISTING`` decides whether
  ``skills/list`` and ``resources/list`` advertise anything; ``skills/get``
  and ``resources/read`` serve every kit major the caller may see either
  way, as the extension requires for unlisted skills.
- **Fetch telemetry.** Reading a skill file and ``skills/get`` count as
  fetches of the kit (:mod:`app.selection_metrics`), linked to the
  ``resolve_kits`` offer that preceded them.

What the request's caller may see is decided in :mod:`app.visibility`; the URIs
of any other kit are unknown to them (``-32602`` on ``skills/get``, not found
on ``resources/read``), like those of a kit that does not exist.
"""

import logging
from collections.abc import Mapping, Sequence
from contextlib import suppress
from typing import Any, NamedTuple

import anyio
from fastmcp.resources.base import Resource
from fastmcp.server.dependencies import get_context
from fastmcp.skills import MCPSkill, SkillFile, SkillManifest
from fastmcp.skills.models import SkillFrontmatter
from fastmcp.skills.provider import (
    SkillFileResource,
    SkillManifestProvider,
    SkillManifestResource,
    _once_per_request,
)
from fastmcp.utilities.versions import VersionSpec
from mcp.server.context import ServerRequestContext
from mcp.shared.exceptions import MCPError
from mcp.types import INVALID_PARAMS
from pydantic import AnyUrl, ValidationError

from app import selection_metrics
from app.catalog.errors import AmbiguousNameError
from app.config import get_settings
from app.mcp_protocol import mcp_session_id
from app.skills.catalog import KitSkill, kit_skill
from app.skills.generate import (
    SKILL_FILE,
    SKILL_SCHEME,
    file_uri,
    parse_file_uri,
)
from app.visibility import VisibleCatalog, visible_catalog

logger = logging.getLogger(__name__)

_MANIFEST_FILE = "_manifest"


def _listing_enabled() -> bool:
    """Return whether this deployment advertises skills in list calls."""
    try:
        return get_settings().skills_listing == "all"
    except ValidationError:
        return False


def _session_id() -> str | None:
    """Return the MCP session id of the current request, if any."""
    context = None
    with suppress(RuntimeError):
        context = get_context()
    return mcp_session_id(context)


def _record_read(skill: KitSkill, file: str) -> None:
    """Record a skill file read as a fetch of the kit."""
    selection_metrics.record_fetch(
        kit=skill.kit.key,
        version=skill.version,
        via="resources/read",
        session_id=_session_id(),
    )


class _Served(NamedTuple):
    """A generated kit skill with its validated FastMCP manifest."""

    skill: KitSkill
    manifest: SkillManifest


def _served(skill: KitSkill | None) -> _Served | None:
    """Pair *skill* with its manifest; ``None`` if it fails validation."""
    if skill is None:
        return None
    try:
        manifest = SkillManifest(
            frontmatter=SkillFrontmatter.model_validate(
                dict(skill.content.frontmatter)
            ),
            files={
                path: SkillFile(
                    digest=skill.content.digests[path], size=len(data)
                )
                for path, data in skill.content.files.items()
            },
        )
    except ValidationError as exc:
        logger.warning(
            "kit %r %s is not a valid skill: %s",
            skill.kit.name,
            skill.version,
            exc,
        )
        return None
    return _Served(skill, manifest)


class KitSkillProvider(SkillManifestProvider):
    """Serve every kit major the caller can see as a skill."""

    async def _catalog(self) -> VisibleCatalog:
        """Return what the caller sees, read once per request."""

        async def load() -> VisibleCatalog:
            # The worker thread runs in a copy of this context, so it sees
            # the request's caller.
            return await anyio.to_thread.run_sync(visible_catalog)

        return await _once_per_request(self, "catalog", load)

    async def _skill(self, address: str, version: str) -> _Served | None:
        """Look one kit major up once per request, off the event loop."""
        catalog = await self._catalog()

        async def load() -> _Served | None:
            return _served(
                await anyio.to_thread.run_sync(
                    kit_skill, catalog, address, version
                )
            )

        try:
            return await _once_per_request(
                self, f"kit:{version}/{address}", load
            )
        except AmbiguousNameError as exc:
            raise MCPError(INVALID_PARAMS, str(exc)) from exc

    async def _skill_for_uri(self, uri: str) -> tuple[_Served, str] | None:
        """Return the skill and file a kit skill URI names, if visible."""
        parsed = parse_file_uri(uri)
        if parsed is None:
            return None
        address, version, file = parsed
        served = await self._skill(address, version)
        if served is None:
            return None
        return served, file

    async def load_manifests(self) -> Mapping[str, SkillManifest]:
        """Return the manifest of every kit major the caller can see."""
        majors = [
            (kit.address, version)
            for kit in (await self._catalog()).kits
            for version in kit.kit.majors
        ]
        manifests: dict[str, SkillManifest] = {}
        for address, version in majors:
            served = await self._skill(address, version)
            if served is not None:
                manifests[served.skill.path] = served.manifest
        return manifests

    async def read_file(self, resource: SkillFileResource) -> bytes:
        """Return a skill file's bytes and record what it delivered."""
        found = await self._skill_for_uri(str(resource.uri))
        if found is None or found[1] not in found[0].skill.content.files:
            raise FileNotFoundError(f"Unknown skill file: {resource.uri}")
        served, file = found
        _record_read(served.skill, file)
        return served.skill.content.files[file]

    # -----------------------------------------------------------------
    # Resources: targeted reads, listing per deployment
    # -----------------------------------------------------------------

    async def _list_resources(self) -> Sequence[Resource]:
        # Built by _get_resource, not FastMCP's listing, so a listed
        # resource carries the same metadata as a read one (SKILL.md named
        # after the skill, as SEP-2640 recommends).
        if not _listing_enabled():
            return []
        resources: list[Resource] = []
        for path, manifest in (await self.load_manifests()).items():
            for file in [*manifest.files, _MANIFEST_FILE]:
                resource = await self._get_resource(
                    f"{SKILL_SCHEME}{path}/{file}"
                )
                if resource is not None:
                    resources.append(resource)
        return resources

    async def _get_resource(
        self, uri: str, version: VersionSpec | None = None
    ) -> Resource | None:
        found = await self._skill_for_uri(uri)
        if found is None:
            return None
        (skill, manifest), file = found
        if file == _MANIFEST_FILE:
            return SkillManifestResource(
                uri=AnyUrl(uri),
                name=f"{skill.path}/{_MANIFEST_FILE}",
                description=f"File listing for {skill.kit.name}",
                mime_type="application/json",
                manifest=manifest,
            )
        entry = manifest.files.get(file)
        if entry is None:
            return None
        frontmatter = manifest.frontmatter
        is_skill_md = file == SKILL_FILE
        return SkillFileResource(
            uri=AnyUrl(uri),
            name=frontmatter.name if is_skill_md else f"{skill.path}/{file}",
            description=frontmatter.description if is_skill_md else None,
            # Binary: a client saves it instead of showing it to the model.
            mime_type=(
                "text/markdown"
                if file.endswith(".md")
                else "application/octet-stream"
            ),
            provider=self,
            skill_path=skill.path,
            file_path=file,
            file=entry,
        )

    # -----------------------------------------------------------------
    # Skills extension source: unlisted skills stay gettable
    # -----------------------------------------------------------------

    async def _skill_uris(self, uri: str | None = None) -> Sequence[str]:
        if uri is None:
            if not _listing_enabled():
                return []
            return [
                f"{SKILL_SCHEME}{path}/{SKILL_FILE}"
                for path in await self.load_manifests()
            ]
        found = await self._skill_for_uri(uri)
        if found is None or found[1] != SKILL_FILE:
            return []
        return [uri]

    async def _list_skill_entries(
        self, context: ServerRequestContext[Any, Any]
    ) -> Sequence[MCPSkill]:
        if not _listing_enabled():
            return []
        # Not FastMCP's listing: it rejects the whole catalog when one skill
        # path is the parent of another, as for a kit named like a space.
        # Their files stay distinct (see parse_file_uri).
        return [
            manifest.to_mcp_skill(path)
            for path, manifest in (await self.load_manifests()).items()
            if await self._is_served(path, manifest)
        ]

    async def _get_skill_entry(
        self, uri: str, context: ServerRequestContext[Any, Any]
    ) -> MCPSkill | None:
        found = await self._skill_for_uri(uri)
        if found is None:
            return None
        (skill, manifest), file = found
        if file != SKILL_FILE or uri != file_uri(
            skill.address, skill.version, SKILL_FILE
        ):
            return None
        if not await self._is_served(skill.path, manifest):
            return None
        # skills/get is bound on the sessionless protocol only.
        selection_metrics.record_fetch(
            kit=skill.kit.key,
            version=skill.version,
            via="skills/get",
            session_id=None,
        )
        return manifest.to_mcp_skill(skill.path)
