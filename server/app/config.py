"""
Application settings loaded from environment variables via pydantic-settings.
"""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlparse

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    StringConstraints,
    ValidationError,
    computed_field,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.catalog_rules import validate_team_id
from app.roles import parse_claim_path


class KitLayerConfig(BaseModel):
    """
    Configuration for a single named kit layer.

    Layers are ordered base → overlay (first entry = lowest priority).
    A kit name present in multiple layers is owned entirely by the
    highest-priority layer that contains it (kit-level shadowing), except
    for sections the base layer marks ``binding = true`` — those always
    appear in the merged kit even when shadowed.

    :param name: URL-safe identifier, e.g. ``"company"`` or ``"team-local"``.
        Used as the layer path segment in ``/api/kits/layers/{name}`` and
        ``/dav/{name}/``.
    :param path: Local filesystem path to the kit catalog root for this layer.
    :param readonly: Master switch — when true, both REST and WebDAV writes to
        this layer are rejected with HTTP 403. Acts as the default for the
        per-surface overrides below.
    :param readonly_rest: Override for the REST surface (the web UI and the
        programmatic ``/api`` clients, which are hard-enforced together). When
        ``None`` it falls back to :attr:`readonly`.
    :param readonly_webdav: Override for the WebDAV authoring surface. When
        ``None`` it falls back to :attr:`readonly`. Lets an externally-synced
        (e.g. rsync'd) layer lock one surface while leaving the other writable.
    :param role: Token role that makes a caller a member of the team this
        layer belongs to. ``None``: the layer is company-wide. A layer with
        a role is a team's catalog and its name is the team id.
    :param title: Display name of the team (default: the layer name).
    :param source_url: Link to the git repository a read-only team catalog
        comes from.
    """

    name: str
    path: Path
    readonly: bool = False
    readonly_rest: bool | None = None
    readonly_webdav: bool | None = None
    role: str | None = None
    title: str | None = None
    source_url: str | None = None

    @property
    def company_wide(self) -> bool:
        """Whether the layer belongs to no team (it has no role)."""
        return self.role is None

    @property
    def rest_readonly(self) -> bool:
        """Effective read-only state for the REST surface."""
        return (
            self.readonly if self.readonly_rest is None else self.readonly_rest
        )

    @property
    def webdav_readonly(self) -> bool:
        """Effective read-only state for the WebDAV surface."""
        return (
            self.readonly
            if self.readonly_webdav is None
            else self.readonly_webdav
        )


def load_layers_from_toml(
    file_path: Path, *, kits: bool = True
) -> list[KitLayerConfig]:
    """
    Parse an ordered list of kit layers from a TOML config file.

    The file lists layers base → overlay as an array of tables::

        # /data/layers.toml
        [[layer]]
        name = "company"
        path = "company-kits"   # relative → resolved against this file's dir
        readonly = true         # locks both REST and WebDAV

        [[layer]]
        name = "synced"
        path = "/data/synced-kits"
        readonly_webdav = true  # rsync'd layer: block WebDAV, allow REST

        [[layer]]
        name = "design"          # a team's catalog: the name is the team id
        path = "/data/design-kits"
        role = "team-design"     # token role of the team's members
        title = "Design team"    # optional display name
        source_url = "https://git.example.com/design/kits"  # optional

    ``role``, ``title`` and ``source_url`` are for kit layers only
    (*kits* false, for prompt layers, rejects them). A layer with a role
    has a lowercase kebab-case name; a layer without one is company-wide.

    Relative ``path`` values are resolved against the **directory of the
    TOML file** (not the process CWD), so a self-contained
    ``layers.toml`` plus sibling catalog directories is portable. Absolute
    paths are used as-is.

    This is the single shared parser used by both :class:`Settings` and the
    WebDAV mount, so the file schema lives in exactly one place.

    :param file_path: Path to the layers TOML file.
    :param kits: Whether the file lists kit layers (teams allowed).
    :returns: Ordered, non-empty list of :class:`KitLayerConfig`.
    :raises FileNotFoundError: If *file_path* does not exist.
    :raises ValueError: If the document is malformed or defines no layers.
    """
    if not file_path.exists():
        raise FileNotFoundError(
            f"QM_KIT_LAYERS_FILE points at a missing file: {file_path}"
        )
    try:
        raw = tomllib.loads(file_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(
            f"Kit layers file {file_path} is not valid TOML: {exc}"
        ) from exc

    entries = raw.get("layer")
    if not isinstance(entries, list) or not entries:
        raise ValueError(
            f"Kit layers file {file_path} must define at least one "
            f"[[layer]] entry"
        )

    base_dir = file_path.resolve().parent
    layers: list[KitLayerConfig] = []
    seen_names: set[str] = set()
    for pos, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(
                f"Kit layers file {file_path}: [[layer]] #{pos} must be a table"
            )
        name = str(entry.get("name", "")).strip()
        path_str = str(entry.get("path", "")).strip()
        readonly = bool(entry.get("readonly", False))
        readonly_rest = (
            bool(entry["readonly_rest"]) if "readonly_rest" in entry else None
        )
        readonly_webdav = (
            bool(entry["readonly_webdav"])
            if "readonly_webdav" in entry
            else None
        )
        if not name or not path_str:
            raise ValueError(
                f"Kit layers file {file_path}: [[layer]] #{pos} must set "
                f"both 'name' and 'path'"
            )
        if name in seen_names:
            raise ValueError(
                f"Kit layers file {file_path}: duplicate layer name {name!r}"
            )
        seen_names.add(name)
        team = _team_fields(entry, name, kits, f"{file_path}: [[layer]] #{pos}")
        layer_path = Path(path_str)
        if not layer_path.is_absolute():
            layer_path = (base_dir / layer_path).resolve()
        layers.append(
            KitLayerConfig(
                name=name,
                path=layer_path,
                readonly=readonly,
                readonly_rest=readonly_rest,
                readonly_webdav=readonly_webdav,
                **team,
            )
        )
    return layers


def _team_fields(
    entry: dict[str, Any], name: str, kits: bool, where: str
) -> dict[str, str]:
    """Validate and return the team keys of a ``[[layer]]`` entry."""
    given = {k: entry[k] for k in ("role", "title", "source_url") if k in entry}
    if not given:
        return {}
    if not kits:
        raise ValueError(
            f"Layers file {where}: {', '.join(given)} are for kit layers only"
        )
    for key, value in given.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{where}: {key!r} must be a non-empty string")
    if "role" in given:
        validate_team_id(name, f"{where}: layer name (a team id)")
    url = given.get("source_url")
    if url is not None and urlparse(url).scheme not in ("http", "https"):
        raise ValueError(f"{where}: 'source_url' must be an http(s) URL")
    return {k: v.strip() for k, v in given.items()}


def load_version_policy_from_toml(
    file_path: Path,
) -> dict[str, dict[str, Any]]:
    """
    Parse an optional per-kit version-policy TOML file.

    The operator declares, per kit, a minimum acceptable major and/or a
    list of deprecated majors. An unpinned kit is never served below the
    minimum, and its ``version_note`` does not offer majors ruled out here.
    Pins are served as they are::

        [kits.module-auth-oidc]
        min_version = "v2"
        deprecated = ["v1"]

    :param file_path: Path to the policy TOML file.
    :returns: ``{kit_name: {"min_version": str | None,
        "deprecated": list[str]}}`` (empty when the file is absent).
    :raises ValueError: If the document is not valid TOML.
    """
    if not file_path.exists():
        return {}
    try:
        raw = tomllib.loads(file_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(
            f"Version policy file {file_path} is not valid TOML: {exc}"
        ) from exc
    kits = raw.get("kits", {})
    policy: dict[str, dict[str, Any]] = {}
    if isinstance(kits, dict):
        for name, entry in kits.items():
            if not isinstance(entry, dict):
                continue
            min_version = entry.get("min_version")
            deprecated = entry.get("deprecated", [])
            policy[str(name)] = {
                "min_version": (str(min_version) if min_version else None),
                "deprecated": [
                    str(v) for v in deprecated if isinstance(deprecated, list)
                ],
            }
    return policy


#: How a multi-version kit that no pin covers is served: its latest major
#: (the default) or its earliest.
UnpinnedPolicy = Literal["earliest", "latest"]
# What ``skills/list`` advertises (see app.skills.provider).
SkillsListing = Literal["none", "all"]

#: A kit major-version label as it appears in a pin, e.g. ``"v2"``.
MajorVersion = Annotated[str, StringConstraints(pattern=r"^v[0-9]+$")]


class PinProfileMatch(BaseModel):
    """
    The token claim a :class:`PinProfile` applies to.

    :param claim: Name of a claim of the caller's validated token, e.g.
        ``azp`` (the client the token was issued to) or a custom claim.
    :param value: The value the claim must have. A list-valued claim
        (``aud``, ``groups``) matches when it contains *value*.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim: str = Field(min_length=1)
    value: str = Field(min_length=1)

    def matches(self, claims: Mapping[str, Any]) -> bool:
        """
        Return whether *claims* carry the configured claim value.

        :param claims: The caller's validated token claims.
        :returns: True when the claim has the value (or contains it).
        """
        actual = claims.get(self.claim)
        if isinstance(actual, list):
            return self.value in actual
        return bool(actual == self.value)


class _ClaimProfile(BaseModel):
    """
    A named setting for the callers whose token carries a claim.

    :param name: Unique profile name, used in error messages and logs.
    :param match: The claim a caller must carry for the profile to apply.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    match: PinProfileMatch

    def matches(self, claims: Mapping[str, Any]) -> bool:
        """
        Return whether a caller with *claims* falls under this profile.

        :param claims: The caller's validated token claims.
        :returns: True when the configured claim has the configured value.
        """
        return self.match.matches(claims)


class PinProfile(_ClaimProfile):
    """
    Server-side kit pins and unpinned policy for one class of callers.

    :param unpinned: How kits without a pin are served for these callers.
        ``None`` keeps the deployment default (``QM_UNPINNED_POLICY``).
    :param pins: Per-kit major pins, ``{kit_name: "v<N>"}``.
    """

    unpinned: UnpinnedPolicy | None = None
    pins: dict[str, MajorVersion] = Field(default_factory=dict)


class ContextProfile(_ClaimProfile):
    """
    A default caller context for one class of callers.

    :param context: What the callers' project or team does, as an agent
        would pass it as ``context`` to ``resolve_kits``.
    """

    context: str = Field(min_length=1)

    @field_validator("context")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        """Reject a context that is only whitespace."""
        if not value.strip():
            raise ValueError("context must not be blank")
        return value.strip()


def load_known_tools(file_path: Path) -> frozenset[str]:
    """
    Parse the deployment's list of known tool IDs.

    A plain text file with one tool ID per line; blank lines and lines
    starting with ``#`` are ignored.

    :param file_path: Path to the known-tools file.
    :returns: The listed tool IDs.
    :raises ValueError: If the file is missing, unreadable or not UTF-8.
    """
    try:
        text = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(
            f"QM_KNOWN_TOOLS_FILE {file_path} cannot be read: {exc}"
        ) from exc
    lines = (line.strip() for line in text.splitlines())
    return frozenset(
        line for line in lines if line and not line.startswith("#")
    )


def _load_profiles_toml[P: _ClaimProfile](
    file_path: Path, model: type[P], label: str, env_var: str
) -> list[P]:
    """
    Parse a ``[[profiles]]`` file into validated profiles.

    :param file_path: Path to the profiles TOML file.
    :param model: The profile model each ``[[profiles]]`` entry becomes.
    :param label: What the profiles are called in error messages
        (``Pin`` gives ``Pin profiles file ...``).
    :param env_var: The setting that points at the file, for the
        missing-file message.
    :returns: The profiles in file order (empty when the file lists none).
    :raises ValueError: If the file is missing, is not valid TOML, has
        unknown keys, or a profile is malformed or duplicates a name.
    """
    if not file_path.exists():
        raise ValueError(f"{env_var} points at a missing file: {file_path}")
    where = f"{label} profiles file {file_path}"
    try:
        raw = tomllib.loads(file_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{where} is not valid TOML: {exc}") from exc

    unknown = set(raw) - {"profiles"}
    if unknown:
        raise ValueError(
            f"{where}: unknown top-level keys {sorted(unknown)}; "
            f"only [[profiles]] is allowed"
        )
    entries = raw.get("profiles", [])
    if not isinstance(entries, list):
        raise ValueError(
            f"{where}: 'profiles' must be an array of tables ([[profiles]])"
        )

    profiles: list[P] = []
    for pos, entry in enumerate(entries):
        try:
            profile = model.model_validate(entry)
        except ValidationError as exc:
            raise ValueError(
                f"{where}: [[profiles]] #{pos} is invalid: {exc}"
            ) from exc
        if any(p.name == profile.name for p in profiles):
            raise ValueError(
                f"{where}: duplicate profile name {profile.name!r}"
            )
        profiles.append(profile)
    return profiles


def load_pin_profiles_from_toml(file_path: Path) -> list[PinProfile]:
    """
    Parse the server-side pin profiles file.

    Profiles are listed in priority order; the first one matching a
    caller applies::

        [[profiles]]
        name = "assistant-platform"
        match = { claim = "azp", value = "assistant-platform" }
        unpinned = "latest"           # earliest | latest (optional)

        [profiles.pins]
        module-fastapi = "v2"

    :param file_path: Path to the profiles TOML file.
    :returns: The profiles in file order (empty when the file lists none).
    :raises ValueError: If the file is missing, is not valid TOML, has
        unknown keys, or a profile is malformed or duplicates a name.
    """
    return _load_profiles_toml(
        file_path, PinProfile, "Pin", "QM_PIN_PROFILES_FILE"
    )


def load_context_profiles_from_toml(file_path: Path) -> list[ContextProfile]:
    """
    Parse the server-side context profiles file.

    Profiles are listed in priority order; the first one matching a
    caller applies::

        [[profiles]]
        name = "platform-team"
        match = { claim = "groups", value = "platform" }
        context = "Internal platform team; Python services on Kubernetes."

    :param file_path: Path to the profiles TOML file.
    :returns: The profiles in file order (empty when the file lists none).
    :raises ValueError: If the file is missing, is not valid TOML, has
        unknown keys, or a profile is malformed or duplicates a name.
    """
    return _load_profiles_toml(
        file_path, ContextProfile, "Context", "QM_CONTEXT_PROFILES_FILE"
    )


# Server package root (server/), used for dev-only default data paths.
_SERVER_ROOT = Path(__file__).resolve().parents[1]
_CLIENT_REGISTRY_DEFAULT = _SERVER_ROOT / "var" / "client_registry.json"
_APP_TOKENS_DEFAULT = _SERVER_ROOT / "var" / "app_tokens.json"
# Built web-UI assets. Empty/missing → the SPA is simply not served (the
# API and MCP still work); the Docker image points this at the built dist.
_WEBUI_DIST_DEFAULT = _SERVER_ROOT / "webui_dist"
# Rendered Sphinx documentation. Empty/missing → the /docs site is simply not
# served (the API and MCP still work); the Docker image points this at the
# built HTML produced by the docs stage.
_DOCS_DIST_DEFAULT = _SERVER_ROOT / "docs_dist"
_EMBEDDINGS_CACHE_DEFAULT = _SERVER_ROOT / "var" / "embeddings"
_METRICS_LOCAL_DB_DEFAULT = _SERVER_ROOT / "var" / "metrics.db"
_PRIVATE_KITS_DEFAULT = _SERVER_ROOT / "var" / "private-kits"
_PRIVATE_PROMPTS_DEFAULT = _SERVER_ROOT / "var" / "private-prompts"

# Settings of older releases, and what replaces them. The first four belong to
# releases that only supported Keycloak.
_REPLACED_SETTINGS = {
    "QM_KEYCLOAK_URL": "QM_OIDC_ISSUER",
    "QM_KEYCLOAK_REALM": "QM_OIDC_ISSUER",
    "QM_KEYCLOAK_AUDIENCE": "QM_OIDC_AUDIENCE",
    "QM_WEBUI_KEYCLOAK_CLIENT_ID": "QM_WEBUI_OIDC_CLIENT_ID",
    "QM_INITIAL_EDITORS": (
        "QM_ADMIN_ROLE, a role that the identity provider grants"
    ),
    "QM_ROLE_STORE_PATH": (
        "QM_ROLE_CLAIMS: roles now come from the identity provider's tokens"
    ),
}


class Settings(BaseSettings):
    """
    Runtime configuration for the Quartermaster MCP server.

    All values are read from environment variables (case-insensitive).
    Required variables must be present; optional variables fall back to
    the declared default.

    :param auth_disabled: When true, run fully auth-less (all authentication
        and authorization off) for trusted environments — the JWT middleware
        and User-Agent gate are not installed, every caller is a single
        synthetic local operator with full access, and the OIDC well-known
        routes are not served.
        Makes ``oidc_issuer``/``oidc_audience`` optional. **Never enable in
        production.** Defaults false; logs a loud startup warning when on.
    :param oidc_issuer: Issuer URL of the OpenID Connect provider
        (``QM_OIDC_ISSUER``), exactly as its discovery document and the
        ``iss`` claim of its tokens state it. The endpoints and signing keys
        are discovered from it (:mod:`app.oidc`).  Required unless
        ``auth_disabled`` is true.
    :param oidc_audience: Value the ``aud`` claim of an access token must
        contain (``QM_OIDC_AUDIENCE``), so that tokens issued for other
        applications are rejected.  Required unless ``auth_disabled`` is true.
    :param oidc_user_id_claim: Token claim that identifies a user for good
        (``QM_OIDC_USER_ID_CLAIM``, default ``sub``). Private kits, app
        tokens and metrics are keyed on its value, so changing it on a running
        deployment detaches users from what they own.
    :param role_claims: Where an access token lists the caller's roles
        (``QM_ROLE_CLAIMS``), as claim paths whose values are merged; the
        syntax is described in :mod:`app.roles`. A claim holds a list of role
        names or a single one. The default covers Keycloak (realm roles, and
        roles of this server's own client) and Entra ID (``roles``). Give a
        comma-separated list or a JSON array.
    :param editor_role: Role that lets a member of a team change that team's
        catalog (``QM_EDITOR_ROLE``, default ``ai-skill-editor``).
    :param admin_role: Role that lets a caller change the company-wide
        catalogs and manage everybody's app tokens (``QM_ADMIN_ROLE``, default
        ``ai-skill-admin``).
    :param tls_ca_bundle: Optional path to a PEM CA bundle used to verify
        the identity provider's TLS certificate on outbound calls.  Set this
        when the provider is served by a private/internal CA that is not in
        the system trust store.  Ignored when ``tls_insecure_skip_verify`` is
        true.
    :param tls_insecure_skip_verify: When true, disables TLS certificate
        and hostname verification for outbound identity provider calls.
        **For quick POC/testing only — never use in production.**  Takes
        precedence over ``tls_ca_bundle``.
    :param kits_root: Path to a single-root kit catalog directory.
        Single-root option; set ``QM_KITS_ROOT`` when you have one catalog.
        Superseded by ``kit_layers_file`` / ``QM_KIT_LAYERS_FILE`` for
        multi-root layered setups — if both are set, ``kit_layers_file`` wins.
        At least one of ``kits_root`` or ``kit_layers_file`` is required.
    :param kit_layers_file: Path to a TOML file listing named kit layers
        (``QM_KIT_LAYERS_FILE``), ordered base → overlay::

            [[layer]]
            name = "company"
            path = "company-kits"   # relative → resolved against this file
            readonly = true

            [[layer]]
            name = "team"
            path = "team-kits"

        Relative layer ``path`` values are resolved against the file's own
        directory.  If set, ``kits_root`` is ignored.  At least one layer
        must be writable (``readonly`` omitted or ``false``).
    :param webui_oidc_client_id: Public client id used by the browser web UI for
        the OIDC authorization-code + PKCE flow.  Advertised to the SPA via
        runtime config.
    :param mcp_client_id: Public client id that MCP clients sign in with
        (``QM_MCP_CLIENT_ID``), shown in the setup snippets of the Connect
        page. Set it when the provider does not let clients register
        themselves, as Entra ID does not.
    :param client_registry_path: Path to the JSON file recording
        registered client User-Agents. Non-browser clients must register
        their User-Agent before calling the API or MCP endpoint. Defaults
        to a dev-only path under ``server/var/``; set this to a writable
        location on the data volume in production (e.g.
        ``/data/client_registry.json``).
    :param webui_dist: Directory of built web-UI assets to serve. When it
        does not exist the SPA is simply not mounted (the API and MCP are
        unaffected). The Docker image points this at the built ``dist``.
    :param docs_dist: Directory of rendered Sphinx documentation to serve at
        ``/docs``. When it does not exist the docs site is simply not mounted
        (the API and MCP are unaffected). The Docker image points this at the
        HTML produced by the docs build stage.
    :param app_tokens_path: Path to the JSON file storing hashed per-user
        WebDAV app tokens. Defaults to a dev-only path under ``server/var/``;
        set to a writable data-volume path in production.
    :param app_token_max_absence_days: Days without a login at the identity
        provider after which a user's app tokens are rejected
        (``QM_APP_TOKEN_MAX_ABSENCE_DAYS``, default 30). The next login
        reactivates them.
    :param dav_require_tls: When true (default), the ``/dav`` WebDAV
        endpoint refuses HTTP Basic over plain HTTP — credentials must
        travel over TLS. Set false only for local non-TLS testing.
    :param resource_base_url: Public origin (scheme + host, no path) of
        this server, e.g. ``https://instructions.example.com``.  Used
        to construct the OAuth metadata URLs and ``WWW-Authenticate``
        headers that enable OAuth-aware clients to discover the identity
        provider automatically.  Must not include a trailing slash or path.
    :param oauth_scopes: Whitespace-separated list of OAuth scopes the web UI
        requests and the well-known documents advertise, so that OAuth
        clients (e.g. VS Code) request the same ones.  Some providers only
        issue a token for this server when one of its own scopes is
        requested (Entra ID: ``api://<client id>/<scope>``).  Defaults to
        ``openid profile email``.
    :param dev_auth_enabled: Dev-only gate. When true, the ``/auth/dev/*``
        token-minting router is mounted so the app can run locally without
        an IdP. **Must be unset/false in production** (deploy invariant);
        when false the dev routes are a plain 404, not merely rejected.
    :param dev_shared_secret: Dev-only HS256 signing secret. When set, the
        middleware accepts self-minted HS256 dev tokens (still enforcing the
        same ``iss``/``aud`` as real tokens); when unset, HS256 tokens are
        rejected outright — which is the safe default. **Never commit a
        value and never set it in production.**
    :param dev_roles: Dev-only. Roles that dev tokens carry
        (``QM_DEV_ROLES``, comma-separated or a JSON array). Unset: every
        configured role; empty: none.
    :param copilot_auth_enabled: When true, allow fixed-header
        authentication for clients that cannot present a bearer token.
        Header credentials are validated against the IDP token
        endpoint. This supplements (but does not replace) JWT bearer
        validation.
    :param copilot_auth_timeout_seconds: Timeout for token-endpoint
        requests used for fixed-header validation.
    :param copilot_auth_scope: ``scope`` sent with those requests. Unset by
        default; Entra ID requires one (``api://<client id>/.default``).
    :param github_owner: Optional GitHub repository owner used when
        materializing kit extension requests as repository issues.
    :param github_repo: Optional GitHub repository name used when
        materializing kit extension requests as repository issues.
    :param github_token: Optional GitHub personal access token with
        permission to create issues in ``github_owner/github_repo``.
    :param github_default_assignee: Optional default assignee username
        to attach to created issues.
    :param issue_backend: Which maintainer-notification backend
        materializes kit-extension/gap requests: ``"github"``, ``"gitlab"``,
        or ``"none"`` (disable). Unset defaults to ``"github"`` for
        back-compat with deployments that only set ``GITHUB_*`` settings.
    :param gitlab_base_url: Base URL of the GitLab instance (default
        ``https://gitlab.com``; override for self-hosted GitLab).
    :param gitlab_project_id: GitLab project id or URL-encoded path used
        when materializing kit extension requests as project issues.
    :param gitlab_token: GitLab personal/project access token with
        permission to create issues in ``gitlab_project_id``.
    :param gitlab_default_assignee_id: Optional default assignee user id
        to attach to created issues.
    :param embeddings_enabled: When true (default), ``resolve_kits`` uses
        local embeddings, with keyword search, to select kits and rank their
        sections. Without the embedding dependency or model it selects by
        keyword only; set false for such a slim deployment.
    :param embeddings_model: Embedding model id loaded by the embedding
        backend (default ``BAAI/bge-small-en-v1.5``).
    :param embeddings_cache_dir: Directory for the model files and cached
        kit-document embeddings, keyed by model id and document text.
    :param embeddings_min_score: Minimum cosine similarity for a section to
        be offered under ``fetch_on_demand``.
    :param embeddings_threads: Cap on onnxruntime's intra/inter-op thread
        count for embedding inference (``None`` = library default, which
        uses every visible core). Bounds how much CPU a single embed burst
        — especially the startup catalog warmup — can take from the
        host.
    :param embeddings_warmup_niceness: POSIX niceness delta applied (via
        ``os.nice``, Linux-only, best-effort) to the dedicated background
        thread that warms the embedding model at startup, so it yields CPU
        to request-handling threads under contention.
    :param llm_provider: Optional LLM backend that reranks the kits
        ``resolve_kits`` retrieved: ``"openai"`` (OpenAI-compatible endpoint) or
        ``"anthropic"``. Unset disables the LLM layer entirely.
    :param llm_base_url: Base URL for the OpenAI-compatible endpoint
        (covers Ollama/vLLM/llama.cpp and cloud providers).
    :param llm_model: Model id passed to the configured LLM backend.
    :param llm_api_key: API key/token for the configured LLM backend.
    :param llm_timeout_seconds: Per-request timeout for LLM calls; on
        timeout the resolver keeps the retrieval order.
    :param selection_candidates: Number of retrieved kits passed to the LLM
        rerank (``QM_SELECTION_CANDIDATES``); at least the call's ``limit``.
        ``resolve_kits`` selects kits by their descriptions (keyword search
        plus embeddings, reranked by the LLM when one is configured; see
        :mod:`app.retrieval`). Read per request.
    :param selection_min_score: Cosine similarity to the task that the best
        kit must reach (``QM_SELECTION_MIN_SCORE``). Below it the kits are
        listed with ``low`` confidence and none is inlined. The default suits
        the default ``embeddings_model``; ``0`` turns the check off.
    :param domain_min_score: Cosine similarity between a caller's context
        and a catalog domain's description that a matched domain reaches
        (``QM_DOMAIN_MIN_SCORE``; see :class:`app.domains.MatchRule`): a
        context below it for every domain matches none. The value belongs
        to the embedding model and the domain descriptions; the default
        suits the default ``embeddings_model``. Without embeddings, the
        domain that shares the most keywords with the context matches.
    :param domain_max_gap: How far below the best domain's cosine
        similarity another domain may lie and still match
        (``QM_DOMAIN_MAX_GAP``): a context matches the domain it fits best,
        and others only when it fits them about as well. ``0`` matches the
        best domain only.
    :param domain_boost_weight: Weight of the ranked list of the kits that
        fit a matched context (tagged with a matched domain, or untagged),
        relative to the task's keyword and embedding rankings together
        (``QM_DOMAIN_BOOST_WEIGHT``; see :mod:`app.retrieval`). The default
        lets such a kit pass kits made for other domains only when they fit
        the task about as well (see
        ``tests/fixtures/eval/CONTEXT-RESULTS.md``); ``0`` turns the boost
        off (the rerank still sees the context).
    :param elicitation_enabled: When true (default), ``resolve_kits`` may ask
        the user (via MCP elicitation) to clarify an empty task or one no kit
        matched, if the call is interactive (its ``interactive`` argument, true
        by default) and the client can be asked. Only session-based
        (handshake-era) connections that advertise elicitation can be;
        requests on the sessionless 2026-07-28 protocol never are. Set false
        for a non-interactive deployment (unattended agents): no call is ever
        asked anything, whatever its ``interactive`` argument. Either way the
        response reports open questions in ``needs_clarification``.
    :param resolve_dedup_enabled: When true (default), ``resolve_kits`` avoids
        re-inlining ``always_load`` sections already delivered earlier in the
        same MCP session (see ``app/session_ledger.py``), listing them under
        each kit's ``already_delivered`` instead. Reduces context-window
        occupancy on repeat resolves. Requests on the sessionless 2026-07-28
        protocol belong to no session and always inline in full. Set false to
        always inline in full.
    :param resolve_dedup_ttl_seconds: How long a session's delivery record is
        retained before expiry; approximates a conversation lifetime.
    :param resolve_dedup_max_sessions: Upper bound on tracked sessions in the
        in-memory ledger; least-recently-used sessions are evicted past it.
    :param metrics_prometheus_enabled: When true, mount a ``GET /metrics``
        Prometheus pull endpoint (requires the ``telemetry`` extra). OTLP
        push is configured separately via the standard ``OTEL_*`` env vars
        and needs no Quartermaster toggle. Default false.
    :param metrics_allow_anonymous: When false (default), the ``/metrics``
        endpoint requires app-token HTTP Basic auth (the same token used for
        ``/dav``; Prometheus supports this via ``basic_auth``). Set true only
        when ``/metrics`` is isolated at the network layer (internal
        interface, firewall, or reverse-proxy auth).
    :param metrics_section_level: When true, emit per-section fetch metrics
        (``qm.section.fetches``). Off by default to bound metric
        cardinality on large catalogs.
    :param metrics_local_enabled: When true (default), record usage events into
        a local SQLite store that feeds the in-app Metrics dashboard. This is
        independent of OpenTelemetry, so the dashboard works even when OTLP is
        broken or unconfigured. Set false to disable local recording entirely.
    :param metrics_local_db_path: Path to the local metrics SQLite database.
        Defaults to a dev-only path under ``server/var/``; set to a writable
        data-volume path in production (e.g. ``/data/metrics.db``) so the
        rolling window survives container restarts.
    :param metrics_local_retention_days: How many days of usage events the local
        store keeps before pruning (default 30). Long-term history is delegated
        to OpenTelemetry; this store is a short, capped complement.
    :param prompts_root: Path to a single-root prompts catalog directory
        (``QM_PROMPTS_ROOT``). Mirrors ``kits_root`` but for the separate
        prompts catalog. Superseded by ``prompt_layers_file`` when both are
        set. Unlike kits, **no prompt root is required** — a deployment with
        neither ``prompts_root`` nor ``prompt_layers_file`` configured is a
        legitimate steady state: the user's personal private-overlay prompts
        still work with zero operator configuration.
    :param prompt_layers_file: Path to a TOML file listing named prompt
        layers (``QM_PROMPT_LAYERS_FILE``), in the same ``[[layer]]`` shape
        as ``kit_layers_file``. If set, ``prompts_root`` is ignored. When
        set, at least one layer must be writable (same rule as kits); this
        requirement does not apply when ``prompt_layers_file`` is unset.
    :param mcp_instructions_file: Path to a Markdown file
        (``QM_MCP_INSTRUCTIONS_FILE``) whose content replaces the bundled MCP
        ``instructions`` string. Read once at startup and served verbatim as
        the whole string: the bundled closing sentences (including the hint
        about the gap-request tools) are **not** appended, so the file owns
        everything agents are told. Unset (default) keeps the bundled text.
        A missing, unreadable, non-UTF-8 or empty file stops startup
        (:func:`app.main.build_mcp_instructions`).
    :param unpinned_policy: How a multi-version kit that no pin covers is
        served (``QM_UNPINNED_POLICY``): its ``latest`` (default) or
        ``earliest`` major. A matching pin profile can override it.
    :param pin_profiles_file: Optional TOML file of server-side pin profiles
        (``QM_PIN_PROFILES_FILE``), matched by a claim of the caller's
        token (:func:`load_pin_profiles_from_toml`). Parsed at startup; a
        missing or malformed file stops startup.
    :param context_profiles_file: Optional TOML file of default caller
        contexts (``QM_CONTEXT_PROFILES_FILE``), matched by a claim of the
        caller's token (:func:`load_context_profiles_from_toml`). Parsed at
        startup; a missing or malformed file stops startup.
    :param known_tools_file: Optional plain text file listing the tool IDs
        the deployment knows (``QM_KNOWN_TOOLS_FILE``), one per line, ``#``
        comments allowed. When set, a kit whose ``requires_tools`` names
        an ID not listed gets a catalog warning (the kit stays usable).
        Unset (default) disables the check. A missing or unreadable file
        stops startup.
    :param skills_listing: Which kit skills ``skills/list`` (and
        ``resources/list``) advertise (``QM_SKILLS_LISTING``): ``none``
        (default) lists nothing, ``all`` lists every major of every kit the
        caller can see. ``skills/get`` and ``resources/read`` serve every
        visible kit major either way. Read per request.
    :param private_prompts_root: Owner-scoped root for private prompts (never
        the shared catalog), mirroring ``private_kits_root``. In production,
        point this at a writable data volume.
    """

    # All environment variables are prefixed with the application name
    # (``QM_``) per the module-fastapi kit, e.g. ``QM_OIDC_ISSUER``. The few
    # values read at import/bootstrap time outside this class (LOG_CONFIG,
    # KITS_ROOT for the /dav mount, etc.) use the same ``QM_`` prefix
    # explicitly.
    model_config = SettingsConfigDict(
        env_prefix="QM_",
        case_sensitive=False,
        env_file=".env",
        env_file_encoding="utf-8",
    )

    # The issuer and audience are required for the normal (authenticated)
    # deployment, but optional when auth is disabled (``auth_disabled`` below).
    # The ``_validate_auth_config`` model validator enforces them only when
    # auth is on, so a trusted no-auth deployment needs no IdP at all.
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_user_id_claim: str = Field(default="sub", min_length=1)
    tls_ca_bundle: Path | None = None
    tls_insecure_skip_verify: bool = False
    kits_root: Path | None = None
    kit_layers_file: Path | None = None
    resource_base_url: str
    webui_oidc_client_id: str = "quartermaster-webui"
    mcp_client_id: str | None = None
    client_registry_path: Path = _CLIENT_REGISTRY_DEFAULT
    app_tokens_path: Path = _APP_TOKENS_DEFAULT
    app_token_max_absence_days: int = Field(default=30, ge=1)
    # Authorization: which token claims list roles, and which roles matter
    # (see app.roles and app.authz).
    role_claims: Annotated[list[str], NoDecode] = Field(
        default=[
            "realm_access.roles",
            "resource_access.{audience}.roles",
            "roles",
        ],
        min_length=1,
    )
    editor_role: str = Field(default="ai-skill-editor", min_length=1)
    admin_role: str = Field(default="ai-skill-admin", min_length=1)
    # Owner-only private kits live under a per-owner subtree of this root
    # (never the public catalog), so a missed enumeration path cannot leak
    # them. In production, point this at a writable data volume.
    private_kits_root: Path = _PRIVATE_KITS_DEFAULT
    # Prompts catalog (separate from kits): a personal/team library of
    # reusable agent instructions, exposed as native MCP prompts. Unlike
    # kits, no root is required — see effective_prompt_layers.
    prompts_root: Path | None = None
    prompt_layers_file: Path | None = None
    private_prompts_root: Path = _PRIVATE_PROMPTS_DEFAULT
    dav_require_tls: bool = True
    webui_dist: Path = _WEBUI_DIST_DEFAULT
    docs_dist: Path = _DOCS_DIST_DEFAULT
    # Fully auth-less mode for trusted environments. When true, ALL
    # authentication and authorization are turned off: the JWT middleware and
    # the User-Agent gate are not installed, every caller is treated as a
    # single synthetic local operator, and the OIDC well-known routes are not
    # served. The OIDC config becomes optional (see the validator). Defaults
    # off; the app logs a loud warning at startup when it is on. **For trusted
    # environments only — never enable in production.**
    auth_disabled: bool = False
    # Dev-only auth bypass (module-dev-auth-bypass). Both default off; never
    # set in production. dev_shared_secret has NO default — an unset secret
    # is what makes HS256 rejection the safe default.
    dev_auth_enabled: bool = False
    dev_shared_secret: str | None = None
    dev_roles: Annotated[list[str] | None, NoDecode] = None
    oauth_scopes: Annotated[list[str], NoDecode] = [
        "openid",
        "profile",
        "email",
    ]
    copilot_auth_enabled: bool = False
    copilot_auth_timeout_seconds: float = 3.0
    copilot_auth_scope: str | None = None
    github_owner: str | None = None
    github_repo: str | None = None
    github_token: str | None = None
    github_default_assignee: str | None = None
    issue_backend: str | None = None
    gitlab_base_url: str = "https://gitlab.com"
    gitlab_project_id: str | None = None
    gitlab_token: str | None = None
    gitlab_default_assignee_id: int | None = None
    # Kit selection for ``resolve_kits``. Embeddings are on by default; without
    # the dependency/model, selection runs on keyword search alone (so a slim
    # deployment can set ``QM_EMBEDDINGS_ENABLED=false``). The LLM rerank is
    # off unless ``llm_provider`` and its required fields are set.
    embeddings_enabled: bool = True
    embeddings_model: str = "BAAI/bge-small-en-v1.5"
    embeddings_cache_dir: Path = _EMBEDDINGS_CACHE_DEFAULT
    embeddings_min_score: float = 0.30
    embeddings_threads: int | None = 2
    embeddings_warmup_niceness: int = 10
    llm_provider: str | None = None  # "openai" | "anthropic"
    llm_base_url: str | None = None  # OpenAI-compatible base URL
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_timeout_seconds: float = 8.0
    # Kit selection for ``resolve_kits``: hybrid retrieval over kit
    # descriptions (app/retrieval.py). Read per request.
    selection_candidates: int = Field(default=25, ge=1, le=100)
    selection_min_score: float = 0.55
    # Caller context: domains matched against it boost their kits.
    domain_min_score: float = 0.58
    domain_max_gap: float = Field(default=0.05, ge=0.0)
    domain_boost_weight: float = Field(default=0.05, ge=0.0)
    # MCP elicitation for the one-shot ``resolve_kits`` tool: the deployment
    # switch for asking the user to clarify empty or unmatched tasks. Off,
    # or when the client cannot be asked, open questions are returned as
    # ``needs_clarification`` instead. Read per call.
    elicitation_enabled: bool = True
    # Session-scoped resolve dedup: on repeat ``resolve_kits`` within one MCP
    # session (~ one conversation / context window), suppress re-inlining
    # ``always_load`` sections already delivered this session. In-memory,
    # disposable, self-healing (see app/session_ledger.py).
    resolve_dedup_enabled: bool = True
    resolve_dedup_ttl_seconds: int = 3600
    resolve_dedup_max_sessions: int = 2048
    # Observability (OpenTelemetry metrics + traces). OTLP push is driven by
    # the standard OTEL_* env vars read by the SDK directly; only the
    # Prometheus pull endpoint and its auth posture are Quartermaster toggles.
    metrics_prometheus_enabled: bool = False
    metrics_allow_anonymous: bool = False
    metrics_section_level: bool = False
    # Always-on local metrics store (independent of OTEL) feeding the in-app
    # Metrics dashboard. Short rolling window; long-term history is OTEL's job.
    metrics_local_enabled: bool = True
    metrics_local_db_path: Path = _METRICS_LOCAL_DB_DEFAULT
    metrics_local_retention_days: int = 30
    # Kit version pinning (see app/kits.py resolve_effective_version). Callers
    # pass their pins on each call; the server adds optional pin profiles, the
    # policy for unpinned kits, an operator version policy and telemetry.
    version_telemetry_enabled: bool = True
    unpinned_policy: UnpinnedPolicy = "latest"
    pin_profiles_file: Path | None = None
    _pin_profiles: list[PinProfile] = PrivateAttr(default_factory=list)
    context_profiles_file: Path | None = None
    _context_profiles: list[ContextProfile] = PrivateAttr(default_factory=list)
    # Optional per-kit min_version/deprecated policy.
    version_policy_file: Path | None = None
    _version_policy: dict[str, dict[str, Any]] | None = PrivateAttr(
        default=None
    )

    # Optional allow-list of tool IDs a kit's ``requires_tools`` may name.
    known_tools_file: Path | None = None
    _known_tools: frozenset[str] | None = PrivateAttr(default=None)

    # Kits as MCP skills (SEP-2640): what skills/list advertises. Reading a
    # skill never depends on it. Read per request.
    skills_listing: SkillsListing = "none"

    # Optional operator-supplied replacement for the bundled MCP instructions.
    mcp_instructions_file: Path | None = None

    # Layers parsed from ``kit_layers_file`` once, at validation time, so the
    # file is read a single time and ``effective_layers`` stays cheap.
    _file_layers: list[KitLayerConfig] | None = PrivateAttr(default=None)
    # Same caching, for the separate prompts catalog's ``prompt_layers_file``.
    _prompt_file_layers: list[KitLayerConfig] | None = PrivateAttr(default=None)

    @field_validator(
        "tls_ca_bundle",
        "kits_root",
        "kit_layers_file",
        "prompts_root",
        "prompt_layers_file",
        "pin_profiles_file",
        "context_profiles_file",
        "version_policy_file",
        "known_tools_file",
        "mcp_instructions_file",
        mode="before",
    )
    @classmethod
    def _blank_path_is_unset(cls, value: object) -> object:
        """
        Treat an empty value (``QM_X_FILE=`` in ``.env``) as unset.

        Without this, ``Path("")`` is the current directory, which a reader
        then tries to open as a file.
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("role_claims", "dev_roles", mode="before")
    @classmethod
    def _split_comma_separated(cls, value: object) -> object:
        """Accept a comma-separated list in addition to a JSON array."""
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                # NoDecode skips pydantic's own JSON pass, so parse it here.
                return json.loads(stripped)
            return [s.strip() for s in stripped.split(",") if s.strip()]
        return value

    @field_validator("role_claims")
    @classmethod
    def _check_claim_paths(cls, value: list[str]) -> list[str]:
        """Refuse a malformed claim path at startup."""
        for path in value:
            parse_claim_path(path, audience="audience")
        return value

    @field_validator("oauth_scopes", mode="before")
    @classmethod
    def _split_oauth_scopes(cls, value: object) -> object:
        """Accept space-separated ``QM_OAUTH_SCOPES`` besides a JSON array."""
        if isinstance(value, str):
            if value.lstrip().startswith("["):
                return json.loads(value)
            return value.split()
        return value

    @model_validator(mode="before")
    @classmethod
    def _reject_replaced_settings(cls, data: dict[str, Any]) -> dict[str, Any]:
        """Name the new setting for a replaced one that is still set.

        *data* holds unknown settings of a ``.env`` file only, so the
        environment is checked too.
        """
        names = {name.lower() for name in (*data, *os.environ)}
        for old, new in _REPLACED_SETTINGS.items():
            if old.lower() in names:
                raise ValueError(f"{old} was replaced by {new}.")
        return data

    @model_validator(mode="after")
    def _validate_auth_config(self) -> Settings:
        """Require the provider's issuer and an audience unless auth is off."""
        if not self.auth_disabled and not (
            self.oidc_issuer and self.oidc_audience
        ):
            raise ValueError(
                "QM_OIDC_ISSUER and QM_OIDC_AUDIENCE are required (they "
                "replace QM_KEYCLOAK_URL, QM_KEYCLOAK_REALM and "
                "QM_KEYCLOAK_AUDIENCE), unless QM_AUTH_DISABLED=true "
                "(auth-less mode for trusted environments only)."
            )
        return self

    @model_validator(mode="after")
    def _validate_kit_config(self) -> Settings:
        """Ensure a kit root is configured with a writable layer."""
        if self.kit_layers_file is not None:
            self._file_layers = load_layers_from_toml(self.kit_layers_file)

        if self.kits_root is None and self._file_layers is None:
            raise ValueError(
                "No kit catalog configured. Set either QM_KIT_LAYERS_FILE "
                "(a TOML layers file) or QM_KITS_ROOT (a single catalog "
                "directory — a local checkout in dev, /data/kits in "
                "production)."
            )

        # kits_root maps to one always-writable default layer, so the writable
        # check only applies to a configured layers file.
        if self._file_layers is not None and all(
            layer.readonly for layer in self._file_layers
        ):
            raise ValueError(
                "At least one kit layer must be writable "
                "(not all layers can have readonly=true)."
            )
        return self

    @model_validator(mode="after")
    def _validate_prompt_config(self) -> Settings:
        """Validate the optional prompts-catalog layer configuration.

        Unlike kits, prompts remain valid with **zero** layers configured
        (no ``prompt_layers_file``, no ``prompts_root``) — the caller's
        private overlay alone is a legitimate steady state that needs no
        operator config. So this only parses/validates
        ``prompt_layers_file`` when it is actually set; there is no
        "at least one of prompts_root/prompt_layers_file" requirement.
        """
        if self.prompt_layers_file is not None:
            self._prompt_file_layers = load_layers_from_toml(
                self.prompt_layers_file, kits=False
            )
            if all(layer.readonly for layer in self._prompt_file_layers):
                raise ValueError(
                    "At least one prompt layer must be writable "
                    "(not all layers can have readonly=true)."
                )
        return self

    @model_validator(mode="after")
    def _load_pin_profiles(self) -> Settings:
        """Parse ``pin_profiles_file`` once, so a broken file stops startup."""
        if self.pin_profiles_file is not None:
            self._pin_profiles = load_pin_profiles_from_toml(
                Path(self.pin_profiles_file)
            )
        return self

    @model_validator(mode="after")
    def _load_context_profiles(self) -> Settings:
        """Parse ``context_profiles_file`` once; a broken file stops startup."""
        if self.context_profiles_file is not None:
            self._context_profiles = load_context_profiles_from_toml(
                Path(self.context_profiles_file)
            )
        return self

    @model_validator(mode="after")
    def _load_known_tools(self) -> Settings:
        """Parse ``known_tools_file`` once, so a broken file stops startup."""
        if self.known_tools_file is not None:
            self._known_tools = load_known_tools(Path(self.known_tools_file))
        return self

    @property
    def known_tools(self) -> frozenset[str] | None:
        """
        Return the tool IDs the deployment knows.

        :returns: The listed IDs, or ``None`` when no file is configured
            (no check).
        """
        return self._known_tools

    @property
    def pin_profiles(self) -> list[PinProfile]:
        """
        Return the server-side pin profiles, in priority order.

        :returns: The parsed profiles, or ``[]`` when none are configured.
        """
        return self._pin_profiles

    @property
    def context_profiles(self) -> list[ContextProfile]:
        """
        Return the default-context profiles, in priority order.

        :returns: The parsed profiles, or ``[]`` when none are configured.
        """
        return self._context_profiles

    @property
    def effective_layers(self) -> list[KitLayerConfig]:
        """
        Return the ordered list of kit layers (base → overlay, last =
        highest priority).

        Precedence: layers from ``kit_layers_file`` (TOML) win; failing that,
        ``kits_root`` is wrapped in a single ``"default"`` layer for
        single-root deployments.

        :returns: Non-empty list of :class:`KitLayerConfig`, lowest
            priority first.
        """
        if self._file_layers is not None:
            return self._file_layers
        # kits_root is guaranteed non-None here by the model validator
        return [KitLayerConfig(name="default", path=self.kits_root)]  # type: ignore[arg-type]

    @property
    def all_roles(self) -> frozenset[str]:
        """
        Return every role this deployment gives a meaning to.

        The local operator of an auth-less server holds them all, as do dev
        tokens by default.

        :returns: The editor and admin role and the roles of all teams.
        """
        teams = {layer.role for layer in self.effective_layers if layer.role}
        return frozenset({self.editor_role, self.admin_role, *teams})

    @property
    def effective_prompt_layers(self) -> list[KitLayerConfig]:
        """
        Return the ordered list of prompt layers (base → overlay), or ``[]``.

        Mirrors :attr:`effective_layers`'s precedence (``prompt_layers_file``
        wins, else ``prompts_root`` is wrapped in a single ``"default"``
        layer) but, unlike kits, returns an **empty list** rather than
        raising when neither is configured — a deployment served purely by
        each caller's private overlay is a valid steady state.

        :returns: Possibly-empty list of :class:`KitLayerConfig`, lowest
            priority first.
        """
        if self._prompt_file_layers is not None:
            return self._prompt_file_layers
        if self.prompts_root is not None:
            return [KitLayerConfig(name="default", path=self.prompts_root)]
        return []

    def version_policy(self) -> dict[str, dict[str, Any]]:
        """
        Return the parsed per-kit version policy (cached), or ``{}``.

        Read once from ``version_policy_file`` on first access; a missing
        file yields an empty policy (no constraints).
        """
        if self._version_policy is None:
            if self.version_policy_file is not None:
                self._version_policy = load_version_policy_from_toml(
                    Path(self.version_policy_file)
                )
            else:
                self._version_policy = {}
        return self._version_policy

    @computed_field  # type: ignore[prop-decorator]
    @property
    def server_origin(self) -> str:
        """
        Scheme + host extracted from ``resource_base_url``.

        Well-known endpoints are always served at the server root,
        regardless of any path prefix in ``resource_base_url``.

        :returns: Origin URL string, e.g. ``https://example.com``.
        """
        parsed = urlparse(self.resource_base_url)
        return f"{parsed.scheme}://{parsed.netloc}"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def oauth_metadata_url(self) -> str:
        """
        URL of the OAuth Protected Resource Metadata document (RFC 9728).

        Advertised in ``WWW-Authenticate`` response headers so that
        OAuth-aware clients can discover the authorization server
        automatically.  Always served at the server root regardless of
        any path in ``resource_base_url``.

        :returns: Full URL to ``/.well-known/oauth-protected-resource``.
        """
        return f"{self.server_origin}/.well-known/oauth-protected-resource"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Return the cached application Settings singleton.

    :returns: Fully validated Settings instance.
    """
    return Settings()  # type: ignore  # fields loaded from env vars at runtime
