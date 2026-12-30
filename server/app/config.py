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
    SecretStr,
    StringConstraints,
    ValidationError,
    computed_field,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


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


class PinProfile(BaseModel):
    """
    Server-side kit pins and unpinned policy for one class of callers.

    :param name: Unique profile name, used in error messages and logs.
    :param match: The claim a caller must carry for the profile to apply.
    :param unpinned: How kits without a pin are served for these callers.
        ``None`` keeps the deployment default (``QM_UNPINNED_POLICY``).
    :param pins: Per-kit major pins, ``{kit_name: "v<N>"}``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    match: PinProfileMatch
    unpinned: UnpinnedPolicy | None = None
    pins: dict[str, MajorVersion] = Field(default_factory=dict)

    def matches(self, claims: Mapping[str, Any]) -> bool:
        """
        Return whether a caller with *claims* falls under this profile.

        :param claims: The caller's validated token claims.
        :returns: True when the configured claim has the configured value.
        """
        actual = claims.get(self.match.claim)
        if isinstance(actual, list):
            return self.match.value in actual
        return bool(actual == self.match.value)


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
    if not file_path.exists():
        raise ValueError(
            f"QM_PIN_PROFILES_FILE points at a missing file: {file_path}"
        )
    try:
        raw = tomllib.loads(file_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(
            f"Pin profiles file {file_path} is not valid TOML: {exc}"
        ) from exc

    unknown = set(raw) - {"profiles"}
    if unknown:
        raise ValueError(
            f"Pin profiles file {file_path}: unknown top-level keys "
            f"{sorted(unknown)}; only [[profiles]] is allowed"
        )
    entries = raw.get("profiles", [])
    if not isinstance(entries, list):
        raise ValueError(
            f"Pin profiles file {file_path}: 'profiles' must be an array "
            f"of tables ([[profiles]])"
        )

    profiles: list[PinProfile] = []
    for pos, entry in enumerate(entries):
        try:
            profile = PinProfile.model_validate(entry)
        except ValidationError as exc:
            raise ValueError(
                f"Pin profiles file {file_path}: [[profiles]] #{pos} is "
                f"invalid: {exc}"
            ) from exc
        if any(p.name == profile.name for p in profiles):
            raise ValueError(
                f"Pin profiles file {file_path}: duplicate profile name "
                f"{profile.name!r}"
            )
        profiles.append(profile)
    return profiles


# Server package root (server/), used for dev-only default data paths.
_SERVER_ROOT = Path(__file__).resolve().parents[1]
_CLIENT_REGISTRY_DEFAULT = _SERVER_ROOT / "var" / "client_registry.json"
_DATABASE_DEFAULT = _SERVER_ROOT / "var" / "quartermaster.db"
# Built web-UI assets. Empty/missing → the SPA is simply not served (the
# API and MCP still work); the Docker image points this at the built dist.
_WEBUI_DIST_DEFAULT = _SERVER_ROOT / "webui_dist"
# Rendered Sphinx documentation. Empty/missing → the /docs site is simply not
# served (the API and MCP still work); the Docker image points this at the
# built HTML produced by the docs stage.
_DOCS_DIST_DEFAULT = _SERVER_ROOT / "docs_dist"
_EMBEDDINGS_CACHE_DEFAULT = _SERVER_ROOT / "var" / "embeddings"
_METRICS_LOCAL_DB_DEFAULT = _SERVER_ROOT / "var" / "metrics.db"

_SPACES = "the sources of a space"
_OWN_SPACE = "a space of the person"
_APP_TOKENS = "app tokens"
_CA_CERTS = "QM_EXTRA_CA_CERTS"
_DEVELOPMENT = "the identity provider for development in deploy/dev"

# Settings of older releases, and what to use instead (None: nothing). They
# stop the startup, so that nobody relies on one without an effect.
_REMOVED_SETTINGS = {
    "QM_KEYCLOAK_URL": "QM_OIDC_ISSUER",
    "QM_KEYCLOAK_REALM": "QM_OIDC_ISSUER",
    "QM_KEYCLOAK_AUDIENCE": "QM_OIDC_AUDIENCE",
    "QM_WEBUI_KEYCLOAK_CLIENT_ID": "QM_OIDC_CLIENT_ID",
    "QM_WEBUI_OIDC_CLIENT_ID": "QM_OIDC_CLIENT_ID",
    "QM_TLS_CA_BUNDLE": _CA_CERTS,
    "QM_TLS_INSECURE_SKIP_VERIFY": _CA_CERTS,
    "QM_INITIAL_EDITORS": "QM_ADMIN_ROLE",
    "QM_ROLE_STORE_PATH": "QM_ROLE_CLAIMS",
    "QM_EDITOR_ROLE": None,
    "QM_KIT_LAYERS_FILE": _SPACES,
    "QM_PROMPTS_ROOT": _SPACES,
    "QM_PROMPT_LAYERS_FILE": _SPACES,
    "QM_PRIVATE_KITS_ROOT": _OWN_SPACE,
    "QM_PRIVATE_PROMPTS_ROOT": _OWN_SPACE,
    "QM_APP_TOKENS_PATH": "QM_DATABASE_PATH",
    "QM_COPILOT_AUTH_ENABLED": _APP_TOKENS,
    "QM_COPILOT_AUTH_TIMEOUT_SECONDS": _APP_TOKENS,
    "QM_COPILOT_AUTH_SCOPE": _APP_TOKENS,
    "QM_DAV_REQUIRE_TLS": None,
    "QM_METRICS_SECTION_LEVEL": None,
    "QM_DEV_AUTH_ENABLED": _DEVELOPMENT,
    "QM_DEV_SHARED_SECRET": _DEVELOPMENT,
    "QM_DEV_ROLES": _DEVELOPMENT,
}


class Settings(BaseSettings):
    """
    Runtime configuration for the Quartermaster MCP server.

    All values are read from environment variables (case-insensitive).
    Required variables must be present; optional variables fall back to
    the declared default.

    :param auth_disabled: When true, run without any sign-in, for trusted
        environments (``QM_AUTH_DISABLED``): whoever reaches the server is one
        and the same user with all rights, the User-Agent gate is off, and the
        OAuth discovery documents are not served. The server then answers only
        under ``localhost`` and the host name in ``resource_base_url``. No
        identity provider is needed. **Never enable in production.** Logs a
        loud startup warning when on.
    :param oidc_issuer: Issuer URL of the OpenID Connect provider
        (``QM_OIDC_ISSUER``), exactly as its discovery document and the
        ``iss`` claim of its tokens state it. The endpoints and signing keys
        are discovered from it. This and the next three settings are required
        to start the server, unless ``auth_disabled`` is true
        (:mod:`app.sign_in`).
    :param oidc_audience: Value the ``aud`` claim of an access token must
        contain (``QM_OIDC_AUDIENCE``), so that tokens issued for other
        applications are rejected.
    :param oidc_client_id: Client id of this server at the provider
        (``QM_OIDC_CLIENT_ID``), with which it signs in the users of the web
        UI.
    :param oidc_client_secret: Secret of that client
        (``QM_OIDC_CLIENT_SECRET``). Never logged or served.
    :param oidc_scope: Whitespace-separated scopes the server requests when it
        signs in a user of the web UI (``QM_OIDC_SCOPE``). ``offline_access``
        asks for a refresh token; without one a session ends with its first
        access token.
    :param oidc_user_id_claim: Token claim that identifies a user for good
        (``QM_OIDC_USER_ID_CLAIM``, default ``sub``). Users are recognised by
        its value, so changing it on a running deployment makes everybody a
        new user.
    :param role_claims: Where an access token lists the caller's roles
        (``QM_ROLE_CLAIMS``), as claim paths whose values are merged. A path
        lists the keys down to the claim, separated by dots; a dot that
        belongs to a key is written ``\\.``. ``{audience}`` stands for
        ``oidc_audience`` and never splits a key. A claim holds a list of role
        names or a single one. The default covers Keycloak (realm roles, and
        roles of this server's own client) and Entra ID (``roles``). Give a
        comma-separated list or a JSON array.
    :param admin_role: Role that lets a person manage shared runners, link
        roles to spaces and manage everybody's app tokens (``QM_ADMIN_ROLE``,
        default ``ai-skill-admin``). It shows no kits by itself.
    :param sign_in_roles: Roles that may sign in (``QM_SIGN_IN_ROLES``,
        comma-separated); ``admin_role`` always may. Without any, everybody
        may who gets a token for this server.
    :param space_creator_roles: Roles that may create spaces
        (``QM_SPACE_CREATOR_ROLES``, comma-separated). Without any, everybody
        who is signed in may.
    :param spaces_per_person: How many spaces somebody who is no admin can
        create (``QM_SPACES_PER_PERSON``, default 10).
    :param built_in_runner: Whether the server starts a runner of its own,
        which reads the sources of the spaces that accept shared runners
        (``QM_BUILT_IN_RUNNER``, default on).
    :param runner_config: Configuration file of that runner, for folders,
        access tokens and the hosts it may read from (``QM_RUNNER_CONFIG``).
    :param kits_root: Folder with kits for everybody who can sign in
        (``QM_KITS_ROOT``). The server creates a space for it
        (:mod:`app.spaces.default_space`).
    :param serve_port: Port on which this server listens (``QM_SERVE_PORT``),
        where the built-in runner asks for work. It does not change the port.
    :param encryption_key: Key that encrypts the secrets in the database, such
        as the provider's tokens of a browser session
        (``QM_ENCRYPTION_KEY``): 32 bytes in url-safe Base64. Required to
        start the server.
    :param database_path: The SQLite database of the application
        (``QM_DATABASE_PATH``; :mod:`app.database`). Defaults to a dev-only
        path under ``server/var/``; the Docker image sets
        ``/data/quartermaster.db``.
    :param session_idle_minutes: A browser session ends after this many
        minutes without a request (``QM_SESSION_IDLE_MINUTES``).
    :param session_max_hours: A browser session ends this many hours after the
        sign-in, however active it is (``QM_SESSION_MAX_HOURS``).
    :param extra_ca_certs: PEM files, and folders with ``*.pem`` and ``*.crt``
        files, whose certificate authorities the server trusts besides the
        usual ones when it calls the identity provider or reads a source
        (``QM_EXTRA_CA_CERTS``, comma-separated).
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
    :param app_token_max_absence_days: Days without a sign-in after which a
        user's app tokens are rejected (``QM_APP_TOKEN_MAX_ABSENCE_DAYS``,
        default 30). The next sign-in reactivates them.
    :param resource_base_url: Public origin (scheme + host, no path) of
        this server, e.g. ``https://instructions.example.com``.  Used
        to construct the OAuth metadata URLs and ``WWW-Authenticate``
        headers that enable OAuth-aware clients to discover the identity
        provider automatically.  Must not include a trailing slash or path.
    :param oauth_scopes: Whitespace-separated list of OAuth scopes that the
        well-known documents tell MCP clients to request.  Some providers
        only issue a token for this server when one of its own scopes is
        requested (Entra ID: ``api://<client id>/<scope>``).  Defaults to
        ``openid profile email``.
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
    :param domain_min_score: When a caller's context fits a catalog domain
        (``QM_DOMAIN_MIN_SCORE``; see :mod:`app.domain_matching`): how much
        closer the context must be to the domain's description than to the
        closest of a fixed list of everyday fields, as a difference of
        cosine similarities. A kit made only for domains the context does not
        fit is left out. Lower values leave out less. The default suits the
        default ``embeddings_model``. Without embeddings nothing is left out.
    :param domain_max_gap: How far below the closest domain's cosine
        similarity another domain may lie and still fit clearly
        (``QM_DOMAIN_MAX_GAP``). One further away stays for the agent to
        judge from *domain_sure_score* on, and is left out below it.
    :param domain_sure_score: The score, on the scale of *domain_min_score*,
        from which a domain fits clearly (``QM_DOMAIN_SURE_SCORE``). Kits of
        domains that fit less are listed for the agent to judge and not
        inlined. A value not above *domain_min_score* turns this off.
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
        same conversation (see ``app/conversation.py``), listing them under
        each kit's ``already_delivered`` instead. Reduces context-window
        occupancy on repeat resolves. Set false to always inline in full;
        responses then carry no ``session_id`` and the metrics cannot tell
        whether agents open the kits they are offered.
    :param resolve_dedup_ttl_seconds: How long a conversation is remembered
        after its last call.
    :param resolve_dedup_max_sessions: Upper bound on tracked sessions in the
        in-memory ledger; least-recently-used sessions are evicted past it.
    :param metrics_prometheus_enabled: When true, mount a ``GET /metrics``
        Prometheus pull endpoint (requires the ``telemetry`` extra). OTLP
        push is configured separately via the standard ``OTEL_*`` env vars
        and needs no Quartermaster toggle. Default false.
    :param metrics_allow_anonymous: When false (default), the ``/metrics``
        endpoint requires an app token as the HTTP Basic password
        (Prometheus supports this via ``basic_auth``). Set true only
        when ``/metrics`` is isolated at the network layer (internal
        interface, firewall, or reverse-proxy auth).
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
    :param known_tools_file: Optional plain text file listing the tool IDs
        the deployment knows (``QM_KNOWN_TOOLS_FILE``), one per line, ``#``
        comments allowed. When set, a kit whose ``requires_tools`` names
        an ID not listed gets a catalog warning (the kit stays usable).
        Unset (default) disables the check. A missing or unreadable file
        stops startup.
    :param skills_listing: Which kit skills ``skills/list`` (and
        ``resources/list``) advertise (``QM_SKILLS_LISTING``): ``none``
        (default) lists no kit, ``all`` lists every major of every kit the
        caller can see. ``skills/get`` and ``resources/read`` serve every
        visible kit major either way. Read per request.
    """

    # All environment variables are prefixed with the application name
    # (``QM_``) per the module-fastapi kit, e.g. ``QM_OIDC_ISSUER``. The few
    # values read at import/bootstrap time outside this class (LOG_CONFIG
    # etc.) use the same ``QM_`` prefix
    # explicitly.
    model_config = SettingsConfigDict(
        env_prefix="QM_",
        case_sensitive=False,
        env_file=".env",
        env_file_encoding="utf-8",
        # Errors go to the log, and the input has the secrets.
        hide_input_in_errors=True,
    )

    # What the sign-in needs is optional here, so that offline commands work
    # without it; the server checks it when it starts (app.sign_in).
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: SecretStr = SecretStr("")
    oidc_scope: str = "openid profile email offline_access"
    oidc_user_id_claim: str = Field(default="sub", min_length=1)
    extra_ca_certs: Annotated[tuple[Path, ...], NoDecode] = ()
    encryption_key: SecretStr = SecretStr("")
    database_path: Path = _DATABASE_DEFAULT
    session_idle_minutes: int = Field(default=480, ge=1)
    session_max_hours: int = Field(default=24, ge=1)
    resource_base_url: str
    mcp_client_id: str | None = None
    client_registry_path: Path = _CLIENT_REGISTRY_DEFAULT
    app_token_max_absence_days: int = Field(default=30, ge=1)
    # Authorization: which token claims list roles, and which roles matter
    # (see app.sign_in and app.authz).
    role_claims: Annotated[list[str], NoDecode] = Field(
        default=[
            "realm_access.roles",
            "resource_access.{audience}.roles",
            "roles",
        ],
        min_length=1,
    )
    admin_role: str = Field(default="ai-skill-admin", min_length=1)
    sign_in_roles: Annotated[frozenset[str], NoDecode] = frozenset()
    space_creator_roles: Annotated[frozenset[str], NoDecode] = frozenset()
    spaces_per_person: int = Field(default=10, ge=1)
    # Runners read the sources of spaces (app/spaces/runners.py).
    built_in_runner: bool = True
    runner_config: Path | None = None
    kits_root: Path | None = None
    serve_port: int = Field(default=8000, ge=1, le=65535)
    webui_dist: Path = _WEBUI_DIST_DEFAULT
    docs_dist: Path = _DOCS_DIST_DEFAULT
    # No sign-in at all: whoever reaches the server is the same user with all
    # rights. **For trusted environments only — never enable in production.**
    auth_disabled: bool = False
    oauth_scopes: Annotated[list[str], NoDecode] = [
        "openid",
        "profile",
        "email",
    ]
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
    # Caller context: when it fits a domain (app/domain_matching.py).
    domain_min_score: float = -0.08
    domain_max_gap: float = Field(default=0.08, ge=0.0)
    domain_sure_score: float = 0.0
    # MCP elicitation for the one-shot ``resolve_kits`` tool: the deployment
    # switch for asking the user to clarify empty or unmatched tasks. Off,
    # or when the client cannot be asked, open questions are returned as
    # ``needs_clarification`` instead. Read per call.
    elicitation_enabled: bool = True
    # Resolve dedup: on repeat ``resolve_kits`` within one conversation (~ one
    # context window), suppress re-inlining ``always_load`` sections it
    # already got. In-memory,
    # disposable, self-healing (see app/session_ledger.py).
    resolve_dedup_enabled: bool = True
    resolve_dedup_ttl_seconds: int = 8 * 3600
    resolve_dedup_max_sessions: int = 2048
    # Observability (OpenTelemetry metrics + traces). OTLP push is driven by
    # the standard OTEL_* env vars read by the SDK directly; only the
    # Prometheus pull endpoint and its auth posture are Quartermaster toggles.
    metrics_prometheus_enabled: bool = False
    metrics_allow_anonymous: bool = False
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

    @field_validator(
        "pin_profiles_file",
        "version_policy_file",
        "known_tools_file",
        "mcp_instructions_file",
        "runner_config",
        "kits_root",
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

    @field_validator(
        "role_claims",
        "extra_ca_certs",
        "sign_in_roles",
        "space_creator_roles",
        mode="before",
    )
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
            names = [s.strip() for s in stripped.split(",") if s.strip()]
            if not names:
                # Without a role, a setting that limits something is off.
                raise ValueError("names nothing; remove it or fill it in")
            return names
        return value

    @field_validator("extra_ca_certs")
    @classmethod
    def _check_ca_certs_exist(cls, value: tuple[Path, ...]) -> tuple[Path, ...]:
        """Refuse a path that does not exist; the files are read later."""
        missing = [str(path) for path in value if not path.exists()]
        if missing:
            raise ValueError(f"does not exist: {', '.join(missing)}")
        return value

    @field_validator("kits_root")
    @classmethod
    def _check_kits_root(cls, value: Path | None) -> Path | None:
        """Refuse what is no folder, and return the absolute path."""
        if value is not None and not value.is_dir():
            raise ValueError(f"is not a folder: {value}")
        return value and value.absolute()

    @model_validator(mode="after")
    def _check_kits_root_is_read(self) -> Settings:
        """Refuse a folder that no runner would read."""
        if self.kits_root is not None and not self.built_in_runner:
            raise ValueError("QM_KITS_ROOT needs QM_BUILT_IN_RUNNER=true")
        return self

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
    def _reject_removed_settings(cls, data: dict[str, Any]) -> dict[str, Any]:
        """Name every setting of an older release that is still set.

        *data* holds unknown settings of a ``.env`` file only, so the
        environment is checked too.
        """
        names = {name.lower() for name in (*data, *os.environ)}
        found = [
            f"{old} (use {new})" if new else old
            for old, new in _REMOVED_SETTINGS.items()
            if old.lower() in names
        ]
        if found:
            raise ValueError(
                "Remove these settings, which no longer exist: "
                + ", ".join(found)
            )
        return data

    @model_validator(mode="after")
    def _load_pin_profiles(self) -> Settings:
        """Parse ``pin_profiles_file`` once, so a broken file stops startup."""
        if self.pin_profiles_file is not None:
            self._pin_profiles = load_pin_profiles_from_toml(
                Path(self.pin_profiles_file)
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
    def all_roles(self) -> frozenset[str]:
        """
        Return every role this deployment gives a meaning to.

        The user of a server without sign-in holds them all.

        :returns: The admin role and the roles that may create spaces.
        """
        return self.space_creator_roles | {self.admin_role}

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
