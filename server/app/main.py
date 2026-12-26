"""FastAPI + FastMCP application entry point.

Outer FastAPI application that:

- Exposes a public ``GET /health`` liveness probe.
- Exposes a public ``GET /.well-known/oauth-protected-resource``
  metadata document (RFC 9728) so that OAuth-aware clients such as
  VS Code can discover the authorization server automatically.
- Mounts a FastMCP streamable-HTTP endpoint at ``/kits/mcp`` with the
  kit tools ``resolve_kits`` (the discovery entry point), ``get_kit``,
  ``search_kit_content`` and ``compare_kit_versions``; ``evaluate_catalog``;
  the canned-prompt tools ``list_prompts``/``get_prompt``; and the
  prompts-catalog tools (``list_catalog_prompts`` and friends). The gap
  tools ``check_existing_gap_issue`` / ``request_clarification_or_addition``
  are registered only when a maintainer-notification backend (GitHub or
  GitLab) is configured. Every kit
  major is also served as an MCP skill (``skill://v<N>/<kit>/``), and the
  catalog prompts as native MCP prompts. The mount ships server-level
  ``instructions`` (see :data:`MCP_INSTRUCTIONS`); clients receive them in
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
import json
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
from fastmcp.skills.provider import SkillCatalogProvider
from mcp.types import ToolAnnotations
from pydantic import ValidationError

logger = logging.getLogger(__name__)

from app import conversation, selection_metrics, telemetry
from app import health as health_probes
from app.auth import JWTAuthMiddleware, NoAuthMiddleware
from app.authz import AccessDeniedError, PrivateKitAccessError
from app.catalog.mcp_prompts_provider import PromptsCatalogProvider
from app.changelog import load_changelog_json
from app.clarification import (
    EMPTY_TASK_QUESTION,
    NO_MATCH_QUESTION,
    no_kit_matched,
)
from app.config import Settings, get_settings
from app.dav.webdav_app import mount_dav
from app.docs_site import mount_docs
from app.eval.jobs import EvalJobNotFoundError
from app.identity import current_sub
from app.identity_middleware import IdentityMiddleware
from app.kits import (
    BrokenKitError,
    CatalogRulesWriteError,
    KitConflictError,
    KitLayerNotFoundError,
    KitLayerReadonlyError,
    KitNotFoundError,
    KitSectionNotFoundError,
    KitValidationError,
    KitVersionNotFoundError,
    TeamNotFoundError,
    find_kit,
    read_kit,
    read_kit_files,
    read_kit_outline,
    resolve_effective_version,
    search_catalog,
    visible_catalog,
)
from app.kits import (
    compare_kit_versions as _compare_kit_versions,
)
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
from app.oidc import IDPUnavailableError, provider_metadata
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
from app.resolver import (
    empty_task_result,
    pending_clarification,
    slim_response,
)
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
    offers as offers_router,
)
from app.routers import (
    private_kits as private_kits_router,
)
from app.routers import (
    private_prompts as private_prompts_router,
)
from app.routers import (
    search as search_router,
)
from app.routers import (
    teams as teams_router,
)
from app.services import prompt_catalog_service as prompt_catalog_svc
from app.skills.catalog import link_search_results
from app.skills.guide import guide_skill
from app.skills.provider import KitSkillProvider
from app.storage import app_tokens as app_tokens_store
from app.storage.kit_writes import KitPathError
from app.storage.prompt_writes import PromptPathError
from app.telemetry import ContextSource
from app.templating import load_asset
from app.tokens import count_tokens
from app.user_agent import UserAgentMiddleware
from app.version import app_version
from app.visibility import VisibleCatalog
from app.webui import mount_webui

# ---------------------------------------------------------------------------
# MCP server
# ---------------------------------------------------------------------------

# Claude Code cuts the instructions of a server after 4096 characters, so the
# whole string stays below that. Details belong in the using-quartermaster
# guide (app/assets/prompts/using-quartermaster.md).
_INSTRUCTIONS_BODY = load_asset("text", "mcp-instructions.md")

# Appended only when the gap-request tools are registered (i.e. a maintainer
# notification backend is configured). When they are not, the agent must not
# be told to call tools that do not exist.
_INSTRUCTIONS_GAP_SENTENCE = (
    "If the task needs a capability no kit covers, call "
    "`check_existing_gap_issue` and then `request_clarification_or_addition` "
    "to file a gap."
)


def _build_mcp_instructions(*, gap_enabled: bool) -> str:
    """Assemble the server-level MCP instructions.

    The gap-filing sentence is included only when *gap_enabled* is true, so
    the instructions never reference tools that are not registered.
    """
    if not gap_enabled:
        return _INSTRUCTIONS_BODY
    return f"{_INSTRUCTIONS_BODY}\n{_INSTRUCTIONS_GAP_SENTENCE}\n"


class InstructionsFileError(RuntimeError):
    """``QM_MCP_INSTRUCTIONS_FILE`` points at a file that cannot be served."""


def build_mcp_instructions(settings: Settings, *, gap_enabled: bool) -> str:
    """
    Return the MCP instructions for *settings*.

    When ``QM_MCP_INSTRUCTIONS_FILE`` is set its content is served verbatim
    as the whole string (the operator owns it, including any gap-tools
    hint). Otherwise the bundled text plus the conditional closing sentence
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
    configured environment so it is safe to call at import time: when the
    required settings are absent (e.g. during test collection) the gap tools
    are simply treated as disabled.
    """
    try:
        settings = get_settings()
    except ValidationError:
        return False
    return gap_tools_enabled(settings)


def _warm_embeddings() -> None:
    """Eagerly warm the embedding model in the background (best-effort).

    Moves the fastembed model load + kit-document embedding off the first
    ``resolve_kits`` request (the cold start that otherwise times out in a
    fresh pod) and onto a dedicated startup thread (see
    :func:`_start_embeddings_warmup`). Any failure is swallowed: the resolver
    still selects kits by keyword at request time, so a cold or missing
    model must never block the app from starting or serving traffic.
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

# For the tools that only read: they change no kit, prompt, file or issue,
# so a client may run them without asking first (Claude Code's plan mode
# asks before every MCP tool without this hint). The usage telemetry and
# session ledger they update are bookkeeping, not changes to approve.
_READ_ONLY = ToolAnnotations(read_only_hint=True)


@mcp.tool(annotations=_READ_ONLY)
def search_kit_content(query: str, limit: int = 8) -> dict:
    """
    Free-text search across kit metadata and instruction content.

    Complements ``resolve_kits``, which matches a task against kit
    descriptions, for literal-phrase lookups — e.g. finding which kit
    documents a specific config key, error message, or code pattern.
    Searches kit name, summary, applicability fields, and every section's
    title/gloss/body.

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


@mcp.tool(annotations=_READ_ONLY)
def list_prompts() -> list[dict]:
    """
    List canned MCP usage prompts.

    :returns: Prompt descriptors with ``name``, ``title``, ``intent``,
        and ``prompt_template``.
    """
    return _list_canned_prompts()


@mcp.tool(annotations=_READ_ONLY)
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


@mcp.tool(annotations=_READ_ONLY)
async def evaluate_catalog(cases: str = "all", limit: int = 0) -> dict:
    """
    Evaluate how well THIS instance's kit catalog resolves.

    Runs the resolution-eval corpus (one probe per kit major, plus any
    author-supplied ``eval-cases.yaml`` at the catalog root) through the
    in-process kit selection and returns a scored report: failing cases and
    cross-kit interference (a kit out-ranking another on its own probe). Use
    this for a deployed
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

# The guide on using this server, at skill://using-quartermaster/. Unlike the
# kits it is always listed, whatever QM_SKILLS_LISTING says.
mcp.add_provider(SkillCatalogProvider([guide_skill()]))


# Gap-filing tools. Defined unconditionally but only registered with the MCP
# when a notification backend is configured (see the registration block
# below), so a self-hosted instance with no backend credentials never
# exposes — or reaches out to — GitHub/GitLab at all.
def check_existing_gap_issue(
    title: str,
    summary: str,
    missing_tools: list[str] | None = None,
    details: str | None = None,
) -> dict:
    """
    Check whether a matching gap issue already exists.

    Use this before ``request_clarification_or_addition`` to avoid
    creating duplicate issues for the same gap.

    :param title: Short request title.
    :param summary: Short problem summary.
    :param missing_tools: Optional missing MCP capability names.
    :param details: Optional free-form details.
    :returns: Match status and existing issue metadata when found.
    :raises ValueError: If required fields are empty or the backend
        search fails.
    """
    return _check_existing_kit_extension_issue(
        title=title,
        summary=summary,
        missing_tools=missing_tools,
        details=details,
    )


def request_clarification_or_addition(
    title: str,
    summary: str,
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
        missing_tools=missing_tools,
        details=details,
    )


# Only expose the gap tools when a notification backend is configured.
# Otherwise they are not registered at all — the agent never sees them and
# the server makes no outbound calls (suitable for fully self-hosted /
# air-gapped installs).
if _GAP_TOOLS_ENABLED:
    mcp.tool(check_existing_gap_issue, annotations=_READ_ONLY)
    mcp.tool(request_clarification_or_addition)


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


@mcp.tool(annotations=_READ_ONLY)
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


@mcp.tool(annotations=_READ_ONLY)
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


def _settings_or_none() -> Any:
    """Return the Settings singleton, or ``None`` if config is incomplete."""
    try:
        return get_settings()
    except ValidationError:
        return None


async def _resolve_once(
    task: str,
    *,
    limit: int,
    max_sections_per_kit: int,
    pins: dict[str, str] | None = None,
    project_id: str | None = None,
    session_id: str | None = None,
    context: str | None = None,
) -> dict:
    """
    Run one resolution in a worker thread.

    The synchronous resolver (and its blocking LLM/embedding/file I/O) runs
    in a worker thread so this async path never stalls the event loop.
    """
    return await asyncio.to_thread(
        _resolve_kits,
        task=task,
        limit=limit,
        max_sections_per_kit=max_sections_per_kit,
        pins=pins,
        project_id=project_id,
        session_id=session_id,
        context=context,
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
    "1. Selection — name the selection engine (hybrid / bm25, with +rerank "
    "when an LLM reordered the kits) and each kit's retrieval reasons. "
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


def _build_diagnostics(
    result: dict, *, clarification_used: bool, context_source: ContextSource
) -> dict:
    """
    Assemble the ``_diagnostics`` metadata block from a resolve *result*.

    All values are already present in the resolver's return dict; this only
    reshapes them for human evaluation and appends the report directive.

    :param result: The finalised resolve result (post-elicitation).
    :param clarification_used: Whether an elicitation round refined the task.
    :param context_source: ``agent`` when the agent passed a context, else
        ``none``.
    :returns: The diagnostics block to attach under ``result["_diagnostics"]``.
    """
    return {
        "engine": result.get("engine"),
        "clarification_used": clarification_used,
        "context_source": context_source,
        "context_filter": result.get("context_filter", "none"),
        "domains": result.get("domains", []),
        "kit_scores": [
            {
                "name": kit["name"],
                "score": kit["score"],
                "confidence": kit["confidence"],
                "reasons": kit["reasons"],
            }
            for kit in result.get("kits", [])
        ],
        "candidates": result.get("candidates"),
        "rerank": result.get("rerank"),
        "coverage": result.get("coverage"),
        "selection_confidence": result.get("confidence"),
        "report_instruction": _REPORT_INSTRUCTION,
    }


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


@mcp.tool(annotations=_READ_ONLY)
async def resolve_kits(
    task: str,
    context: str | None = None,
    limit: int = 8,
    max_sections_per_kit: int = 8,
    include_diagnostics: bool = False,
    pins: dict[str, str] | None = None,
    project_id: str | None = None,
    interactive: bool = True,
    session_id: str | None = None,
    ctx: Context | None = None,
) -> dict:
    """
    Resolve a free-text task to ranked kits, the best one inlined.

    **Call this before you start, plan or change anything**, in any field of
    work: it returns the guidance (kits) that applies to the task. Describe
    the task and the server selects the kits whose descriptions match it, best
    first. The first kit
    comes with its ``always_load`` sections inlined and its other relevant
    sections listed under ``fetch_on_demand``. Every other kit is a pointer:
    when the work reaches it, read its ``skill`` (the ``SKILL.md`` holds its
    core sections and links the rest), or call ``get_kit(name)`` if your
    client cannot read resources. Read every kit marked ``mandatory``
    once per conversation: it applies to every task within the context.
    ``next_step`` names the kits you have not loaded yet. Pass the
    ``session_id`` you get to all later calls of this conversation.

    When ``confidence`` is ``"low"``, probably no kit applies: the kits are
    listed but none is inlined. Judge from the descriptions and load one only
    if it fits the task; otherwise carry on without a kit.

    Pass *context* with every call: it leaves out the kits made for other
    work than this one. When the response has ``unsure_by_context``, the
    server could not tell: skip the kits with ``only_for``, mandatory ones
    too, if your work is in none of the fields they name.

    Re-call this whenever the work changes shape — a new change/plan request, a
    new subsystem or aspect, a direction shift, or right after a context
    compaction — not just once per session. This is a standing behavior that
    decays without harness enforcement.

    Kits are retrieved by keyword and embedding similarity to their
    descriptions and, when the server has an LLM configured, reranked by it;
    the ``engine`` field (under *include_diagnostics*) reports which ran.

    :param task: Natural-language description of the work to be done. An
        empty task is not an error: the response carries no kits and a
        ``needs_clarification`` with reason ``"empty_task"``.
    :param context: One or two sentences on the work this task belongs to:
        what it is about, who it is for and its field, e.g. "Web shop of a
        small bakery, Python backend, for its customers." or "Planning meals
        for a private household." Take it from the conversation or the
        project (a ``Context:`` line in AGENTS.md or your system prompt, if
        there is one), not from the user's job: a programmer may be asking
        about a holiday. Name the field even when it seems obvious. Kits made
        for other fields, mandatory ones included, are left out; leaving
        *context* out offers every kit and, once per conversation, returns a
        ``needs_clarification`` with reason ``"no_context"``.
    :param limit: Maximum number of retrieved kits to return. Mandatory
        kits (``mandatory`` in the ``catalog.toml`` of a company-wide layer
        or of one of the user's teams) are appended after this cut and
        flagged ``mandatory``, so the response may
        contain more than *limit* kits.
    :param max_sections_per_kit: Cap on non-``always_load`` sections offered
        for on-demand fetching from the inlined kit.
    :param include_diagnostics: When true, attach a ``_diagnostics`` block
        (selection engine, per-kit scores and retrieval reasons, whether a
        clarification round ran) plus a directive asking the agent to report
        Quartermaster's impact after the task. Off by default.
    :param pins: Per-kit major-version pins (``{"module-auth-oidc": "v2"}``),
        from wherever your pins come from: your system prompt, or a repo's
        ``.quartermaster.toml`` when you work in one. A pinned kit is served
        at that major. An unpinned kit is served per the server's policy (by
        default its newest major). The server never stores pins.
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
    :param session_id: The ``session_id`` an earlier response of this tool
        gave you in this conversation. Leave it out on your first call; never
        make one up, and do not hand yours to a subagent, which starts its
        own. With it the server knows what you were already sent.
    :returns: A lean ``{confidence, kits, requires_tools, version_report,
        needs_clarification, warnings, gap, session_id, next_step}``, plus
        ``left_out_by_context``
        when your *context* left kits out and ``unsure_by_context`` when it
        fits a field only just. *confidence* is ``"low"`` when
        the listed kits probably do not apply or no kit matched the task,
        else ``"medium"``.
        *session_id* identifies this conversation; it is missing when the
        deployment keeps no record of them. *next_step* names the kits you
        have not loaded in it, those to load now first.
        ``requires_tools`` is the sorted union of the opaque tool IDs the
        selected kits need (the platform maps them to its own tools), and a
        kit that needs tools repeats its own under ``requires_tools``.
        ``needs_clarification`` is ``null`` when nothing is open, else
        ``{reason, question}``: *reason* is ``"empty_task"``,
        ``"no_match"`` (no kit matched) or ``"no_context"``, *question* a
        suggested question for the user; answer it by calling again with the
        task plus the user's answer. ``"no_context"`` means you passed no
        *context*: the kits are still returned, it comes once per
        conversation and its *question* is an instruction for you, not a
        question for the user.
        ``left_out_by_context`` is ``{domains, hint}``: by field, how many
        ``kits`` your context left out and how many of them are
        ``mandatory``. Nothing is wrong when the work is not in one of those
        fields, also when no kit is left; otherwise call again with a
        context that names the field.
        ``unsure_by_context`` is ``{domains, hint}``: the fields your context
        may or may not belong to. The kits made for them carry ``only_for``
        (their fields) and are not inlined; you decide whether they apply.
        ``version_report`` is ``null`` unless a kit has a ``version_note``
        (a newer major exists), then how to report it to the user. ``gap`` is
        ``null`` unless the catalog lacks a kit, then ``{detected, reason,
        suggested_title, suggested_summary, file_hint}``. Each kit carries
        ``name``, ``version``, ``description`` and ``skill`` (the
        ``skill://`` URI of the served major's ``SKILL.md``, readable with
        ``resources/read``;
        ``skills/get`` lists its files with digests), plus
        ``mandatory: true``, ``only_for``, ``requires_tools`` and
        ``version_note`` when they apply. Unless *confidence* is
        ``"low"`` or it has ``only_for``, the first kit also carries
        ``always_load_markdown`` and ``fetch_on_demand``
        (``[{id, title}]``; fetch with ``get_kit(name, sections=[id])`` or
        the skill file ``<id>.md``). ``always_load`` sections this
        conversation already got from ``resolve_kits`` or ``get_kit`` are
        omitted from ``always_load_markdown`` and their ids listed under
        ``already_delivered`` — re-fetch one with ``get_kit`` if it is no
        longer in your context. When *include_diagnostics* is set, the response
        also carries ``_diagnostics`` and the diagnostic fields (``engine``,
        ``candidates``, ``rerank``, ``coverage``, ``context_filter`` (whether
        the context was judged; ``skipped`` without embeddings, when every kit
        stays), the matched ``domains``, per-kit
        ``score``/``confidence``/``reasons``).
    """
    can_elicit = _may_elicit(ctx, interactive=interactive)
    session_id = conversation.continue_or_start(session_id)

    # The context text selects and reranks only; like the task it is never
    # logged or stored.
    context = (context or "").strip() or None
    context_source: ContextSource = "agent" if context else "none"

    task = (task or "").strip()
    if not task and can_elicit:
        task = await _elicit_text(ctx, EMPTY_TASK_QUESTION) or ""

    clarification_used = False
    if not task:
        result = empty_task_result()
    else:
        result = await _resolve_once(
            task,
            limit=limit,
            max_sections_per_kit=max_sections_per_kit,
            pins=pins,
            project_id=project_id,
            session_id=session_id,
            context=context,
        )
        # One clarification round when nothing matched: ask for detail, then
        # re-resolve with the enriched task. Declining keeps the first
        # result.
        if can_elicit and no_kit_matched(result):
            extra = await _elicit_text(ctx, NO_MATCH_QUESTION)
            if extra:
                clarification_used = True
                result = await _resolve_once(
                    f"{task}\n{extra}",
                    limit=limit,
                    max_sections_per_kit=max_sections_per_kit,
                    pins=pins,
                    project_id=project_id,
                    session_id=session_id,
                    context=context,
                )

    # Whatever is still open is returned as data, so a caller that could not
    # be asked (or declined) can act on it or route it to a human.
    result["needs_clarification"] = pending_clarification(
        result,
        task_given=bool(task),
        session_id=session_id,
        context=context,
    )
    if session_id is not None:
        result["session_id"] = session_id
    result["next_step"] = conversation.next_step(result["kits"], session_id)

    # Full detail on request; otherwise strip the diagnostics-only fields so
    # the default payload stays lean (all values remain available under
    # include_diagnostics). _build_diagnostics must run on the full result.
    if include_diagnostics:
        payload = {
            **result,
            "_diagnostics": _build_diagnostics(
                result,
                clarification_used=clarification_used,
                context_source=context_source,
            ),
        }
    else:
        payload = slim_response(result)
    selection_metrics.record_resolve(
        result,
        response_tokens=count_tokens(json.dumps(payload)),
        session_id=mcp_session_id(ctx),
        conversation=session_id,
        context=context,
    )
    return payload


def _kit_file_text(
    name: str, version: str, file: str, catalog: VisibleCatalog
) -> str:
    """Return the text of one file of a kit, for ``get_kit``."""
    files = read_kit_files(name, version, catalog)
    if file not in files:
        raise ValueError(
            f"Kit {name!r} has no file {file!r}. "
            f"Files: {', '.join(files) or 'none'}"
        )
    try:
        return files[file].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"{file!r} is not text: read it as a resource"
        ) from exc


@mcp.tool(annotations=_READ_ONLY)
def get_kit(
    name: str,
    version: str | None = None,
    sections: list[str] | None = None,
    pin: str | None = None,
    project_id: str | None = None,
    session_id: str | None = None,
    file: str | None = None,
    ctx: Context | None = None,
) -> str:
    """
    Return instruction content for the named kit.

    The fallback for clients that cannot read the kit's skill files
    (``skill://…`` resources, listed under each ``resolve_kits`` kit):
    load the kit identified by *name* (as returned by ``resolve_kits`` or
    ``search_kit_content``) and return its Markdown text.

    Prefer loading only what the current step needs: pass *sections* with
    the ids ``resolve_kits`` lists under ``fetch_on_demand`` or
    ``already_delivered``, or ``search_kit_content`` under ``sections``.
    Omit *sections* to get the complete instructions.

    A kit may name a file of its own, such as ``scripts/check.py``. Read it
    as a resource next to the kit's ``SKILL.md``: your client may save it, so
    that you can copy it. Pass *file* here only if you cannot read resources.

    Pass *pin* (your pin for this kit, from your system prompt or a repo's
    ``.quartermaster.toml``) so a kit that has shipped a breaking change
    keeps returning the major you follow. Without a pin or explicit
    *version*, a multi-version kit is served per the server's policy (by
    default its newest major).

    :param name: Kit name, e.g. ``stack-fastapi-vuetify`` or
        ``module-auth-local``, or ``team/name`` for a team's kit.
    :param version: Explicit major version override, e.g. ``"v1"``.
    :param sections: Optional section ids (see above). When omitted, the
        full instructions are returned.
    :param pin: Your pin for this kit, if any, e.g. ``"v2"``.
    :param project_id: Optional stable label grouping your calls, used
        only for adoption telemetry.
    :param session_id: The ``session_id`` that ``resolve_kits`` gave you in
        this conversation.
    :param file: Path of one file of the kit, to get its text instead of
        any section.
    :returns: UTF-8 Markdown for the requested sections (or the whole
        kit when *sections* is omitted), or the text of *file*.
    :raises ValueError: If *name* does not match any known kit, if
        *version* is not available, or if a section id or *file* is unknown.
    """
    try:
        catalog = visible_catalog()
        kit = find_kit(name, catalog)
        served, _note, pinned = resolve_effective_version(
            name, version=version, pin=pin, subject=catalog
        )
        if file is not None:
            return _kit_file_text(name, served, file, catalog)
        markdown = read_kit(name, served, sections, subject=catalog)
    except KitNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    except KitVersionNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    except KitSectionNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    session_id = conversation.known(session_id)
    if session_id is not None:
        outline = read_kit_outline(name, served, subject=catalog)
        conversation.record_opened(
            session_id,
            kit.key,
            served,
            sections or [s["id"] for s in outline["sections"]],
        )
    selection_metrics.record_fetch(
        kit=kit.key,
        version=served,
        via="get_kit",
        session_id=mcp_session_id(ctx),
        conversation=session_id,
        section_ids=sections or [],
    )
    local_store.record_kit_version_use(
        kit=kit.key,
        version=served,
        pinned=pinned,
        advisory_shown=False,
        subject=current_sub(),
        project_id=project_id,
    )
    return markdown


@mcp.tool(annotations=_READ_ONLY)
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

    :param name: Kit name, e.g. ``module-auth-oidc``, or ``team/name``.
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
            "authorization_servers": [settings.oidc_issuer],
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
            "authorization_servers": [settings.oidc_issuer],
            "bearer_methods_supported": ["header"],
            "scopes_supported": settings.oauth_scopes,
        },
        headers={"Cache-Control": "no-store"},
    )


def oauth_authorization_server_metadata() -> JSONResponse:
    """
    OAuth 2.0 Authorization Server Metadata (RFC 8414).

    Some OAuth clients (including VS Code's MCP integration) discover
    the authorization server by fetching this document from the
    resource server's origin before following the RFC 9728 chain.
    This document advertises the identity provider's endpoints directly,
    so clients redirect the browser there without any proxy. It names no
    registration endpoint: clients bring a preconfigured client id.

    No authentication is required to fetch this document.

    :returns: RFC 8414-compliant JSON metadata document, or ``503`` while
        the identity provider's own metadata cannot be fetched.
    """
    settings = get_settings()
    try:
        provider = provider_metadata(settings)
    except IDPUnavailableError as exc:
        logger.warning("OAuth metadata unavailable: %s", exc)
        return JSONResponse(
            {"detail": "Identity provider temporarily unavailable"},
            status_code=503,
        )
    return JSONResponse(
        {
            # issuer MUST match this server's origin per RFC 8414 §3.3, not
            # the provider's issuer, which tokens are validated against.
            "issuer": settings.server_origin,
            "authorization_endpoint": provider.authorization_endpoint,
            "token_endpoint": provider.token_endpoint,
            "jwks_uri": provider.jwks_uri,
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
    AccessDeniedError: 403,
    PrivateKitAccessError: 404,
    KitNotFoundError: 404,
    KitVersionNotFoundError: 404,
    KitSectionNotFoundError: 404,
    KitLayerNotFoundError: 404,
    KitConflictError: 409,
    BrokenKitError: 409,
    KitValidationError: 422,
    CatalogRulesWriteError: 500,
    TeamNotFoundError: 404,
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
        ``resolve_kits`` selects by keyword only until warmup finishes in
        the background, then picks up embeddings automatically
        (``app.embeddings.is_ready``).
        """
        try:
            local_store.init(get_settings())
        except Exception:  # noqa: BLE001 - metrics must not block startup
            logger.warning("local metrics store init skipped", exc_info=True)
        try:
            app_tokens_store.start_absence_period(
                get_settings().app_tokens_path
            )
        except (OSError, ValueError):
            logger.exception(
                "Could not update the app tokens; older ones stay rejected"
            )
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
    # OAuth discovery docs describe how to authenticate against the identity
    # provider, so they are meaningless (and read now-optional OIDC config) in
    # auth-less mode — skip registering them so they 404 like any other unknown
    # path.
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
    application.include_router(private_kits_router.router)
    application.include_router(private_prompts_router.router)
    application.include_router(search_router.router)
    application.include_router(teams_router.router)
    application.include_router(offers_router.router)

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

    application.mount("/kits", mcp_app)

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
    #   JWTAuth          - validates the bearer token.
    #   Identity         - innermost: binds the caller JWTAuth found to context
    #                      variables, in the task that runs the application
    #                      (see app.identity_middleware).
    #
    # Auth-less mode (QM_AUTH_DISABLED) swaps the JWT middleware for
    # NoAuthMiddleware (which stamps a synthetic local operator holding every
    # role and does no token work) and drops the User-Agent gate entirely —
    # the two auth/auth surfaces a trusted environment wants off. Everything
    # outside stays identical.
    application.add_middleware(IdentityMiddleware)
    if auth_disabled:
        logger.warning(
            "AUTH DISABLED: all authentication and authorization are OFF "
            "(QM_AUTH_DISABLED). Every caller has full access. "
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
