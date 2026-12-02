"""FastAPI + FastMCP application entry point.

Outer FastAPI application that:

- Exposes a public ``GET /health`` liveness probe.
- Exposes a public ``GET /.well-known/oauth-protected-resource``
  metadata document (RFC 9728) so that OAuth-aware clients such as
  VS Code can discover the Keycloak authorization server automatically.
- Mounts a FastMCP streamable-HTTP endpoint at ``/kits/mcp`` with V2
    discovery + content tools: ``list_kits``, ``list_available_traits``,
    ``list_prompts``, ``get_prompt``, ``select_kits``, ``resolve_kits``,
    ``explain_kit_candidate``, ``get_kit``, ``list_kit_versions``,
    and ``compare_kit_versions``.  The gap tools
    ``check_existing_gap_issue`` / ``request_clarification_or_addition``
    are registered only when a maintainer-notification backend (GitHub or
    GitLab) is configured.  The mount also ships
    server-level
    ``instructions`` (see :data:`MCP_INSTRUCTIONS`) describing the
    intended per-task trait-reflection workflow; clients receive it in
    the MCP ``initialize`` response.
- Applies :class:`~app.auth.JWTAuthMiddleware` to every request,
  protecting the ``/kits/mcp`` mount while leaving the public endpoints
  open.

Start the server from the ``server/`` directory:

.. code-block:: console

    uv run uvicorn app.main:app --reload
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

from app.logging_config import configure_logging

# Configure logging before importing modules that grab loggers, so import-time
# records are formatted. Operators control this via QM_LOG_CONFIG / QM_LOG_LEVEL
# (see app/logging_config.py) without rebuilding the image.
configure_logging()

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastmcp import Context, FastMCP
from pydantic import ValidationError

logger = logging.getLogger(__name__)

from app import health as health_probes
from app import telemetry
from app.auth import JWTAuthMiddleware, NoAuthMiddleware
from app.authz import EditorRequiredError, PrivateKitAccessError
from app.catalog.mcp_prompts_provider import PromptsCatalogProvider
from app.changelog import load_changelog_json
from app.clarification import (
    EMPTY_TASK_QUESTION,
    LOW_CONFIDENCE_QUESTION,
    is_low_confidence,
    needs_clarification,
)
from app.config import Settings, get_settings
from app.dav.webdav_app import mount_dav
from app.docs_site import mount_docs
from app.eval.jobs import EvalJobNotFoundError
from app.identity import current_sub
from app.kits import (
    KitConflictError,
    KitLayerNotFoundError,
    KitLayerReadonlyError,
    KitNotFoundError,
    KitSectionNotFoundError,
    KitValidationError,
    KitVersionNotFoundError,
    explain_kit_v2,
    list_all_kits,
    list_available_traits_v2,
    list_catalog_v2,
    read_kit,
    read_kit_outline,
    resolve_effective_version,
    search_catalog,
    select_kits_v2,
)
from app.kits import (
    compare_kit_versions as _compare_kit_versions,
)
from app.mcp_identity import MCPIdentityASGI
from app.mcp_logging import ToolCallAuditMiddleware
from app.mcp_protocol import client_supports_elicitation, mcp_session_id
from app.middleware import (
    RequestLoggingMiddleware,
    SecurityHeadersMiddleware,
    VersionHeaderMiddleware,
)
from app.notifications import (
    check_existing_kit_extension_issue as _check_existing_kit_extension_issue,
)
from app.notifications import gap_tools_enabled
from app.notifications import request_kit_extension as _request_kit_extension
from app.observability import local_store
from app.private_prompts import private_root_for
from app.prompt_catalog import (
    PromptConflictError,
    PromptLayerNotFoundError,
    PromptLayerReadonlyError,
    PromptNotFoundError,
    PromptValidationError,
)
from app.prompt_catalog import list_all_prompts as list_all_catalog_prompts
from app.prompt_catalog import read_prompt as read_catalog_prompt
from app.prompts import get_canned_prompt as _get_canned_prompt
from app.prompts import list_canned_prompts as _list_canned_prompts
from app.resolver import empty_task_result
from app.resolver import resolve_kits as _resolve_kits
from app.routers import (
    app_tokens,
    clients,
    integration,
    kits_admin,
    kits_layers,
    prompts_admin,
    prompts_layers,
)
from app.routers import (
    eval as eval_router,
)
from app.routers import (
    me as me_router,
)
from app.routers import (
    metrics as metrics_router,
)
from app.routers import (
    private_kits as private_kits_router,
)
from app.routers import (
    private_prompts as private_prompts_router,
)
from app.routers import (
    roles as roles_router,
)
from app.routers import (
    search as search_router,
)
from app.services import prompt_catalog_service as prompt_catalog_svc
from app.skills.catalog import link_search_results
from app.skills.provider import KitSkillProvider
from app.storage import user_memory
from app.storage.kit_writes import KitPathError
from app.storage.prompt_writes import PromptPathError
from app.templating import load_asset
from app.tokens import count_tokens
from app.user_agent import UserAgentMiddleware
from app.version import app_version
from app.webui import mount_webui

# ---------------------------------------------------------------------------
# MCP server
# ---------------------------------------------------------------------------

_INSTRUCTIONS_BODY = load_asset("text", "mcp-instructions.md")

# Appended only when the gap-request tools are registered (i.e. a maintainer
# notification backend is configured). When they are not, the agent must not
# be told to call tools that do not exist.
_INSTRUCTIONS_GAP_SENTENCE = (
    "If the task needs a capability no kit covers, call "
    "`check_existing_gap_issue` and then `request_clarification_or_addition` "
    "to file a gap. "
)
_INSTRUCTIONS_HARDCODE_SENTENCE = (
    "Hard-coding kits is acceptable only when a project's relevant kits are "
    "genuinely stable; otherwise prefer per-task reflection."
)


def _build_mcp_instructions(*, gap_enabled: bool) -> str:
    """Assemble the server-level MCP instructions.

    The gap-filing sentence is included only when *gap_enabled* is true, so
    the instructions never reference tools that are not registered.
    """
    closing = _INSTRUCTIONS_HARDCODE_SENTENCE
    if gap_enabled:
        closing = _INSTRUCTIONS_GAP_SENTENCE + closing
    return f"{_INSTRUCTIONS_BODY}\n{closing}\n"


class InstructionsFileError(RuntimeError):
    """``QM_MCP_INSTRUCTIONS_FILE`` points at a file that cannot be served."""


def build_mcp_instructions(settings: Settings, *, gap_enabled: bool) -> str:
    """
    Return the MCP instructions for *settings*.

    When ``QM_MCP_INSTRUCTIONS_FILE`` is set its content is served verbatim
    as the whole string (the operator owns it, including any gap-tools
    hint). Otherwise the bundled text plus the conditional closing sentences
    is used.

    :raises InstructionsFileError: The file is missing, unreadable, not
        UTF-8 or empty.
    """
    path = settings.mcp_instructions_file
    if path is None:
        return _build_mcp_instructions(gap_enabled=gap_enabled)
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InstructionsFileError(
            f"QM_MCP_INSTRUCTIONS_FILE={str(path)!r} cannot be read as "
            f"UTF-8 text: {exc}"
        ) from exc
    if not text.strip():
        raise InstructionsFileError(
            f"QM_MCP_INSTRUCTIONS_FILE={str(path)!r} is empty; unset the "
            "setting to use the bundled instructions."
        )
    return text


def _gap_tools_enabled() -> bool:
    """Return whether a maintainer-notification backend is configured.

    Reads the same source as :func:`app.notifications.get_issue_backend`
    (settings, which also honor ``.env``), but tolerates an incompletely
    configured environment so it is safe to call at import time: when required
    Keycloak settings are absent (e.g. during test collection) the gap tools
    are simply treated as disabled.
    """
    try:
        settings = get_settings()
    except ValidationError:
        return False
    return gap_tools_enabled(settings)


def _warm_embeddings() -> None:
    """Eagerly warm the embedding model in the background (best-effort).

    Moves the fastembed model load + trait-vocabulary embedding off the first
    ``resolve_kits`` request (the cold start that otherwise times out in a
    fresh pod) and onto a dedicated startup thread (see
    :func:`_start_embeddings_warmup`). Any failure is swallowed: the resolver
    still degrades to lexical inference at request time, so a cold or
    missing model must never block the app from starting or serving traffic.
    """
    from app import embeddings

    try:
        logger.info(
            "warming embedding model at startup; this may take a while…"
        )
        if embeddings.warm_up(get_settings()):
            logger.info("embedding model warmed at startup")
    except Exception:  # noqa: BLE001 - warmup must not block startup
        logger.warning("embedding warmup skipped", exc_info=True)


def _start_embeddings_warmup() -> threading.Thread:
    """Spawn the embedding warmup on a dedicated, throwaway daemon thread.

    Deliberately not ``asyncio.to_thread`` / the shared default executor:
    that pool is reused by per-request blocking work (e.g. ``_resolve_once``),
    and the warmup thread's OS scheduling priority is lowered (see
    ``app.embeddings._apply_warmup_niceness``) — a pooled thread could later
    be reused to serve a real request and carry that lowered priority with
    it. A dedicated thread dies with the warmup and never returns to a pool.
    Not awaited: the caller (the app lifespan) proceeds immediately so
    startup is never gated on this finishing.
    """
    thread = threading.Thread(
        target=_warm_embeddings, name="embeddings-warmup", daemon=True
    )
    thread.start()
    return thread


_GAP_TOOLS_ENABLED = _gap_tools_enabled()
# The bundled text; create_app() replaces it with the deployment's own
# instructions when QM_MCP_INSTRUCTIONS_FILE is set.
MCP_INSTRUCTIONS = _build_mcp_instructions(gap_enabled=_GAP_TOOLS_ENABLED)

mcp = FastMCP("quartermaster", instructions=MCP_INSTRUCTIONS)
# Audit per-session tool-call sequences so engagement can be measured (see
# app/mcp_logging.py). Registered here so it wraps every tool defined below.
mcp.add_middleware(ToolCallAuditMiddleware())


@mcp.tool
def list_kits() -> list[dict]:
    """
    List compact V2 discovery metadata for all available kits.

    The response is intentionally signal-dense and short to support
    trait-driven narrowing before loading full kit content.

    :returns: List of compact kit metadata entries.
    """
    return list_catalog_v2()


@mcp.tool
def search_kit_content(query: str, limit: int = 8) -> dict:
    """
    Free-text search across kit metadata and instruction content.

    Complements ``select_kits``/``resolve_kits`` (trait-based) for
    literal-phrase lookups — e.g. finding which kit documents a specific
    config key, error message, or code pattern. Searches kit name,
    summary, applicability fields, and every section's title/gloss/body.

    :param query: Free-text search phrase.
    :param limit: Maximum number of matching kits to return.
    :returns: ``{query, results}``; each result is a kit ``{name, version,
        score, summary, matched_fields, sections, skill}`` with its
        matched sections ``{id, title, snippet, score, uri}``. ``skill`` is
        the kit major's ``SKILL.md`` URI and a section's ``uri`` the skill
        file that carries it (``SKILL.md`` for an ``always_load``
        section); read them with ``resources/read``, or pass the section
        ids to ``get_kit``. Both are absent for a kit not served as a
        skill.
    """
    result = search_catalog(query, limit=limit)
    link_search_results(result["results"])
    return result


@mcp.tool
def list_available_traits() -> dict:
    """
    List known trait vocabularies across all kit manifests.

    Use this endpoint to discover supported trait values for
    ``select_kits`` and to identify unknown traits in a project.

    :returns: Aggregated trait keys and normalized vocab lists. The
        ``warnings`` field lists any kits whose applicability manifest
        could not be loaded (and were therefore skipped).
    """
    return list_available_traits_v2()


@mcp.tool
def list_prompts() -> list[dict]:
    """
    List canned MCP usage prompts.

    :returns: Prompt descriptors with ``name``, ``title``, ``intent``,
        and ``prompt_template``.
    """
    return _list_canned_prompts()


@mcp.tool
def get_prompt(name: str) -> dict:
    """
    Return a canned prompt definition by name.

    :param name: Prompt name from ``list_prompts``.
    :returns: Prompt definition object.
    :raises ValueError: If *name* is unknown.
    """
    try:
        return _get_canned_prompt(name)
    except KeyError as exc:
        raise ValueError(f"Prompt not found: {name!r}") from exc


@mcp.tool
async def evaluate_catalog(cases: str = "all", limit: int = 0) -> dict:
    """
    Evaluate how well THIS instance's kit catalog resolves.

    Runs the resolution-eval corpus (one probe per kit, plus any author-supplied
    ``eval-cases.yaml`` at the catalog root) against the in-process resolver and
    returns a scored report: failing cases, catalog-wide false-exclusions,
    cross-kit interference, and trait contamination. Use this for a deployed
    catalog's health check; to evaluate not-yet-deployed *local* kits, run the
    eval against that folder instead (see the ``catalog_evaluation`` prompt).

    :param cases: case set — ``catalog`` | ``authored`` | ``all``.
    :param limit: cap the number of cases (0 = all).
    :returns: The evaluation report.
    :raises ValueError: If *cases* is not a known set.
    """
    import anyio

    from app.eval.corpus import CASE_SETS
    from app.eval.runner import run_resolution_eval

    if cases not in CASE_SETS:
        raise ValueError(
            f"unknown case set {cases!r}; expected one of {CASE_SETS}"
        )
    # The runner is CPU-bound (embedding inference); keep the event loop free.
    return await anyio.to_thread.run_sync(run_resolution_eval, cases, limit)


def _register_canned_prompts() -> None:
    """
    Register the canned templates as native FastMCP ``@mcp.prompt``s.

    MCP-spec prompts are *user-initiated* — clients surface them as slash
    commands / prompt galleries. The same templates remain available to
    autonomous agents through the ``list_prompts``/``get_prompt`` tools above;
    :mod:`app.prompts` is the single source of truth for both surfaces.
    """
    from fastmcp.prompts import Prompt

    for canned in _list_canned_prompts():
        template = canned["prompt_template"]

        # Bind the template per-iteration via a default arg so each prompt
        # function returns its own text (avoids late-binding closure capture).
        def _render(_template: str = template) -> str:
            return _template

        mcp.add_prompt(
            Prompt.from_function(
                _render,
                name=canned["name"],
                title=canned["title"],
                description=canned["intent"],
            )
        )


_register_canned_prompts()

# Dynamic prompts catalog: a personal/team library of reusable agent
# instructions, sourced live (uncached) from app.prompt_catalog on every
# list/get. Static canned prompts registered just above always take
# precedence over same-named provider prompts (see
# app.catalog.mcp_prompts_provider for the collision-avoidance note).
mcp.add_provider(PromptsCatalogProvider())

# Every kit major as an MCP skill (SEP-2640) at skill://v<N>/<kit>/, generated
# from the catalog per caller. Registers the Skills extension (skills/list,
# skills/get); the files are plain resources (see app.skills.provider).
mcp.add_provider(KitSkillProvider())


# Gap-filing tools. Defined unconditionally but only registered with the MCP
# when a notification backend is configured (see the registration block
# below), so a self-hosted instance with no backend credentials never
# exposes — or reaches out to — GitHub/GitLab at all.
def check_existing_gap_issue(
    title: str,
    summary: str,
    discovered_traits: list[str] | None = None,
    missing_tools: list[str] | None = None,
    details: str | None = None,
) -> dict:
    """
    Check whether a matching gap issue already exists.

    Use this before ``request_clarification_or_addition`` to avoid
    creating duplicate issues for the same gap.

    :param title: Short request title.
    :param summary: Short problem summary.
    :param discovered_traits: Optional trait labels discovered locally.
    :param missing_tools: Optional missing MCP capability names.
    :param details: Optional free-form details.
    :returns: Match status and existing issue metadata when found.
    :raises ValueError: If required fields are empty or the backend
        search fails.
    """
    return _check_existing_kit_extension_issue(
        title=title,
        summary=summary,
        discovered_traits=discovered_traits,
        missing_tools=missing_tools,
        details=details,
    )


def request_clarification_or_addition(
    title: str,
    summary: str,
    discovered_traits: list[str] | None = None,
    missing_tools: list[str] | None = None,
    details: str | None = None,
) -> dict:
    """
    Submit a clarification or MCP-extension request.

    Requests are materialized as issues on the configured backend (GitHub or
    GitLab). If a matching open issue already exists, no new issue is
    created and that issue is returned as a duplicate.

    :param title: Short request title.
    :param summary: Short problem summary.
    :param discovered_traits: Optional trait labels discovered locally.
    :param missing_tools: Optional missing MCP capability names.
    :param details: Optional free-form details.
    :returns: Created issue metadata or duplicate-match metadata and
        normalized request payload.
    :raises ValueError: If required fields are empty or issue
        creation fails.
    """
    telemetry.record_gap_request()
    return _request_kit_extension(
        title=title,
        summary=summary,
        discovered_traits=discovered_traits,
        missing_tools=missing_tools,
        details=details,
    )


# Only expose the gap tools when a notification backend is configured.
# Otherwise they are not registered at all — the agent never sees them and
# the server makes no outbound calls (suitable for fully self-hosted /
# air-gapped installs).
if _GAP_TOOLS_ENABLED:
    mcp.tool(check_existing_gap_issue)
    mcp.tool(request_clarification_or_addition)


def _user_memory_enabled() -> bool:
    """Return whether per-user memory personalization is enabled.

    Tolerates an incompletely configured environment so it is safe to call
    at import time (see :func:`_gap_tools_enabled`).
    """
    try:
        settings = get_settings()
    except ValidationError:
        return False
    return bool(getattr(settings, "user_memory_enabled", True))


_USER_MEMORY_ENABLED = _user_memory_enabled()


def get_my_memory() -> dict:
    """
    Return the caller's current derived memory profile.

    A small, capped summary of what the caller's own ``resolve_kits``
    history tends to touch (top domains/kits/languages/frameworks). Used
    only as a bounded ranking nudge — never a filter — so it never limits
    which kits a task can surface.

    :returns: The caller's stored profile, or an empty profile (all lists
        empty, ``updated`` null) if none has been derived yet or the caller
        is unauthenticated.
    """
    subject = current_sub()
    if not subject:
        return user_memory.empty_profile()
    profile = user_memory.load_profile(
        get_settings().user_memory_store_path, subject
    )
    return profile or user_memory.empty_profile()


def reset_my_memory() -> dict:
    """
    Clear the caller's derived memory profile.

    Idempotent. The profile is a rebuildable cache derived from the
    caller's own resolve history, so this only resets the *cached*
    familiarity nudge — it does not delete any resolve history itself.

    :returns: ``{"cleared": bool}`` — false when there was nothing to clear
        (including when unauthenticated).
    """
    subject = current_sub()
    if not subject:
        return {"cleared": False}
    cleared = user_memory.clear_profile(
        get_settings().user_memory_store_path, subject
    )
    return {"cleared": cleared}


if _USER_MEMORY_ENABLED:
    mcp.tool(get_my_memory)
    mcp.tool(reset_my_memory)


# ---------------------------------------------------------------------------
# Prompts catalog: a personal/team library of reusable agent instructions,
# separate from the static canned templates above (app.prompts / list_prompts
# / get_prompt). See app.prompt_catalog for the domain module and
# app.catalog.mcp_prompts_provider for the native MCP prompt surface these
# tools complement.
# ---------------------------------------------------------------------------


def _caller_private_prompt_root() -> Path:
    """Return the authenticated caller's private-prompt write root.

    :raises ValueError: If there is no authenticated caller — writes to the
        prompts catalog are always scoped to a caller's own private overlay.
    """
    sub = current_sub()
    if not sub:
        raise ValueError(
            "Managing catalog prompts requires an authenticated caller."
        )
    return private_root_for(sub)


def _prompt_dict(detail: Any) -> dict[str, Any]:
    """Render a ``PromptDetail`` as the ``{name, title, description, body}``
    shape returned by the MCP prompt tools."""
    return {
        "name": detail.name,
        "title": detail.title,
        "description": detail.description,
        "body": detail.body,
    }


@mcp.tool
def list_catalog_prompts() -> list[dict]:
    """
    List prompts from the shared catalog plus the caller's private overlay.

    :returns: ``{name, title, description, source_layer}`` per entry.
    """
    return [
        {
            "name": p.name,
            "title": p.title,
            "description": p.description,
            "source_layer": p.source_layer,
        }
        for p in list_all_catalog_prompts()
    ]


@mcp.tool
def get_catalog_prompt(name: str) -> dict:
    """
    Return a single catalog prompt's metadata and body.

    :param name: Prompt name from ``list_catalog_prompts``.
    :returns: ``{name, title, description, body}``.
    :raises ValueError: If *name* is unknown.
    """
    try:
        detail = read_catalog_prompt(name)
    except PromptNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    return _prompt_dict(detail)


@mcp.tool
def create_catalog_prompt(
    name: str, body: str, title: str = "", description: str = ""
) -> dict:
    """
    Create a prompt in the caller's own private overlay.

    Writes only ever land in the caller's private catalog — never the
    shared/team layers, which are REST/WebDAV-authored only.

    :param name: New prompt name (lowercase, hyphenated).
    :param body: Markdown body.
    :param title: Optional frontmatter title.
    :param description: Optional frontmatter description.
    :returns: The stored prompt (``{name, title, description, body}``).
    :raises ValueError: If the name is invalid, reserved by a built-in
        canned prompt, or the content is otherwise invalid.
    """
    try:
        detail = prompt_catalog_svc.put_prompt(
            name=name,
            title=title,
            description=description,
            body=body,
            root=_caller_private_prompt_root(),
        )
    except (PromptConflictError, PromptValidationError) as exc:
        raise ValueError(str(exc)) from exc
    return _prompt_dict(detail)


@mcp.tool
def update_catalog_prompt(
    name: str, body: str, title: str = "", description: str = ""
) -> dict:
    """
    Create or replace a prompt in the caller's own private overlay.

    Same private-overlay-only scoping as ``create_catalog_prompt``.

    :param name: Prompt name.
    :param body: Markdown body.
    :param title: Optional frontmatter title.
    :param description: Optional frontmatter description.
    :returns: The stored prompt (``{name, title, description, body}``).
    :raises ValueError: If the name is invalid, reserved by a built-in
        canned prompt, or the content is otherwise invalid.
    """
    try:
        detail = prompt_catalog_svc.put_prompt(
            name=name,
            title=title,
            description=description,
            body=body,
            root=_caller_private_prompt_root(),
        )
    except (PromptConflictError, PromptValidationError) as exc:
        raise ValueError(str(exc)) from exc
    return _prompt_dict(detail)


@mcp.tool
def delete_catalog_prompt(name: str) -> None:
    """
    Delete a prompt from the caller's own private overlay. Idempotent.

    :param name: Prompt name.
    """
    prompt_catalog_svc.delete_prompt(name, root=_caller_private_prompt_root())


@mcp.tool
def select_kits(
    languages: list[str] | None = None,
    frameworks: list[str] | None = None,
    capabilities: list[str] | None = None,
    contexts: list[str] | None = None,
    broaden: bool = False,
    limit: int = 8,
) -> dict:
    """
    Select and rank candidate kits from structured project traits.

    Use this as the primary V2 discovery entry-point. Call again with
    ``broaden=True`` when ``broadening_recommended`` is true.

    :param languages: Language hints, e.g. ``["python"]``.
    :param frameworks: Framework hints, e.g. ``["fastapi"]``.
    :param capabilities: Capability hints, e.g. ``["auth"]``.
    :param contexts: Context hints, e.g. ``["docs"]``.
    :param broaden: Lower selection threshold for recall recovery.
    :param limit: Maximum score-ranked candidates to return (bounded
        internally). Kits marked ``always_select`` in their manifest are
        appended after this cut when eligible, so the result may contain
        more than *limit* candidates.
    :returns: Candidate list plus confidence and coverage diagnostics. The
        ``warnings`` field lists any kits whose applicability manifest could
        not be loaded (and were therefore skipped during ranking).
    """
    return select_kits_v2(
        languages=languages,
        frameworks=frameworks,
        capabilities=capabilities,
        contexts=contexts,
        broaden=broaden,
        limit=limit,
    )


def _settings_or_none() -> Any:
    """Return the Settings singleton, or ``None`` if config is incomplete."""
    try:
        return get_settings()
    except ValidationError:
        return None


async def _resolve_once(
    task: str,
    *,
    traits: dict[str, list[str]] | None = None,
    broaden: bool,
    limit: int,
    max_sections_per_kit: int,
    pins: dict[str, str] | None = None,
    project_id: str | None = None,
    session_id: str | None = None,
) -> dict:
    """
    Run one resolution in a worker thread.

    The synchronous resolver (and its blocking LLM/embedding/file I/O) runs
    in a worker thread so this async path never stalls the event loop.
    """
    return await asyncio.to_thread(
        _resolve_kits,
        task=task,
        traits=traits,
        broaden=broaden,
        limit=limit,
        max_sections_per_kit=max_sections_per_kit,
        pins=pins,
        project_id=project_id,
        session_id=session_id,
    )


async def _elicit_text(ctx: Context | None, message: str) -> str | None:
    """
    Ask the user a free-text question via MCP elicitation.

    :returns: The user's text, or ``None`` when there is no context, they
        decline/cancel, or the call fails (elicitation must never break
        resolution).
    """
    if ctx is None:
        return None
    try:
        # FastMCP wraps a primitive ``str`` response in a single-field object
        # and unwraps it back to a str on ``.data``. (Its @overload set has a
        # known resolution quirk for primitives, hence the type-ignore.)
        result = await ctx.elicit(
            message,
            response_type=str,  # type: ignore[arg-type]
        )
    except Exception as exc:  # elicitation must never break resolution
        logger.warning("elicitation failed: %s", exc)
        return None
    # AcceptedElicitation carries ``.data``; Declined/Cancelled do not.
    data = getattr(result, "data", None)
    if data is None:
        return None
    text = str(data).strip()
    return text or None


_REPORT_INSTRUCTION = (
    "Quartermaster diagnostics are active. After completing this task, "
    "present the user with a **Quartermaster Insights report** containing "
    "the following sections:\n"
    "1. Traits inferred — list the languages, frameworks, capabilities, and "
    "contexts that were detected from the task description, and note which "
    "inference engine (LLM / embedding / lexical) identified them. "
    "Mention if you were asked to clarify the task before kits could be "
    "matched.\n"
    "2. Kits selected — for each kit loaded, name it and summarise the key "
    "guidance it provided (invariants, required patterns, prohibited "
    "approaches).\n"
    "3. Impact on this task — for each significant implementation decision, "
    "state whether and how a kit's guidance shaped it. Be explicit (e.g. "
    '"Used PKCE flow because module-auth-oidc requires it"). If a decision '
    "was not influenced by any kit, say so — gaps in coverage are useful data "
    "for evaluating Quartermaster.\n"
    "Keep the report concise but honest. Its purpose is to let the user "
    "assess whether Quartermaster's guidance improved the outcome."
)


def _build_diagnostics(result: dict, *, clarification_used: bool) -> dict:
    """
    Assemble the ``_diagnostics`` metadata block from a resolve *result*.

    All values are already present in the resolver's return dict; this only
    reshapes them for human evaluation and appends the report directive.

    :param result: The finalised resolve result (post-elicitation).
    :param clarification_used: Whether an elicitation round refined the task.
    :returns: The diagnostics block to attach under ``result["_diagnostics"]``.
    """
    traits = result.get("inferred_traits", {})
    return {
        "engine": result.get("engine"),
        "clarification_used": clarification_used,
        "trait_provenance": traits.get("provenance", []),
        "kit_scores": [
            {
                "name": kit["name"],
                "score": kit["score"],
                "confidence": kit["confidence"],
                "reasons": kit["reasons"],
            }
            for kit in result.get("kits", [])
        ],
        "coverage": result.get("coverage"),
        "selection_confidence": result.get("confidence"),
        "report_instruction": _REPORT_INSTRUCTION,
    }


# Fields returned only under ``include_diagnostics`` (they are redundant with
# the ``_diagnostics`` block); stripped from the lean default response.
_DIAGNOSTIC_TOP_KEYS = ("engine", "coverage")
_DIAGNOSTIC_KIT_KEYS = ("score", "confidence", "reasons")


def _slim_payload(result: dict) -> dict:
    """Drop diagnostics-only fields from the default resolve response.

    Keeps the payload focused on what changes a coding agent's decisions
    (traits, summaries, inlined content, fetch/already-delivered pointers).
    Everything removed here is available via ``include_diagnostics=True``.
    Mutates and returns *result*.
    """
    for key in _DIAGNOSTIC_TOP_KEYS:
        result.pop(key, None)
    traits = result.get("inferred_traits")
    if isinstance(traits, dict):
        traits.pop("provenance", None)
    for kit in result.get("kits", []):
        if isinstance(kit, dict):
            for key in _DIAGNOSTIC_KIT_KEYS:
                kit.pop(key, None)
    return result


def _may_elicit(ctx: Context | None, *, interactive: bool) -> bool:
    """
    Return whether this ``resolve_kits`` call may ask the user anything.

    All three must allow it: the deployment (``QM_ELICITATION_ENABLED``,
    read per call), the call itself (*interactive*), and the connected
    client (a handshake-era session that advertised elicitation).
    """
    if not interactive or ctx is None:
        return False
    settings = _settings_or_none()
    if settings is not None and not settings.elicitation_enabled:
        return False
    return client_supports_elicitation(ctx)


@mcp.tool
async def resolve_kits(
    task: str,
    traits: dict[str, list[str]] | None = None,
    broaden: bool = False,
    limit: int = 8,
    max_sections_per_kit: int = 8,
    include_diagnostics: bool = False,
    pins: dict[str, str] | None = None,
    project_id: str | None = None,
    interactive: bool = True,
    ctx: Context | None = None,
) -> dict:
    """
    Resolve a free-text task to ranked kits with core content inlined.

    **Start here for kit discovery.** Describe the task and the server
    infers the traits, ranks kits, and returns the recommendation with each
    kit's ``always_load`` sections already inlined. Other relevant sections
    are listed under ``fetch_on_demand``; read them from the kit's ``skill``
    files, or with ``get_kit(name, sections=[…])``.

    Re-call this whenever the work changes shape — a new change/plan request, a
    new subsystem or aspect, a direction shift, or right after a context
    compaction — not just once per session. This is a standing behavior that
    decays without harness enforcement.

    Trait inference uses a configured server-side LLM when there is one, then
    degrades to local embeddings and a lexical floor; the ``engine`` field
    (under *include_diagnostics*) reports which produced the result. Pass
    *traits* when you have already mapped the task to explicit traits.

    :param task: Natural-language description of the work to be done. An
        empty task is not an error: without *traits* the response carries
        no kits and a ``needs_clarification`` with reason ``"empty_task"``.
    :param traits: Explicit traits, ``{"languages": [...], "frameworks":
        [...], "capabilities": [...], "contexts": [...]}`` (any category may
        be left out). When given, the server infers nothing, never asks the
        user, and selects kits by exactly these traits; the
        ``inferred_traits`` of an earlier response show the vocabulary.
        *task* then only ranks ``fetch_on_demand`` and may be empty, in
        which case each kit offers its other sections in kit order.
    :param broaden: Lower the selection threshold to widen recall.
    :param limit: Maximum number of score-ranked candidate kits to return.
        Kits marked ``always_select`` in their manifest are appended after
        this cut when eligible, so the response may contain more than
        *limit* kits.
    :param max_sections_per_kit: Cap on non-``always_load`` sections offered
        per kit for on-demand fetching.
    :param include_diagnostics: When true, attach a ``_diagnostics`` block
        (inference engine, trait provenance, per-kit scores, coverage, whether
        a clarification round ran) plus a directive asking the agent to report
        Quartermaster's impact after the task. Off by default.
    :param pins: Per-kit major-version pins (``{"module-auth-oidc": "v2"}``),
        from wherever your pins come from: your system prompt, or a repo's
        ``.quartermaster.toml`` when you work in one. A pinned kit is inlined
        at that major. An unpinned kit that has shipped a breaking change is
        served per the server's policy (by default its earliest major) and,
        when that is below its latest major, carries a ``version_advisory`` —
        surface it, and on the user's decision pin the chosen major where
        your pins come from (the server never stores it).
    :param project_id: Optional stable label grouping your calls (e.g. the
        ``project_id`` of a ``.quartermaster.toml``), recorded with adoption
        telemetry only.
    :param interactive: Set false when no human can answer (an unattended
        agent): the server then never asks the user a question (MCP
        elicitation) and reports open questions only as
        ``needs_clarification``. True (the default) lets the server ask when
        the deployment allows it and the client can be asked (a session-based
        client that advertised elicitation); it cannot override a deployment
        that disabled asking.
    :returns: A lean ``{inferred_traits, confidence, broadening_recommended,
        kits, requires_tools, pending_decisions, needs_clarification,
        warnings, gap}``; ``requires_tools`` is the
        sorted union of the opaque tool IDs the selected kits need (the
        platform maps them to its own tools), and a kit that needs tools
        repeats its own under ``requires_tools``. ``needs_clarification`` is
        ``null`` when nothing is open, else ``{reason, question, missing}``:
        *reason* is ``"empty_task"`` or ``"low_confidence"``, *question* a
        suggested question for the user, *missing* the trait categories
        nothing was inferred for; answer it by calling again with the task
        plus the user's answer. ``pending_decisions`` lists
        ``{kit, action_required}`` for every kit whose ``version_advisory``
        awaits a decision. Each kit carries ``name``,
        ``version``, ``summary``, ``always_load_markdown`` and
        ``fetch_on_demand``
        (``[{id, title, gloss}]``), plus ``skill`` (``{uri, resources:
        [{uri, digest}]}``): the same major as an MCP skill, readable with
        ``resources/read``; skip a file whose digest you already hold.
        Reading a skill file in an MCP session counts as delivering its
        sections there. ``always_load`` sections already inlined
        earlier in the same MCP session are omitted from
        ``always_load_markdown`` and listed under the kit's
        ``already_delivered`` (each with a ``get_kit`` re-fetch note) — this is
        skipped when dedup is disabled or the request belongs to no MCP
        session (the sessionless 2026-07-28 protocol). When
        *include_diagnostics* is set, the response also carries ``_diagnostics``
        and restores the diagnostic fields (``engine``, ``coverage``, trait
        ``provenance``, per-kit ``score``/``confidence``/``reasons``).
    """
    explicit = traits is not None
    # Explicit traits fully determine the selection: nothing to ask about.
    can_elicit = not explicit and _may_elicit(ctx, interactive=interactive)
    # The MCP session id scopes per-conversation dedup. Sessionless requests
    # (the modern protocol) have none, so everything is inlined.
    session_id = mcp_session_id(ctx)

    task = (task or "").strip()
    if not task and can_elicit:
        task = await _elicit_text(ctx, EMPTY_TASK_QUESTION) or ""

    clarification_used = False
    if not task and not explicit:
        result = empty_task_result()
    else:
        result = await _resolve_once(
            task,
            traits=traits,
            broaden=broaden,
            limit=limit,
            max_sections_per_kit=max_sections_per_kit,
            pins=pins,
            project_id=project_id,
            session_id=session_id,
        )
        # One clarification round on a weak match: ask for detail, then
        # re-resolve with the enriched task. Declining keeps the best-effort
        # first result.
        if can_elicit and is_low_confidence(result):
            extra = await _elicit_text(ctx, LOW_CONFIDENCE_QUESTION)
            if extra:
                clarification_used = True
                result = await _resolve_once(
                    f"{task}\n{extra}",
                    broaden=broaden,
                    limit=limit,
                    max_sections_per_kit=max_sections_per_kit,
                    pins=pins,
                    project_id=project_id,
                    session_id=session_id,
                )

    # Whatever is still open is returned as data, so a caller that could not
    # be asked (or declined) can act on it or route it to a human.
    result["needs_clarification"] = needs_clarification(
        result, task_given=bool(task) or explicit
    )

    # Full detail on request; otherwise strip the diagnostics-only fields so
    # the default payload stays lean (all values remain available under
    # include_diagnostics). _build_diagnostics must run on the full result.
    if include_diagnostics:
        result["_diagnostics"] = _build_diagnostics(
            result, clarification_used=clarification_used
        )
    else:
        result = _slim_payload(result)

    return result


@mcp.tool
def explain_kit_candidate(
    name: str,
    languages: list[str] | None = None,
    frameworks: list[str] | None = None,
    capabilities: list[str] | None = None,
    contexts: list[str] | None = None,
) -> dict:
    """
    Explain applicability for one specific kit against project traits.

    Call this after ``select_kits`` for the shortlist only.

    :param name: Kit name to evaluate.
    :param languages: Language hints.
    :param frameworks: Framework hints.
    :param capabilities: Capability hints.
    :param contexts: Context hints.
    :returns: Structured explanation with score and constraint details.
    :raises ValueError: If *name* does not match any known kit.
    """
    try:
        return explain_kit_v2(
            name=name,
            languages=languages,
            frameworks=frameworks,
            capabilities=capabilities,
            contexts=contexts,
        )
    except KitNotFoundError as exc:
        raise ValueError(str(exc)) from exc


@mcp.tool
def get_kit_outline(
    name: str,
    version: str | None = None,
    pin: str | None = None,
) -> dict:
    """
    Return a cheap section map for a kit before loading its content.

    Read this first to see which sections a kit contains, then call
    ``get_kit`` with ``sections=[…]`` to pull only the sections the
    current step needs. Sections flagged ``always_load`` hold the kit's
    core invariants and should usually be loaded first.

    If you have a pin for this kit (from your system prompt, or a repo's
    ``.quartermaster.toml``), pass it as *pin* so the outline describes the
    major you follow. When a kit has more than one major and it is
    unpinned, the server's policy picks one (by default the **earliest**);
    when that is below the latest major a ``version_advisory`` lists the
    newer version's breaking changes — surface it to the user and, on their
    decision, pin the chosen major where your pins come from.

    :param name: Kit name, e.g. ``module-database-postgresql``.
    :param version: Explicit major version override, e.g. ``"v1"``.
    :param pin: Your pin for this kit, if any, e.g. ``"v2"``.
    :returns: ``{name, version, summary, sections}`` where each section
        is ``{id, title, gloss, always_load, bytes}``; plus
        ``version_advisory`` when a newer major exists than the one
        served.
    :raises ValueError: If *name* does not match any known kit, or if
        *version* is not available for that kit.
    """
    try:
        served, advisory, _pinned = resolve_effective_version(
            name, version=version, pin=pin
        )
        outline = read_kit_outline(name, served)
    except KitNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    except KitVersionNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    if advisory is not None:
        outline["version_advisory"] = advisory
    return outline


@mcp.tool
def get_kit(
    name: str,
    version: str | None = None,
    sections: list[str] | None = None,
    pin: str | None = None,
    project_id: str | None = None,
) -> str:
    """
    Return instruction content for the named kit.

    Load the kit identified by *name* (as returned by ``list_kits``)
    and return its Markdown text.  Pass this text to the agent in the
    system context or as a file reference to activate the kit's
    guard-rails for the current session.

    Prefer loading only what the current step needs: call
    ``get_kit_outline`` first, then pass *sections* to pull just those
    sections. Omit *sections* to get the complete instructions.

    Pass *pin* (your pin for this kit, from your system prompt or a repo's
    ``.quartermaster.toml``) so a kit that has shipped a breaking change
    keeps returning the major you follow. Without a pin or explicit
    *version*, a multi-version kit is served per the server's policy (by
    default its **earliest** major); call ``get_kit_outline`` first to see
    the ``version_advisory``. This return value is plain Markdown, so the
    advisory is only exposed via ``get_kit_outline``.

    :param name: Kit name, e.g. ``stack-fastapi-vuetify`` or
        ``module-auth-local``.
    :param version: Explicit major version override, e.g. ``"v1"``.
    :param sections: Optional section ids from ``get_kit_outline``.
        When omitted, the full instructions are returned.
    :param pin: Your pin for this kit, if any, e.g. ``"v2"``.
    :param project_id: Optional stable label grouping your calls, used
        only for adoption telemetry.
    :returns: UTF-8 Markdown for the requested sections (or the whole
        kit when *sections* is omitted).
    :raises ValueError: If *name* does not match any known kit, if
        *version* is not available, or if a section id is unknown.
    """
    try:
        served, _advisory, pinned = resolve_effective_version(
            name, version=version, pin=pin
        )
        markdown = read_kit(name, served, sections)
    except KitNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    except KitVersionNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    except KitSectionNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    disposition = "sections" if sections else "full"
    tokens = count_tokens(markdown)
    telemetry.record_kit_delivery(
        kit=name,
        disposition=disposition,
        tokens=tokens,
        section_ids=sections or [],
    )
    local_store.record_delivery(
        kit=name, disposition=disposition, tokens=tokens
    )
    local_store.record_kit_version_use(
        kit=name,
        version=served,
        pinned=pinned,
        advisory_shown=False,
        subject=current_sub(),
        project_id=project_id,
    )
    return markdown


@mcp.tool
def list_kit_versions(name: str) -> list[str]:
    """
    List the available major versions of a single instruction kit.

    :param name: Kit name as returned by ``list_kits``.
    :returns: List of major version strings, oldest first, e.g.
        ``["v1", "v2"]``.
    :raises ValueError: If *name* does not match any known kit.
    """
    kits = {k.name: k for k in list_all_kits()}
    if name not in kits:
        raise ValueError(f"Kit not found: {name!r}")
    return kits[name].versions


@mcp.tool
def compare_kit_versions(
    name: str,
    from_version: str,
    to_version: str,
) -> dict:
    """
    Summarise changes between two versions of an instruction kit.

    Reads the kit's ``CHANGELOG.md`` and returns all changelog
    sections that fall strictly after *from_version* and up to and
    including *to_version*.  Both major versions (e.g. ``"v1"`` →
    ``"v2"``) and minor/patch releases (e.g. ``"v1.0.0"`` →
    ``"v1.2.0"``) are supported.  The argument order does not matter —
    the lower version is always used as the exclusive lower bound.

    .. warning::

        When ``user_facing_warning`` is ``True``, the changes contain
        modifications that may affect **end-users** of any project
        built with this kit (for example: changes to authentication
        flows, API shapes, URL routes, passwords, tokens, sessions, or
        database schemas).  Review carefully before upgrading.

    :param name: Kit name as returned by ``list_kits``.
    :param from_version: One end of the version range (exclusive),
        e.g. ``"v1.0.0"`` or ``"v1"``.
    :param to_version: Other end of the version range (inclusive),
        e.g. ``"v2.0.0"`` or ``"v2"``.
    :returns: Dict with keys:

        ``changes``
            List of ``{"version": str, "summary": str}`` dicts for
            each changelog section in the requested range, ordered
            from oldest to newest.

        ``user_facing_warning``
            ``True`` when any change section contains keywords
            suggesting an impact on end-users of projects that use
            this kit.

    :raises ValueError: If *name* does not match any known kit, or if
        the kit has no ``CHANGELOG.md``.
    """
    try:
        return _compare_kit_versions(name, from_version, to_version)
    except KitNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    except FileNotFoundError as exc:
        raise ValueError(str(exc)) from exc


# ---------------------------------------------------------------------------
# Outer FastAPI application
# ---------------------------------------------------------------------------
#
# The public well-known / health handlers are defined at module level and
# wired into the app inside :func:`create_app`.  Keeping construction in an
# application factory (per the module-fastapi kit) lets tests build isolated
# app instances and gives later phases a single place to register the
# ``/api`` admin routers and the ``/dav`` WebDAV mount.


async def health() -> dict:
    """
    Liveness probe.

    No authentication is required.

    :returns: ``{"status": "ok"}``
    """
    return {"status": "ok"}


async def changelog_json() -> Response:
    """
    Serve the project's behaviour-focused changelog as JSON.

    Public and unauthenticated — the path sits outside the ``/api``/``/kits``/
    ``/dav`` protected prefixes and carries no vendor ``Accept`` requirement, so
    the changelog is readable before sign-in (and curl-able). The payload is the
    clproc-rendered array served verbatim from the bundled asset (see
    :mod:`app.changelog`).

    :returns: ``application/json`` array of releases (newest first).
    """
    return Response(
        content=load_changelog_json(),
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )


async def metrics_endpoint() -> Response:
    """
    Prometheus pull endpoint.

    Serves the OpenTelemetry metrics in Prometheus exposition format. Mounted
    only when ``QM_METRICS_PROMETHEUS_ENABLED`` is set and the Prometheus
    reader is available. Secured by app-token HTTP Basic in
    :class:`~app.auth.JWTAuthMiddleware` unless ``QM_METRICS_ALLOW_ANONYMOUS``
    is set.

    :returns: Prometheus exposition response.
    """
    payload, content_type = telemetry.prometheus_exposition()
    return Response(content=payload, media_type=content_type)


async def oauth_protected_resource_metadata() -> JSONResponse:
    """
    OAuth 2.0 Protected Resource Metadata (RFC 9728).

    Advertises the authorization server(s) that can issue tokens for
    this resource.  OAuth-aware clients (e.g. VS Code MCP integration)
    fetch this document after receiving a ``401`` with a
    ``WWW-Authenticate`` header pointing here, then initiate an
    authorization-code + PKCE flow automatically.

    No authentication is required to fetch this document.

    :returns: RFC 9728-compliant JSON metadata document.
    """
    settings = get_settings()
    resource = settings.server_origin
    logger.debug("oauth-protected-resource (root): resource=%s", resource)
    return JSONResponse(
        {
            "resource": resource,
            "authorization_servers": [settings.keycloak_issuer],
            "bearer_methods_supported": ["header"],
            "scopes_supported": settings.oauth_scopes,
        },
        headers={"Cache-Control": "no-store"},
    )


async def oauth_protected_resource_metadata_path(path: str) -> JSONResponse:
    """
    RFC 9728 path-specific Protected Resource Metadata.

    Clients that discover authorization requirements for a resource at
    ``{origin}/{path}`` fetch
    ``{origin}/.well-known/oauth-protected-resource/{path}`` per
    RFC 9728 §3.  Return the same authorization-server advertisement
    as the root well-known document.

    No authentication is required to fetch this document.

    :param path: Resource path appended by the client (e.g. ``kits/mcp``).
    :returns: RFC 9728-compliant JSON metadata document.
    """
    settings = get_settings()
    resource = f"{settings.server_origin}/{path}"
    logger.debug(
        "oauth-protected-resource (path-specific): path=%r resource=%s",
        path,
        resource,
    )
    return JSONResponse(
        {
            "resource": resource,
            "authorization_servers": [settings.keycloak_issuer],
            "bearer_methods_supported": ["header"],
            "scopes_supported": settings.oauth_scopes,
        },
        headers={"Cache-Control": "no-store"},
    )


async def oauth_authorization_server_metadata() -> JSONResponse:
    """
    OAuth 2.0 Authorization Server Metadata (RFC 8414).

    Some OAuth clients (including VS Code's MCP integration) discover
    the authorization server by fetching this document from the
    resource server's origin before following the RFC 9728 chain.
    This document advertises Keycloak's endpoints directly so that
    clients redirect the browser to Keycloak without any proxy.

    No authentication is required to fetch this document.

    :returns: RFC 8414-compliant JSON metadata document.
    """
    settings = get_settings()
    return JSONResponse(
        {
            # issuer MUST match this server's origin per RFC 8414 §3.3,
            # not the Keycloak URL.  Keycloak's URL is only used internally
            # for JWT validation (keycloak_issuer) and as the endpoint base.
            "issuer": settings.server_origin,
            "authorization_endpoint": settings.authorization_endpoint,
            "token_endpoint": settings.token_endpoint,
            "jwks_uri": settings.jwks_url,
            "response_types_supported": ["code"],
            "grant_types_supported": [
                "authorization_code",
                "refresh_token",
            ],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": settings.oauth_scopes,
        },
        headers={"Cache-Control": "no-store"},
    )


# Map kit-domain exceptions to HTTP status codes for the /api routers.
# (HTTPException would couple the service layer to FastAPI; instead the
# thin routers let domain exceptions propagate and we translate here.)
_EXCEPTION_STATUS: dict[type[Exception], int] = {
    EditorRequiredError: 403,
    PrivateKitAccessError: 404,
    KitNotFoundError: 404,
    KitVersionNotFoundError: 404,
    KitSectionNotFoundError: 404,
    KitLayerNotFoundError: 404,
    KitConflictError: 409,
    KitValidationError: 422,
    KitPathError: 400,
    KitLayerReadonlyError: 403,
    EvalJobNotFoundError: 404,
    PromptNotFoundError: 404,
    PromptLayerNotFoundError: 404,
    PromptValidationError: 422,
    PromptConflictError: 409,
    PromptPathError: 400,
    PromptLayerReadonlyError: 403,
}


def _register_exception_handlers(application: FastAPI) -> None:
    """
    Register handlers translating kit-domain exceptions to HTTP errors.

    :param application: The FastAPI app to attach handlers to.
    """

    def _make_handler(
        code: int,
    ) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
        async def _handler(_request: Request, exc: Exception) -> JSONResponse:
            return JSONResponse(status_code=code, content={"detail": str(exc)})

        return _handler

    for exc_type, code in _EXCEPTION_STATUS.items():
        application.add_exception_handler(exc_type, _make_handler(code))


def create_app() -> FastAPI:
    """
    Build and return the outer FastAPI application.

    Wires the public health/well-known endpoints and the ``/api`` admin
    routers, mounts the FastMCP streamable-HTTP app at ``/kits/mcp``, and
    applies :class:`~app.auth.JWTAuthMiddleware` last so it wraps every
    route.

    :returns: Fully assembled FastAPI application.
    """
    # Invalid settings stop startup here, with pydantic's message, instead
    # of surfacing later as failing requests.
    settings = get_settings()
    telemetry.init_telemetry(settings)
    serve_metrics = (
        settings.metrics_prometheus_enabled and telemetry.prometheus_enabled()
    )
    mcp.instructions = build_mcp_instructions(
        settings, gap_enabled=_GAP_TOOLS_ENABLED
    )

    # Auth-less mode gate (QM_AUTH_DISABLED). Read from the environment directly
    # — like the dev-auth gate below — so the decision never depends on a fully
    # validated Settings object (which is exactly what auth-less mode relaxes).
    auth_disabled = os.environ.get("QM_AUTH_DISABLED", "").lower() in (
        "1",
        "true",
        "yes",
    )

    mcp_app = mcp.http_app(path="/mcp")

    @contextlib.asynccontextmanager
    async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Init the local metrics store, warm embeddings, run FastMCP lifespan.

        Composed (not replacing) so the OTEL-independent dashboard store is
        opened once at startup; a failure here never blocks the app (init is
        itself best-effort). The embedding warmup runs on a dedicated
        background thread (:func:`_start_embeddings_warmup`) that is started
        but never awaited, so startup completes — and k8s marks the pod
        Ready, and uvicorn opens its listening socket — immediately.
        ``resolve_kits`` serves lexical-only results until warmup finishes in
        the background, then picks up embeddings automatically
        (``app.embeddings.is_ready``).
        """
        try:
            local_store.init(get_settings())
        except Exception:  # noqa: BLE001 - metrics must not block startup
            logger.warning("local metrics store init skipped", exc_info=True)
        _start_embeddings_warmup()
        async with mcp_app.lifespan(app):
            yield

    # Swagger docs are enabled so the vendor media-type contract is
    # discoverable. They live under ``/api`` so the root ``/docs`` path is free
    # for the rendered documentation site (see ``app.docs_site``); both Swagger
    # paths are re-exempted from auth (``app.auth._PUBLIC_PATHS``) and the
    # User-Agent gate so they stay publicly loadable in a browser as before.
    application = FastAPI(
        title="Quartermaster MCP",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=_lifespan,
    )

    # Health probes (module-observability-healthz). /health is kept as a
    # back-compat liveness alias for existing Docker/Traefik healthchecks.
    application.add_api_route("/health", health, methods=["GET"])
    # Public, behaviour-focused changelog served to the web UI. Registered here
    # (before ``mount_webui``) so it beats the SPA history fallback; the
    # ``.json`` suffix keeps it distinct from the client-side ``/changelog``
    # route. It is public by virtue of sitting outside the protected prefixes
    # (see app.auth).
    application.add_api_route(
        "/changelog.json", changelog_json, methods=["GET"]
    )
    application.add_api_route("/livez", health_probes.livez, methods=["GET"])
    application.add_api_route("/readyz", health_probes.readyz, methods=["GET"])
    application.add_api_route(
        "/healthz", health_probes.healthz, methods=["GET"]
    )
    # OAuth discovery docs describe how to authenticate against Keycloak, so
    # they are meaningless (and read now-optional Keycloak config) in auth-less
    # mode — skip registering them so they 404 like any other unknown path.
    if not auth_disabled:
        application.add_api_route(
            "/.well-known/oauth-protected-resource",
            oauth_protected_resource_metadata,
            methods=["GET"],
        )
        application.add_api_route(
            "/.well-known/oauth-protected-resource/{path:path}",
            oauth_protected_resource_metadata_path,
            methods=["GET"],
        )
        application.add_api_route(
            "/.well-known/oauth-authorization-server",
            oauth_authorization_server_metadata,
            methods=["GET"],
        )

    # /api admin + integration + client-registration routers (protected
    # by the JWT + User-Agent middleware).
    # kits_layers must be registered before kits_admin so that the more-specific
    # /api/kits/layers/* paths are matched before /api/kits/{name}.
    application.include_router(kits_layers.router)
    application.include_router(kits_admin.router)
    # prompts_layers must be registered before prompts_admin so that the
    # more-specific /api/prompts/layers/* paths are matched before
    # /api/prompts/{name}, mirroring the kits_layers/kits_admin ordering.
    application.include_router(prompts_layers.router)
    application.include_router(prompts_admin.router)
    application.include_router(integration.router)
    application.include_router(eval_router.router)
    application.include_router(clients.router)
    application.include_router(app_tokens.router)
    application.include_router(metrics_router.router)
    application.include_router(me_router.router)
    application.include_router(roles_router.router)
    application.include_router(private_kits_router.router)
    application.include_router(private_prompts_router.router)
    application.include_router(search_router.router)

    # Dev-only auth bypass: the token-minting router is imported and mounted
    # ONLY when explicitly enabled, so /auth/dev/* is a plain 404 in
    # production. Read from the environment directly so app construction does
    # not require a fully-validated Settings object.
    if os.environ.get("QM_DEV_AUTH_ENABLED", "").lower() in (
        "1",
        "true",
        "yes",
    ):
        from app.routers import auth_dev

        application.include_router(auth_dev.router)
        logger.warning(
            "DEV AUTH ENABLED: /auth/dev/* mounted. Never set "
            "QM_DEV_AUTH_ENABLED in production."
        )

    _register_exception_handlers(application)

    # Wrap the MCP mount so the authenticated caller's identity (stashed on
    # scope["state"] by JWTAuthMiddleware) is bound to context variables in the
    # same task the tool runs in — the only reliable way to make identity
    # visible inside @mcp.tool functions (see app.mcp_identity).
    application.mount("/kits", MCPIdentityASGI(mcp_app))

    # WebDAV authoring endpoint over the kit catalog (Basic + app token,
    # enforced by JWTAuthMiddleware). Writes land on kits_root and are
    # visible to the MCP immediately (kit reads are uncached).
    mount_dav(application)

    # Prometheus pull endpoint. Mounted only when this app enables it and the
    # reader installed (the telemetry extra is present). Added before the SPA
    # fallback so it is never shadowed; secured (or left anonymous) by
    # JWTAuthMiddleware per QM_METRICS_ALLOW_ANONYMOUS.
    if serve_metrics:
        application.add_api_route("/metrics", metrics_endpoint, methods=["GET"])

    # Serve the rendered documentation site at /docs (no-op when there is no
    # build). Mounted before the SPA so the /docs sub-app is matched ahead of
    # the SPA history fallback's catch-all route.
    mount_docs(application)

    # Serve the built SPA + /config.js (no-op when there is no build). The
    # SPA fallback route is added last so it never shadows /api, /kits, the
    # well-known docs, Swagger, or the /docs site.
    mount_webui(application)

    # Middleware ORDER MATTERS: Starlette applies middleware LIFO, so the
    # LAST add_middleware call sits OUTERMOST and runs first on the way in.
    # Do not reorder (module-http-middleware-hardening). Outermost -> innermost:
    #   RequestLogging   - sets the correlation ID first so every inner log
    #                      record (incl. auth) shares it; logs every response.
    #   VersionHeader    - stamps X-Quartermaster-Version.
    #   SecurityHeaders  - sets the 3 security headers; sits outside auth so
    #                      even 401/403 responses carry them.
    #   UserAgent        - rejects unregistered non-browser clients before any
    #                      token work (clear pointer to the registration route).
    #   JWTAuth          - validates the bearer token (innermost).
    #
    # Auth-less mode (QM_AUTH_DISABLED) swaps the innermost JWT middleware for
    # NoAuthMiddleware (which stamps a synthetic local editor and does no token
    # work) and drops the User-Agent gate entirely — the two auth/auth surfaces
    # a trusted environment wants off. Everything outside stays identical.
    if auth_disabled:
        logger.warning(
            "AUTH DISABLED: all authentication and authorization are OFF "
            "(QM_AUTH_DISABLED). Every caller is a synthetic local editor. "
            "For trusted environments only — never set QM_AUTH_DISABLED in "
            "production."
        )
        application.add_middleware(NoAuthMiddleware)
    else:
        application.add_middleware(JWTAuthMiddleware)
        application.add_middleware(UserAgentMiddleware)
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(VersionHeaderMiddleware, version=app_version())
    application.add_middleware(RequestLoggingMiddleware)
    return application


app = create_app()
