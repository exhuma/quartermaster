"""
One-shot kit resolution: task description in, recommendation + content out.

``resolve_kits`` is the single server-side discovery call. It selects kits
for a task by their descriptions (:func:`app.retrieval.select_hybrid`), then
assembles the response: the recommendation, the ``always_load`` sections
inlined, and the other sections relevant to the task left for the client to
fetch on demand (ranked by :func:`app.sections.rank_sections`).

Within one MCP session (passed as ``session_id``), ``always_load`` sections
already inlined earlier are omitted from ``always_load_markdown`` and listed
under each kit's ``already_delivered`` instead (see :mod:`app.session_ledger`),
so a repeat resolve does not re-occupy the caller's context window with content
it already holds. Such a section is re-fetchable via ``get_kit`` if it was
compacted away, keeping the response self-healing. Sections the session read
as skill files (``resources/read`` on a ``skill://`` URI, see
:mod:`app.skills.provider`) count as delivered too.

Each kit also carries its ``skill`` pointer: the ``skill://`` URI of the
served major's ``SKILL.md`` and the URI and ``sha256`` digest of every file of
that skill, so a client without a session can skip what it already holds.

When retrieval finds no kit for the task, the response carries a ``gap``
block, so the agent can file the missing capability with the gap tools.
"""

from __future__ import annotations

import logging
from typing import Any

from app import embeddings, session_ledger, telemetry
from app.config import get_settings
from app.identity import current_sub
from app.kits import read_kit, read_kit_outline, resolve_effective_version
from app.notifications import gap_tools_enabled
from app.observability import local_store
from app.retrieval import select_hybrid
from app.sections import SectionRef, rank_sections, refs_from_outline
from app.skills.catalog import kit_skill_reference
from app.tokens import count_tokens, estimate_tokens_from_bytes

logger = logging.getLogger(__name__)

_MAX_GAP_TITLE_LEN = 80


def _settings_or_none() -> Any:
    """Return the settings, or ``None`` when they do not validate."""
    from pydantic import ValidationError

    try:
        return get_settings()
    except ValidationError:
        return None


def _section_embedder(settings: Any) -> Any:
    """Return the embedder that ranks sections, or ``None`` for keywords.

    ``None`` until the startup warmup is done, so a request never races it
    into a second model load.
    """
    if settings is None or not embeddings.is_ready():
        return None
    return embeddings.get_embedder(settings)


def _rank_offered(
    task: str,
    rest: list[SectionRef],
    cap: int,
    *,
    embedder: Any,
    min_score: float,
) -> list[tuple[SectionRef, float]]:
    """Pick the on-demand sections to offer for one kit: the ones relevant
    to *task*, best first, at most *cap*."""
    ranked = rank_sections(task, rest, embedder=embedder, min_score=min_score)
    return [(r, score) for r, score in ranked if score > 0][:cap]


def _section_descriptor(ref: SectionRef) -> dict[str, Any]:
    """Return the public descriptor for an on-demand (fetchable) section."""
    return {
        "id": ref.section_id,
        "title": ref.title,
        "gloss": ref.gloss,
    }


def _already_delivered_entry(kit: str, ref: SectionRef) -> dict[str, Any]:
    """Describe an ``always_load`` section suppressed as already delivered.

    Carries a self-healing pointer: the section can be re-fetched with
    ``get_kit`` if it was compacted out of the caller's context.
    """
    return {
        "id": ref.section_id,
        "title": ref.title,
        "note": (
            "Delivered earlier this session (always_load); omitted to "
            "preserve context. If it was compacted out, re-fetch with "
            f'get_kit("{kit}", sections=["{ref.section_id}"]).'
        ),
    }


def _suggest_gap_title(task: str) -> str:
    """Return a short issue-title candidate derived from *task*."""
    collapsed = " ".join(task.split())
    if len(collapsed) <= _MAX_GAP_TITLE_LEN:
        return collapsed
    return collapsed[: _MAX_GAP_TITLE_LEN - 1].rstrip() + "…"


def _dedup_ledger(
    session_id: str | None,
) -> session_ledger.SessionDeliveryLedger | None:
    """Return the session dedup ledger, or ``None`` to inline everything.

    ``None`` whenever there is no session id, dedup is disabled, or settings
    are unavailable — the resolver then behaves exactly as it did before dedup.
    """
    if not session_id:
        return None
    try:
        return session_ledger.get_ledger(get_settings())
    except Exception:
        return None


def _split_always(
    ledger: session_ledger.SessionDeliveryLedger | None,
    session_id: str | None,
    kit: str,
    version: str,
    always_ids: list[str],
) -> tuple[list[str], list[str]]:
    """Split always_load ids into (fresh, already-delivered) for the session.

    Defaults to all-fresh (inline everything) when there is no ledger or on any
    error, so dedup can never break a resolve.
    """
    if ledger is None or not always_ids:
        return always_ids, []
    try:
        return ledger.filter_already_delivered(
            session_id, kit, version, always_ids
        )
    except Exception:
        return always_ids, []


def _record_delivered(
    ledger: session_ledger.SessionDeliveryLedger | None,
    session_id: str | None,
    kit: str,
    version: str,
    fresh_ids: list[str],
) -> None:
    """Record the ids just inlined; best-effort, never raises."""
    if ledger is None or not fresh_ids:
        return
    try:
        ledger.record_delivered(session_id, kit, version, fresh_ids)
    except Exception:
        return


def _gap_block(task: str, selection: dict[str, Any]) -> dict[str, Any] | None:
    """Return the public ``gap`` field, or ``None`` when a kit was found.

    A gap is a task for which retrieval returned no kit (``always_select``
    kits do not count). With embeddings, every kit has some similarity to
    any task, so a gap is only reported when ``QM_SELECTION_MIN_SCORE``
    drops the unrelated ones.
    """
    if selection["confidence"] != "low":
        return None
    return {
        "detected": True,
        "reason": "no-catalog-match",
        "suggested_title": _suggest_gap_title(task),
        "suggested_summary": task,
        "file_hint": (
            "Call request_clarification_or_addition to file this gap."
            if gap_tools_enabled()
            else "No issue backend configured."
        ),
    }


def _pending_decisions(kits: list[dict[str, Any]]) -> list[dict[str, str]]:
    """
    List the kits whose ``version_advisory`` asks the caller for a decision.

    :param kits: The assembled kit entries of a response.
    :returns: ``[{kit, action_required}]`` in kit order; the advisory itself
        stays on the kit.
    """
    return [
        {"kit": kit["name"], "action_required": advisory["action_required"]}
        for kit in kits
        if (advisory := kit.get("version_advisory"))
        and advisory.get("action_required")
    ]


def empty_task_result() -> dict[str, Any]:
    """
    Return the response for a task that is empty after clarification.

    It has the full shape of a :func:`resolve_kits` result with nothing
    selected, so a caller handles it like any other response.

    :returns: An empty resolve result (no engine ran).
    """
    return {
        "engine": None,
        "confidence": "low",
        "coverage": 0.0,
        "broadening_recommended": False,
        "kits": [],
        "requires_tools": [],
        "pending_decisions": [],
        "warnings": [],
        "gap": None,
    }


def resolve_kits(
    *,
    task: str,
    broaden: bool = False,
    limit: int = 8,
    max_sections_per_kit: int = 8,
    pins: dict[str, str] | None = None,
    project_id: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """
    Resolve a natural-language task to recommended kits and content.

    :param task: Natural-language description of the work to be done. It
        selects the kits and ranks their on-demand sections.
    :param broaden: Ignore the ``QM_SELECTION_MIN_SCORE`` floor.
    :param limit: Maximum number of retrieved kits to return. Kits marked
        ``always_select`` in their manifest are appended after this cut, so
        the response may contain more than *limit* kits.
    :param max_sections_per_kit: Cap on non-``always_load`` sections offered
        for on-demand fetch per kit.
    :param pins: The caller's per-kit major-version pins. A pinned kit is
        inlined at its pinned major; other kits follow
        :func:`~app.kits.resolve_effective_version` (profile pin, then the
        unpinned policy, with a ``version_advisory`` when served below
        latest).
    :param project_id: Optional stable label grouping the caller's calls,
        recorded with adoption telemetry only.
    :param session_id: The caller's MCP session id. When present (and dedup is
        enabled), ``always_load`` sections already inlined in this session are
        omitted and listed under ``already_delivered`` instead. ``None`` (e.g.
        the eval runner or a client without a session) inlines everything.
    :returns: The response described in this module's docstring.
    :raises ValueError: If *task* is empty.
    """
    pins = pins or {}
    task = (task or "").strip()
    if not task:
        raise ValueError("task must not be empty")

    settings = _settings_or_none()
    with telemetry.span("resolve.select") as select_span:
        engine, selection = select_hybrid(
            task, limit=limit, broaden=broaden, settings=settings
        )
        telemetry.set_attrs(
            select_span,
            {
                "engine": engine,
                "candidates": len(selection["candidates"]),
                "confidence": selection["confidence"],
            },
        )

    gap = _gap_block(task, selection)
    if gap is not None:
        telemetry.record_gap_detected()

    embedder = _section_embedder(settings)
    min_score = getattr(settings, "embeddings_min_score", 0.30)

    # Session-scoped dedup ledger (or None → inline everything, as before).
    dedup_ledger = _dedup_ledger(session_id)

    kits_out: list[dict[str, Any]] = []
    total_delivered = 0
    total_offered = 0
    total_suppressed = 0
    # Per-kit deliveries for the OTEL-independent local store, recorded once
    # after the loop so the "delivered together" set is kept for co-occurrence.
    local_deliveries: list[tuple[str, str, int]] = []
    with telemetry.span("resolve.assemble") as assemble_span:
        for candidate in selection["candidates"]:
            name = candidate["name"]
            # Serve the pinned major (or the unpinned policy's pick for a
            # multi-version kit) and describe/rank that version's sections.
            version, advisory, pinned = resolve_effective_version(
                name, pin=pins.get(name)
            )
            outline = read_kit_outline(name, version)
            refs = refs_from_outline(name, outline)
            always = [r for r in refs if r.always_load]
            rest = [r for r in refs if not r.always_load]

            relevant = _rank_offered(
                task,
                rest,
                max_sections_per_kit,
                embedder=embedder,
                min_score=min_score,
            )

            # Inline only the always_load sections not already delivered this
            # session; the rest are surfaced as re-fetchable pointers.
            always_ids = [r.section_id for r in always]
            fresh_ids, already_ids = _split_always(
                dedup_ledger, session_id, name, version, always_ids
            )

            markdown = (
                read_kit(name, version, sections=fresh_ids) if fresh_ids else ""
            )
            # Record only what was actually inlined, so a section can be
            # suppressed later only if it was delivered at least once here.
            _record_delivered(
                dedup_ledger, session_id, name, version, fresh_ids
            )

            offered_ids = [r.section_id for r, _ in relevant]
            fetch_on_demand = [_section_descriptor(r) for r, _ in relevant]
            already_refs = [
                r for r in always if r.section_id in set(already_ids)
            ]
            delivered_tokens = count_tokens(markdown) if markdown else 0
            # Offered and suppressed sections are not read here, so size them
            # from the known byte counts rather than re-reading them.
            offered_tokens = sum(
                estimate_tokens_from_bytes(r.bytes) for r, _ in relevant
            )
            suppressed_tokens = sum(
                estimate_tokens_from_bytes(r.bytes) for r in already_refs
            )
            total_delivered += delivered_tokens
            total_offered += offered_tokens
            total_suppressed += suppressed_tokens
            # Always emit an "inlined" row (even at 0 tokens): a kit whose
            # always_load was fully suppressed is still in the caller's context,
            # so it must still count for co-occurrence and per-user memory.
            telemetry.record_kit_delivery(
                kit=name,
                disposition="inlined",
                tokens=delivered_tokens,
                section_ids=fresh_ids,
            )
            local_deliveries.append((name, "inlined", delivered_tokens))
            if offered_ids:
                telemetry.record_kit_delivery(
                    kit=name,
                    disposition="offered",
                    tokens=offered_tokens,
                    section_ids=offered_ids,
                )
                local_deliveries.append((name, "offered", offered_tokens))
            if already_ids:
                telemetry.record_kit_delivery(
                    kit=name,
                    disposition="suppressed",
                    tokens=suppressed_tokens,
                    section_ids=already_ids,
                )
                local_deliveries.append((name, "suppressed", suppressed_tokens))

            kit_out = {
                "name": name,
                "version": version,
                "score": candidate["score"],
                "confidence": candidate["confidence"],
                "reasons": candidate["reasons"],
                "summary": outline["summary"],
                "always_load_markdown": markdown,
                "fetch_on_demand": fetch_on_demand,
            }
            if candidate.get("requires_tools"):
                kit_out["requires_tools"] = candidate["requires_tools"]
            # The same kit major as an MCP skill: its SKILL.md URI and every
            # file's digest, so a skills-aware client can read (or skip
            # what it already holds) without get_kit.
            skill_ref = kit_skill_reference(name, version)
            if skill_ref is not None:
                kit_out["skill"] = skill_ref
            if already_refs:
                kit_out["already_delivered"] = [
                    _already_delivered_entry(name, r) for r in already_refs
                ]
            if advisory is not None:
                kit_out["version_advisory"] = advisory
            kits_out.append(kit_out)

            local_store.record_kit_version_use(
                kit=name,
                version=version,
                pinned=pinned,
                advisory_shown=advisory is not None,
                subject=current_sub(),
                project_id=project_id,
            )
        telemetry.set_attrs(
            assemble_span,
            {
                "kits": len(kits_out),
                "delivered_tokens": total_delivered,
                "offered_tokens": total_offered,
                "suppressed_tokens": total_suppressed,
            },
        )

    telemetry.record_resolve(
        engine=engine,
        confidence=selection["confidence"],
        coverage=selection["coverage"],
        broadening_recommended=selection["broadening_recommended"],
        delivered_tokens=total_delivered,
        offered_tokens=total_offered,
        suppressed_tokens=total_suppressed,
    )
    # Mirror into the OTEL-independent local store so the in-app Metrics
    # dashboard has data even when OTLP export is broken/unconfigured. Also
    # attributes the resolve to the authenticated caller (when present) —
    # never a delivery-blocking dependency.
    local_store.record_resolve(
        engine=engine,
        confidence=selection["confidence"],
        coverage=selection["coverage"],
        broadening=selection["broadening_recommended"],
        deliveries=local_deliveries,
        delivered_tokens=total_delivered,
        offered_tokens=total_offered,
        suppressed_tokens=total_suppressed,
        subject=current_sub(),
        project_id=project_id,
    )
    local_store.maybe_snapshot_catalog()

    return {
        "engine": engine,
        "confidence": selection["confidence"],
        "coverage": selection["coverage"],
        "broadening_recommended": selection["broadening_recommended"],
        "kits": kits_out,
        "requires_tools": sorted(
            {t for kit in kits_out for t in kit.get("requires_tools", [])}
        ),
        "pending_decisions": _pending_decisions(kits_out),
        "warnings": selection["warnings"],
        "gap": gap,
    }
