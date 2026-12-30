"""
One-shot kit resolution: task description in, recommendation + content out.

``resolve_kits`` is the single server-side discovery call. It selects kits
for a task by their descriptions (:func:`app.retrieval.select_hybrid`) and
answers within a small token budget:

- every kit carries ``name``, ``version``, ``description`` and ``skill``
  (the ``skill://`` URI of the served major's ``SKILL.md``), plus
  ``requires_tools``, ``version_note`` and ``mandatory`` when they
  apply. That is all the agent needs to fetch the kit when the work reaches
  it: the ``SKILL.md`` holds the ``always_load`` sections and links the rest,
  and ``get_kit`` serves the same text to clients without resources.
- only the top :data:`INLINE_KITS` retrieved kits also carry their
  ``always_load`` sections inline (``always_load_markdown``) and the ids and
  titles of their other sections relevant to the task (``fetch_on_demand``,
  ranked by :func:`app.sections.rank_sections`).

Mandatory kits (flagged ``mandatory``) come after the ``limit`` cut as
plain entries: they are named in every response but never inlined, unless
retrieval ranks them first.

When even the best kit is hardly similar to the task (``confidence`` is
``low``), the kits are listed but none is inlined: the agent judges from their
descriptions whether one applies.

Within one conversation (passed as ``session_id``, see
:mod:`app.conversation`), ``always_load`` sections the agent already got from
here or from ``get_kit`` are omitted from ``always_load_markdown`` and their
ids listed under ``already_delivered`` instead (:mod:`app.session_ledger`).

When retrieval finds no kit for the task, the response carries a ``gap``
block, so the agent can file the missing capability with the gap tools. Who
has no kits at all gets no gap, but ``no_kits``: why that is, and what the user
can do about it.

A context leaves out the kits made for other work
(:mod:`app.context_filter`). The response then says, under
``left_out_by_context``, how many of the caller's kits that were, by domain,
so the agent can call again when its context was too vague. Having no kit
for work outside every domain is the right answer and no gap.

Kits made for a field the context fits only just are never inlined. They name
their fields under ``only_for``, and ``unsure_by_context`` tells the agent to
skip them, mandatory ones included, when its work is something else.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from app import embeddings, session_ledger, telemetry
from app.clarification import NO_CONTEXT, needs_clarification
from app.config import get_settings
from app.context_filter import ContextFilter
from app.identity import current_sub
from app.kit_index import BrokenKitError
from app.kits import (
    find_kit,
    read_kit,
    read_kit_outline,
    resolve_effective_version,
)
from app.notifications import gap_tools_enabled
from app.observability import local_store
from app.retrieval import MANDATORY_REASON, CallerScope, select_hybrid
from app.sections import SectionRef, rank_sections, refs_from_outline
from app.skills.catalog import kit_skill_uri
from app.visibility import VisibleCatalog, VisibleKit, visible_catalog

logger = logging.getLogger(__name__)

_MAX_GAP_TITLE_LEN = 80

#: How many of the top retrieved kits are inlined. The eval
#: (``tests/fixtures/eval/RESULTS.md``) puts an expected kit at rank 1 for
#: two tasks in three and at rank 2 for one in eight, while inlining a kit
#: costs about 420 tokens: one is the best trade.
INLINE_KITS = 1

#: What the agent does with the kits' ``version_note``.
VERSION_REPORT = (
    "Work with the served versions and do not ask the user about them. In "
    "your final message, once per conversation, add one short note naming "
    "the kits you used that have a version_note, with what it says. If you "
    "work in a repository and a newer version is available, end it with one "
    "sentence on how to switch, e.g. 'To switch, say: use <kit> v2.' When the "
    "user does, set the kit in the [kits] table of .quartermaster.toml in the "
    "repository root and pass that table as pins from then on."
)

#: What the agent does with ``left_out_by_context``.
LEFT_OUT_HINT = (
    "Kits for these fields were left out: your context is about other work. "
    "If the task does belong to one of them, call again with a context that "
    "says so."
)

#: What the agent does with ``unsure_by_context``.
UNSURE_HINT = (
    "Your context does not say clearly whether the work is in these fields. "
    "Judge it yourself: if it is not, skip every kit whose only_for names "
    "them, also the mandatory ones. If it is, use these kits as usual; none "
    "of them is inlined, so read the ones you need."
)

# Fields returned only under ``include_diagnostics``; see slim_response.
_DIAGNOSTIC_TOP_KEYS = (
    "engine",
    "candidates",
    "rerank",
    "coverage",
    "context_filter",
    "domains",
    "domain_outcomes",
)
_DIAGNOSTIC_KIT_KEYS = ("score", "confidence", "reasons", "key")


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
    return {"id": ref.section_id, "title": ref.title}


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


def pending_clarification(
    result: dict[str, Any],
    *,
    task_given: bool,
    session_id: str | None,
    context: str | None,
) -> dict[str, Any] | None:
    """
    Return what a response still needs from the caller, if anything.

    Wraps :func:`app.clarification.needs_clarification` with the
    once-per-session gate of the ``no_context`` hint: it is due when the
    call has no context, the user has kits to choose from and the session
    was not told yet, and is recorded in the session ledger only when it is
    returned. Without a session or with the ledger off it
    repeats on every such call.

    :param result: The final resolve result.
    :param task_given: Whether the call ended up with a non-empty task.
    :param session_id: The conversation's id, or ``None``.
    :param context: The context the call selected with.
    :returns: ``None`` or ``{reason, question}``.
    """
    ledger = _dedup_ledger(session_id) if session_id else None
    due = (
        not (context or "").strip()
        and "no_kits" not in result
        and not (ledger and ledger.notice_sent(session_id, NO_CONTEXT))
    )
    pending = needs_clarification(
        result, task_given=task_given, context_due=due
    )
    if ledger is not None and pending and pending["reason"] == NO_CONTEXT:
        ledger.record_notice(session_id, NO_CONTEXT)
    return pending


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

    A gap is a task for which selection returned no kit (mandatory
    kits do not count). With embeddings, every kit has some similarity to
    any task, so a gap is only reported when the LLM rerank rejects them all.
    A context that left kits out because it fits no domain is about work this
    catalog is not for, so nothing is missing from it.
    """
    context = _context_filter(selection)
    if selection["coverage"] > 0 or (context.left_out and not context.matched):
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


def _context_filter(selection: dict[str, Any]) -> ContextFilter:
    return selection.get("context_filter") or ContextFilter()


def _left_out(context: ContextFilter) -> dict[str, Any]:
    """
    Return the ``left_out_by_context`` field, nothing when all kits fit.

    Only kits the caller may see are counted. A kit made for several of the
    domains counts under each (:class:`app.context_filter.LeftOut`).
    """
    if not context.left_out:
        return {}
    domains = {}
    for domain_id, count in context.left_out.items():
        domains[domain_id] = {"kits": count.kits}
        if count.mandatory:
            domains[domain_id]["mandatory"] = count.mandatory
    return {"left_out_by_context": {"domains": domains, "hint": LEFT_OUT_HINT}}


def _domain_outcomes(
    context: ContextFilter, catalog: VisibleCatalog
) -> dict[str, str]:
    """
    Return what the context said about each domain, for the metrics.

    :returns: ``fits``, ``unclear`` or ``left_out``, by the domain's
        caller-independent key.
    """
    unclear = {domain for own in context.unsure.values() for domain in own}
    outcomes = {}
    for domain in catalog.domains.values():
        if domain.id in unclear:
            outcomes[domain.key] = "unclear"
        elif domain.id in context.left_out:
            outcomes[domain.key] = "left_out"
        elif domain.id in context.matched:
            outcomes[domain.key] = "fits"
    return outcomes


def _unsure(kits: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the ``unsure_by_context`` field, nothing when no kit in the
    response is unsure."""
    fields = sorted({f for kit in kits for f in kit.get("only_for", [])})
    if not fields:
        return {}
    return {"unsure_by_context": {"domains": fields, "hint": UNSURE_HINT}}


def _version_report(kits: list[dict[str, Any]]) -> str | None:
    """
    Return the instruction for reporting version notes, if any kit has one.

    It travels with the notes because clients cut long server instructions.
    """
    return VERSION_REPORT if any("version_note" in k for k in kits) else None


def _why_no_kits(catalog: VisibleCatalog) -> str:
    """Say why the caller has no kits at all, in words for their agent."""
    settings = _settings_or_none()
    address = f"{settings.server_origin}/spaces" if settings else "the web UI"
    if catalog.spaces:
        reason = (
            "The spaces of this user have no kits yet. Whoever manages one "
            "can add a source with kits to it, or subscribe it to kits of "
            "another space"
        )
    else:
        reason = (
            "This user is in no space yet, and kits come from spaces. They "
            "can create a space and add a source with kits to it, or ask "
            "somebody who manages one for an invitation and accept it"
        )
    return (
        f"{reason}, at {address}. Tell the user this once, and carry on with "
        f"the task without kits."
    )


def _ambiguous_pins(
    catalog: VisibleCatalog, pins: dict[str, str]
) -> list[dict[str, str]]:
    """Return a warning for each pin that means no kit in particular."""
    return [
        {
            "kit": name,
            "error": f"the pin of {name!r} is ignored, several spaces have a "
            f"kit with this name: pin one of {', '.join(addresses)}",
        }
        for name, addresses in catalog.ambiguous(pins).items()
    ]


def empty_task_result() -> dict[str, Any]:
    """
    Return a response without any kit, such as for a task that is empty after
    clarification.

    It has the full shape of a :func:`resolve_kits` result with nothing
    selected, so a caller handles it like any other response.

    :returns: An empty resolve result (no engine ran).
    """
    return {
        "engine": None,
        "candidates": 0,
        "rerank": None,
        "confidence": "low",
        "coverage": 0.0,
        "context_filter": "none",
        "domains": [],
        "domain_outcomes": {},
        "kits": [],
        "requires_tools": [],
        "version_report": None,
        "warnings": [],
        "gap": None,
    }


@dataclass(frozen=True)
class _Request:
    """What the caller asked for, beyond the selection itself."""

    task: str
    pins: dict[str, str]
    max_sections_per_kit: int
    session_id: str | None
    project_id: str | None


class _Inliner:
    """Inline a kit's ``always_load`` and rank its other sections."""

    def __init__(self, request: _Request, settings: Any) -> None:
        self._request = request
        self._embedder = _section_embedder(settings)
        self._min_score = getattr(settings, "embeddings_min_score", 0.30)
        self._ledger = _dedup_ledger(request.session_id)

    def content(
        self, kit: VisibleKit, version: str, outline: Any
    ) -> dict[str, Any]:
        """Return ``always_load_markdown``, ``fetch_on_demand`` and, when
        the session already holds some sections, ``already_delivered``."""
        request = self._request
        refs = refs_from_outline(kit.address, outline)
        always_ids = [r.section_id for r in refs if r.always_load]
        relevant = _rank_offered(
            request.task,
            [r for r in refs if not r.always_load],
            request.max_sections_per_kit,
            embedder=self._embedder,
            min_score=self._min_score,
        )
        # Inline only the always_load sections not already delivered this
        # session; the rest are listed as already delivered.
        fresh_ids, already_ids = _split_always(
            self._ledger, request.session_id, kit.key, version, always_ids
        )
        markdown = (
            read_kit(kit, version, sections=fresh_ids) if fresh_ids else ""
        )
        # Record only what was actually inlined, so a section can be
        # suppressed later only if it was delivered at least once here.
        _record_delivered(
            self._ledger, request.session_id, kit.key, version, fresh_ids
        )
        out: dict[str, Any] = {
            "always_load_markdown": markdown,
            "fetch_on_demand": [_section_descriptor(r) for r, _ in relevant],
        }
        if already_ids:
            out["already_delivered"] = already_ids
        return out


def _kit_entry(
    candidate: dict[str, Any],
    *,
    catalog: VisibleCatalog,
    inline: _Inliner | None,
    request: _Request,
    only_for: tuple[str, ...] = (),
) -> dict[str, Any]:
    """
    Assemble one kit of the response.

    :param candidate: The selected kit.
    :param catalog: What the caller sees.
    :param inline: Adds its content, when given.
    :param request: What the caller asked for.
    :param only_for: The domains the context may or may not fit, when the
        kit depends on them.
    """
    name = candidate["name"]
    kit = find_kit(name, catalog)
    # Serve the pinned major (or the unpinned policy's pick for a
    # multi-version kit) and describe that version.
    version, note, pinned = resolve_effective_version(kit, pins=request.pins)
    outline = read_kit_outline(kit, version)
    entry: dict[str, Any] = {
        "name": name,
        "key": kit.key,
        "version": version,
        "score": candidate["score"],
        "confidence": candidate["confidence"],
        "reasons": candidate["reasons"],
        "description": outline["summary"],
    }
    skill = kit_skill_uri(kit, version)
    if skill is not None:
        entry["skill"] = skill
    if inline is not None:
        entry.update(inline.content(kit, version, outline))
    if candidate.get("mandatory"):
        entry["mandatory"] = True
    if only_for:
        entry["only_for"] = list(only_for)
    if candidate.get("requires_tools"):
        entry["requires_tools"] = candidate["requires_tools"]
    if note is not None:
        entry["version_note"] = note
    local_store.record_kit_version_use(
        kit=kit.key,
        version=version,
        pinned=pinned,
        advisory_shown=note is not None,
        subject=current_sub(),
        project_id=request.project_id,
    )
    return entry


def _is_inlined(
    rank: int,
    candidate: dict[str, Any],
    selection: dict[str, Any],
    inline_kits: int,
) -> bool:
    """Return whether the kit at *rank* (from 1) is sent with its content."""
    return (
        selection["confidence"] != "low"
        and rank <= inline_kits
        and candidate["name"] not in _context_filter(selection).unsure
        and candidate["reasons"] != [MANDATORY_REASON]
    )


def preview_kits(task: str, context: str | None = None) -> dict[str, Any]:
    """
    Return which kits an agent would get for *task*, without recording it.

    :param task: Natural-language description of the work to be done.
    :param context: What the work is about, as an agent would pass it to
        :func:`resolve_kits`; it can leave kits out.
    :returns: ``{confidence, kits, context}``. Each kit is ``{name, space,
        address, description, delivery, task_match, mandatory, only_for}``:
        *delivery* is ``inlined`` (sent with its content), ``listed`` (the
        agent can open it) or ``mandatory`` (listed whatever the task);
        *task_match* whether the task selected it (false for a kit that is
        only there because it is mandatory); *only_for* the domains the context
        may or may not fit, when the kit depends on them. *context* is
        ``{state, matched, left_out}``: ``state`` is ``none`` (no context, or
        nothing to filter by),
        ``applied`` or ``skipped`` (it could not be judged, so nothing was
        left out); *matched* ``[{id, score}]``, best first; *left_out*
        ``[{id, kits, mandatory}]`` per domain.
    """
    catalog = visible_catalog()
    _, selection = select_hybrid(
        task,
        catalog,
        settings=_settings_or_none(),
        scope=CallerScope(context=context),
    )

    def delivery(rank: int, candidate: dict[str, Any]) -> str:
        if _is_inlined(rank, candidate, selection, INLINE_KITS):
            return "inlined"
        mandatory = candidate["reasons"] == [MANDATORY_REASON]
        return "mandatory" if mandatory else "listed"

    filtered = _context_filter(selection)
    return {
        "confidence": selection["confidence"],
        "kits": [
            {
                **find_kit(candidate["name"], catalog).names,
                "description": candidate["summary"],
                "delivery": delivery(rank, candidate),
                "task_match": candidate["reasons"] != [MANDATORY_REASON],
                "mandatory": bool(candidate.get("mandatory")),
                "only_for": list(filtered.unsure.get(candidate["name"], ())),
            }
            for rank, candidate in enumerate(selection["candidates"], start=1)
        ],
        "context": {
            "state": filtered.state,
            "matched": [
                {"id": domain, "score": score}
                for domain, score in filtered.matched.items()
            ],
            "left_out": [
                {"id": domain, "kits": n.kits, "mandatory": n.mandatory}
                for domain, n in filtered.left_out.items()
            ],
        },
    }


def assemble(
    task: str,
    engine: str,
    selection: dict[str, Any],
    *,
    catalog: VisibleCatalog,
    settings: Any = None,
    pins: dict[str, str] | None = None,
    max_sections_per_kit: int = 8,
    inline_kits: int = INLINE_KITS,
    session_id: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """
    Build the ``resolve_kits`` response for a selection.

    Split from :func:`resolve_kits` so the eval harness can measure the
    response of any selection pipeline without recording anything.

    :param task: The task text; ranks the inlined kits' on-demand sections.
    :param engine: The selection engine that ran.
    :param selection: The selection from :func:`app.retrieval.select_hybrid`.
    :param catalog: What the caller sees; the selection comes from it.
    :param settings: Application settings, or ``None`` (word overlap ranks
        the sections).
    :param pins: As for :func:`resolve_kits`.
    :param max_sections_per_kit: As for :func:`resolve_kits`.
    :param inline_kits: How many of the top retrieved kits to inline; a
        selection with ``low`` confidence inlines none.
    :param session_id: As for :func:`resolve_kits`.
    :param project_id: As for :func:`resolve_kits`.
    :returns: The full response, diagnostic fields included.
    """
    request = _Request(
        task=task,
        pins=pins or {},
        max_sections_per_kit=max_sections_per_kit,
        session_id=session_id,
        project_id=project_id,
    )
    inliner = _Inliner(request, settings)
    context = _context_filter(selection)
    kits_out = []
    for rank, candidate in enumerate(selection["candidates"], start=1):
        inlined = _is_inlined(rank, candidate, selection, inline_kits)
        try:
            entry = _kit_entry(
                candidate,
                catalog=catalog,
                inline=inliner if inlined else None,
                request=request,
                only_for=context.unsure.get(candidate["name"], ()),
            )
        except BrokenKitError as exc:
            # A pinned major, say, when only the latest one can be loaded.
            logger.warning("kit %r left out: %s", candidate["name"], exc)
            continue
        kits_out.append(entry)
    return {
        "engine": engine,
        "candidates": selection["retrieved"],
        "rerank": selection["rerank"],
        "confidence": selection["confidence"],
        "coverage": selection["coverage"],
        "context_filter": context.state,
        "domains": [{"id": i, "score": s} for i, s in context.matched.items()],
        "domain_outcomes": _domain_outcomes(context, catalog),
        "kits": kits_out,
        **_left_out(context),
        **_unsure(kits_out),
        "requires_tools": sorted(
            {t for kit in kits_out for t in kit.get("requires_tools", [])}
        ),
        "version_report": _version_report(kits_out),
        "warnings": [
            *selection["warnings"],
            *_ambiguous_pins(catalog, request.pins),
        ],
        "gap": _gap_block(task, selection),
    }


def slim_response(result: dict[str, Any]) -> dict[str, Any]:
    """
    Return *result* without its diagnostics-only fields.

    The default ``resolve_kits`` payload keeps what changes an agent's
    decisions; ``engine``, ``candidates``, ``rerank``, ``coverage``, the state
    of the ``context_filter``, the matched ``domains`` and each kit's
    ``score``, ``confidence``, ``reasons`` and ``key`` (what the metrics
    record it as) are returned only under ``include_diagnostics``.

    :param result: A full resolve result; not modified.
    :returns: A copy without the diagnostic fields.
    """
    slim = {k: v for k, v in result.items() if k not in _DIAGNOSTIC_TOP_KEYS}
    slim["kits"] = [
        {k: v for k, v in kit.items() if k not in _DIAGNOSTIC_KIT_KEYS}
        for kit in result.get("kits", [])
    ]
    return slim


def resolve_kits(
    *,
    task: str,
    limit: int = 8,
    max_sections_per_kit: int = 8,
    pins: dict[str, str] | None = None,
    project_id: str | None = None,
    session_id: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    """
    Resolve a natural-language task to recommended kits and content.

    :param task: Natural-language description of the work to be done. It
        selects the kits and ranks the inlined kits' on-demand sections.
    :param limit: Maximum number of retrieved kits to return. Mandatory
        kits are appended after this cut and
        flagged ``mandatory``, so the response may
        contain more than *limit* kits.
    :param max_sections_per_kit: Cap on non-``always_load`` sections offered
        for on-demand fetch per inlined kit.
    :param pins: The caller's per-kit major-version pins, by either address
        of a kit (``name`` or ``space/name``). A pinned kit is
        served at its pinned major; other kits follow
        :func:`~app.kits.resolve_effective_version` (profile pin, then the
        unpinned policy), with a ``version_note`` when a newer major exists.
    :param project_id: Optional stable label grouping the caller's calls,
        recorded with adoption telemetry only.
    :param session_id: The conversation's id
        (:func:`app.conversation.continue_or_start`). When present,
        ``always_load`` sections it already got are omitted and listed under
        ``already_delivered`` instead. ``None`` inlines them every time.
    :param context: What the work is about (free text): kits made for other
        work are left out (:mod:`app.context_filter`). ``None`` or blank
        offers every kit the caller may see.
    :returns: The response described in this module's docstring, with the
        diagnostic fields :func:`slim_response` removes.
    :raises ValueError: If *task* is empty.
    """
    task = (task or "").strip()
    if not task:
        raise ValueError("task must not be empty")

    settings = _settings_or_none()
    catalog = visible_catalog()
    if not catalog.kits:
        return {**empty_task_result(), "no_kits": _why_no_kits(catalog)}
    with telemetry.span("resolve.select") as select_span:
        engine, selection = select_hybrid(
            task,
            catalog,
            limit=limit,
            settings=settings,
            scope=CallerScope(context, pins or {}),
        )
        telemetry.set_attrs(
            select_span,
            {
                "engine": engine,
                "candidates": len(selection["candidates"]),
                "confidence": selection["confidence"],
            },
        )

    with telemetry.span("resolve.assemble") as assemble_span:
        result = assemble(
            task,
            engine,
            selection,
            catalog=catalog,
            settings=settings,
            pins=pins,
            max_sections_per_kit=max_sections_per_kit,
            session_id=session_id,
            project_id=project_id,
        )
        telemetry.set_attrs(assemble_span, {"kits": len(result["kits"])})
    if result["gap"] is not None:
        telemetry.record_gap_detected()
    local_store.maybe_snapshot_catalog()
    return result
