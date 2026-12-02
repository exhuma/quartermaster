"""
One-shot kit resolution: task description in, recommendation + content out.

``resolve_kits`` is the single server-side discovery call. It infers the
project traits a task touches (or takes them from the caller, see
:func:`explicit_traits`), feeds them to the deterministic scorer
:func:`app.kits.select_kits_v2`, then assembles a hybrid response: the
recommendation, the ``always_load`` sections inlined, and the other relevant
sections left for the client to fetch on demand.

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

Trait inference runs a fallback chain — optional LLM, then local embeddings,
then a lexical floor that is always available, so the tool never hard-fails.
Explicit traits skip the chain; its best engine still ranks sections.
This module wires the chain and the assembly; the LLM and embedding engines
live in :mod:`app.llm` and :mod:`app.embeddings` and are appended ahead of
the floor by :func:`_build_trait_engines` when configured.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from app import session_ledger, telemetry
from app.config import get_settings
from app.gap import detect_gap
from app.identity import current_sub
from app.kits import read_kit, resolve_effective_version, select_kits_v2
from app.notifications import gap_tools_enabled
from app.observability import local_store
from app.personalization import apply_memory_nudge
from app.retrieval import select_hybrid
from app.skills.catalog import kit_skill_reference
from app.storage import user_memory
from app.tokens import count_tokens, estimate_tokens_from_bytes
from app.traits import (
    SectionRef,
    TraitVocabulary,
    build_section_refs,
    load_vocabulary,
)

logger = logging.getLogger(__name__)

_TRAIT_KEYS = ("languages", "frameworks", "capabilities", "contexts")
_MAX_GAP_TITLE_LEN = 80


@dataclass(frozen=True)
class InferredTrait:
    """One inferred trait and where it came from."""

    category: str
    value: str
    provenance: str  # "llm" | "embedding" | "lexical" | "explicit"


@dataclass(frozen=True)
class InferredTraits:
    """The four inferred trait lists plus provenance and engine label."""

    languages: list[str]
    frameworks: list[str]
    capabilities: list[str]
    contexts: list[str]
    provenance: list[InferredTrait]
    engine: str

    def has_any(self) -> bool:
        """Return whether any trait was inferred in any category."""
        return bool(
            self.languages
            or self.frameworks
            or self.capabilities
            or self.contexts
        )


class TraitEngine(Protocol):
    """An inference engine: task → traits, and task → section ranking."""

    name: str

    def infer(self, task: str, vocab: TraitVocabulary) -> InferredTraits | None:
        """Infer traits, or return ``None`` to fall through to the next."""
        ...

    def rank_sections(
        self, task: str, refs: list[SectionRef]
    ) -> list[tuple[SectionRef, float]]:
        """Rank sections by task relevance, highest first."""
        ...


# ---------------------------------------------------------------------------
# Lexical engine (the always-available floor)
# ---------------------------------------------------------------------------

_WORD_RE = re.compile(r"[a-z0-9]+")


def _normalize(text: str) -> str:
    """Return *text* as space-delimited lowercase word tokens, padded."""
    return " " + " ".join(_WORD_RE.findall(text.lower())) + " "


def _phrase_present(token: str, normalized_task: str) -> bool:
    """
    Return whether *token* appears in an already-normalized task string.

    Matches the token as a contiguous word phrase (so ``rest-api`` matches
    "rest api"); for multi-word tokens it also matches when every part
    appears somewhere as a whole word.
    """
    parts = _WORD_RE.findall(token.lower())
    if not parts:
        return False
    phrase = " " + " ".join(parts) + " "
    if phrase in normalized_task:
        return True
    if len(parts) > 1:
        return all(f" {part} " in normalized_task for part in parts)
    return False


class LexicalTraitEngine:
    """
    Deterministic lexical matcher: the floor that never fails.

    Trait inference matches each vocabulary token against the task text;
    section ranking scores word overlap between the task and each
    section's title + gloss.
    """

    name = "lexical"

    def infer(self, task: str, vocab: TraitVocabulary) -> InferredTraits:
        normalized = _normalize(task)
        per_cat: dict[str, list[str]] = {k: [] for k in _TRAIT_KEYS}
        provenance: list[InferredTrait] = []
        for category, values in vocab.all_by_category().items():
            for token in values:
                if _phrase_present(token, normalized):
                    per_cat[category].append(token)
                    provenance.append(InferredTrait(category, token, self.name))
        return InferredTraits(
            languages=per_cat["languages"],
            frameworks=per_cat["frameworks"],
            capabilities=per_cat["capabilities"],
            contexts=per_cat["contexts"],
            provenance=provenance,
            engine=self.name,
        )

    def rank_sections(
        self, task: str, refs: list[SectionRef]
    ) -> list[tuple[SectionRef, float]]:
        task_words = set(_normalize(task).split())
        scored: list[tuple[SectionRef, float]] = []
        for ref in refs:
            words = set(_normalize(ref.text).split())
            overlap = len(task_words & words)
            scored.append((ref, float(overlap)))
        scored.sort(key=lambda rs: (-rs[1], rs[0].section_id))
        return scored


def _build_trait_engines() -> list[TraitEngine]:
    """
    Return the optional inference engines, highest priority first.

    The lexical floor is appended separately in :func:`resolve_kits` and is
    always present. The embedding engine is added when an embedder is
    available (and the LLM engine, when configured, is prepended ahead of
    it). Kept as a module-level function so tests can swap it to force a
    particular engine. Imports are local to avoid an import cycle with
    :mod:`app.embeddings`, which imports the trait types defined here.

    Settings access is tolerant: when configuration is incomplete (e.g.
    during test collection) no optional engine is built and the lexical
    floor handles resolution.
    """
    # Local imports break the resolver <-> embeddings/llm import cycles.
    from pydantic import ValidationError

    from app.config import get_settings
    from app.embeddings import EmbeddingTraitEngine, get_embedder, is_ready
    from app.llm import LLMTraitEngine, get_llm_backend

    try:
        settings = get_settings()
    except ValidationError:
        return []

    # Build the deterministic embedding engine first: it doubles as the LLM
    # engine's section ranker (so an LLM resolve still ranks sections by
    # embedding similarity at no extra LLM cost), and it is the fallback when
    # the LLM yields nothing. Skipped until the background startup warmup
    # completes (app.embeddings.is_ready), so a request never races the
    # warmup thread into a second, concurrent model load — it uses the
    # lexical floor in the meantime.
    embedding_engine: EmbeddingTraitEngine | None = None
    embedder = get_embedder(settings) if is_ready() else None
    if embedder is not None:
        embedding_engine = EmbeddingTraitEngine(
            embedder,
            cache_dir=settings.embeddings_cache_dir,
            min_score=settings.embeddings_min_score,
            top_k=settings.embeddings_top_k_per_category,
        )

    engines: list[TraitEngine] = []
    backend = get_llm_backend(settings)
    if backend is not None:
        engines.append(
            LLMTraitEngine(
                backend,
                timeout=settings.llm_timeout_seconds,
                section_ranker=embedding_engine,
            )
        )
    if embedding_engine is not None:
        engines.append(embedding_engine)
    return engines


def _infer(
    task: str, vocab: TraitVocabulary
) -> tuple[TraitEngine, InferredTraits]:
    """
    Run the fallback chain and return the winning engine and its result.

    The first engine that yields any trait wins. The lexical floor is tried
    last and always returns a (possibly empty) result, so a winner always
    exists.
    """
    engines: list[TraitEngine] = [*_build_trait_engines(), LexicalTraitEngine()]
    chosen_engine: TraitEngine | None = None
    chosen: InferredTraits | None = None
    for engine in engines:
        try:
            result = engine.infer(task, vocab)
        except Exception as exc:  # an engine must never break resolution
            logger.warning("trait engine %r failed: %s", engine.name, exc)
            continue
        if result is None:
            continue
        chosen_engine, chosen = engine, result
        if result.has_any():
            break
    # The lexical floor guarantees a non-None result.
    assert chosen_engine is not None and chosen is not None
    return chosen_engine, chosen


EXPLICIT_ENGINE = "explicit"


def explicit_traits(traits: Mapping[str, Any]) -> InferredTraits:
    """
    Turn caller-given traits into the shape inference would return.

    Values are stripped, empty ones dropped and duplicates removed (first
    occurrence wins); the selector normalizes them further. Unknown values
    are kept: they simply match no kit.

    :param traits: Up to the four categories ``languages``, ``frameworks``,
        ``capabilities`` and ``contexts``, each a list of strings. A missing
        category is empty.
    :returns: The traits with ``explicit`` provenance and engine.
    :raises ValueError: On an unknown category or a value that is not a
        list of strings.
    """
    unknown = sorted(set(traits) - set(_TRAIT_KEYS))
    if unknown:
        raise ValueError(
            f"unknown trait categories {unknown}; expected any of "
            f"{list(_TRAIT_KEYS)}"
        )
    per_cat: dict[str, list[str]] = {}
    provenance: list[InferredTrait] = []
    for category in _TRAIT_KEYS:
        values = traits.get(category) or []
        if not isinstance(values, list) or not all(
            isinstance(v, str) for v in values
        ):
            raise ValueError(f"traits[{category!r}] must be a list of strings")
        cleaned = list(dict.fromkeys(v.strip() for v in values if v.strip()))
        per_cat[category] = cleaned
        provenance.extend(
            InferredTrait(category, value, EXPLICIT_ENGINE) for value in cleaned
        )
    return InferredTraits(
        languages=per_cat["languages"],
        frameworks=per_cat["frameworks"],
        capabilities=per_cat["capabilities"],
        contexts=per_cat["contexts"],
        provenance=provenance,
        engine=EXPLICIT_ENGINE,
    )


def _settings_or_none() -> Any:
    """Return the settings, or ``None`` when they do not validate."""
    from pydantic import ValidationError

    try:
        return get_settings()
    except ValidationError:
        return None


def _hybrid_selection() -> Any:
    """Return the settings when ``QM_SELECTION=hybrid``, else ``None``."""
    settings = _settings_or_none()
    if getattr(settings, "selection", "traits") == "hybrid":
        return settings
    return None


def _section_ranker() -> TraitEngine:
    """Return the engine that ranks sections when traits were given.

    The same engine that would have won inference ranks sections: the
    highest-priority configured engine, else the lexical floor.
    """
    return [*_build_trait_engines(), LexicalTraitEngine()][0]


def _rank_offered(
    ranker: TraitEngine, task: str, rest: list[SectionRef], cap: int
) -> list[tuple[SectionRef, float]]:
    """Pick the on-demand sections to offer for one kit.

    With a task, the sections relevant to it, best first. Without one
    (explicit traits only) there is nothing to rank by, so the sections
    are offered in kit order.
    """
    if not task:
        return [(ref, 0.0) for ref in rest][:cap]
    ranked = ranker.rank_sections(task, rest)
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


def _gap_block(signal: Any) -> dict[str, Any] | None:
    """Return the public ``gap`` response field, or ``None`` when no gap."""
    if signal is None:
        return None
    return {
        "detected": True,
        "reason": signal.reason,
        "suggested_title": _suggest_gap_title(signal.task),
        "suggested_summary": signal.task,
        "discovered_traits": signal.matched_traits,
        "recall_score": round(signal.best_recall_score, 3),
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
    inferred or selected, so a caller handles it like any other response.

    :returns: An empty resolve result (no engine ran).
    """
    return {
        "engine": None,
        "inferred_traits": {
            **{key: [] for key in _TRAIT_KEYS},
            "provenance": [],
        },
        "confidence": "low",
        "coverage": 0.0,
        "broadening_recommended": False,
        "kits": [],
        "requires_tools": [],
        "pending_decisions": [],
        "warnings": [],
        "gap": None,
    }


def _maybe_apply_memory_nudge(
    candidates: list[dict[str, Any]], subject: str | None
) -> list[dict[str, Any]]:
    """Re-sort *candidates* using the caller's memory profile, when available.

    A no-op (returns *candidates* unchanged) unless all of: the caller is
    authenticated, settings are valid and ``user_memory_enabled``, and the
    local metrics store is initialised. Tolerant of any failure — memory
    personalization must never break a resolve.
    """
    if not subject:
        return candidates
    try:
        settings = get_settings()
    except Exception:  # noqa: BLE001 - e.g. ValidationError during test/startup
        return candidates
    if not getattr(settings, "user_memory_enabled", True):
        return candidates
    store = local_store.get_store()
    if store is None:
        return candidates
    try:
        profile = user_memory.get_or_build(
            settings.user_memory_store_path,
            subject,
            store,
            ttl_seconds=settings.user_memory_ttl_seconds,
            half_life_days=settings.user_memory_half_life_days,
            caps=user_memory.ProfileCaps(
                domains=settings.user_memory_top_domains,
                kits=settings.user_memory_top_kits,
                languages=settings.user_memory_top_languages,
                frameworks=settings.user_memory_top_frameworks,
            ),
            now=time.time(),
        )
        return apply_memory_nudge(candidates, profile)
    except Exception:  # noqa: BLE001
        logger.warning(
            "memory nudge failed, using unnudged candidates", exc_info=True
        )
        return candidates


def resolve_kits(
    *,
    task: str,
    traits: Mapping[str, Any] | None = None,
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
        drives trait inference, section ranking and gap detection. May be
        empty only when *traits* is given.
    :param traits: Explicit traits (see :func:`explicit_traits`). When
        given, inference and gap detection are skipped and kits are
        selected by exactly these traits; *task*, if any, still ranks the
        ``fetch_on_demand`` sections, and without it every other section
        of a kit is offered in kit order (up to *max_sections_per_kit*).
    :param broaden: Forwarded to :func:`select_kits_v2` to widen recall.
    :param limit: Maximum number of score-ranked candidate kits to return.
        Kits marked ``always_select`` in their manifest are appended after
        this cut when eligible, so the response may contain more than
        *limit* kits.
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
    :returns: The hybrid response described in this module's docstring.
    :raises ValueError: If *task* is empty and no *traits* are given, or
        *traits* is malformed.
    """
    pins = pins or {}
    task = (task or "").strip()
    if traits is None and not task:
        raise ValueError("task must not be empty")

    # QM_SELECTION=hybrid retrieves kits by description instead of
    # inferring traits; explicit traits always go to the trait scorer.
    hybrid_settings = _hybrid_selection() if traits is None else None
    hybrid_engine = ""
    hybrid_result: dict[str, Any] = {}
    with telemetry.span("resolve.infer") as infer_span:
        ranker: TraitEngine
        if traits is not None:
            inferred = explicit_traits(traits)
            ranker = _section_ranker()
        elif hybrid_settings is not None:
            hybrid_engine, hybrid_result = select_hybrid(
                task, limit=limit, broaden=broaden, settings=hybrid_settings
            )
            inferred = InferredTraits(
                [], [], [], [], provenance=[], engine=hybrid_engine
            )
            ranker = _section_ranker()
        else:
            ranker, inferred = _infer(task, load_vocabulary())
        telemetry.set_attrs(
            infer_span,
            {
                "engine": inferred.engine,
                "trait.count": len(inferred.provenance),
            },
        )

    with telemetry.span("resolve.select") as select_span:
        selection = hybrid_result or select_kits_v2(
            languages=inferred.languages,
            frameworks=inferred.frameworks,
            capabilities=inferred.capabilities,
            contexts=inferred.contexts,
            broaden=broaden,
            limit=limit,
        )
        telemetry.set_attrs(
            select_span,
            {
                "candidates": len(selection["candidates"]),
                "confidence": selection["confidence"],
                "coverage": selection["coverage"],
            },
        )

    # Bounded, familiarity-based re-sort of the already-selected candidates —
    # never changes which kits were selected, only their order (see
    # app.personalization for the anti-tunnel-vision bound).
    # The nudge's bonus is sized against trait scores; retrieval scores are
    # reciprocal ranks, which it would swamp, so hybrid selection skips it.
    if not hybrid_engine:
        selection["candidates"] = _maybe_apply_memory_nudge(
            selection["candidates"], current_sub()
        )

    # Inference (or retrieval) found nothing at all for this task: confirm
    # with a catalog-recall pass before treating it as a genuine gap (a real
    # match here means the miss was in wording/inference, not coverage).
    nothing_found = (
        selection["confidence"] == "low"
        if hybrid_engine
        else not inferred.has_any()
    )
    gap_signal = None
    if traits is None and nothing_found:
        gap_signal = detect_gap(task=task)
        if gap_signal is not None:
            telemetry.record_gap_detected()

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
            refs = build_section_refs([name], version)
            always = [r for r in refs if r.always_load]
            rest = [r for r in refs if not r.always_load]

            relevant = _rank_offered(ranker, task, rest, max_sections_per_kit)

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
                "summary": candidate["summary"],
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
        engine=inferred.engine,
        confidence=selection["confidence"],
        coverage=selection["coverage"],
        broadening_recommended=selection["broadening_recommended"],
        delivered_tokens=total_delivered,
        offered_tokens=total_offered,
        suppressed_tokens=total_suppressed,
        traits={
            "languages": inferred.languages,
            "frameworks": inferred.frameworks,
            "capabilities": inferred.capabilities,
            "contexts": inferred.contexts,
        },
    )
    # Mirror into the OTEL-independent local store so the in-app Metrics
    # dashboard has data even when OTLP export is broken/unconfigured. Also
    # attributes the resolve to the authenticated caller (when present) and
    # persists the inferred traits, feeding per-user memory derivation (see
    # app.storage.user_memory) — never a delivery-blocking dependency.
    local_store.record_resolve(
        engine=inferred.engine,
        confidence=selection["confidence"],
        coverage=selection["coverage"],
        broadening=selection["broadening_recommended"],
        deliveries=local_deliveries,
        delivered_tokens=total_delivered,
        offered_tokens=total_offered,
        suppressed_tokens=total_suppressed,
        subject=current_sub(),
        project_id=project_id,
        traits_json=json.dumps(
            {
                "languages": inferred.languages,
                "frameworks": inferred.frameworks,
                "capabilities": inferred.capabilities,
                "contexts": inferred.contexts,
            }
        ),
    )
    local_store.maybe_snapshot_catalog()

    return {
        "engine": inferred.engine,
        "inferred_traits": {
            "languages": inferred.languages,
            "frameworks": inferred.frameworks,
            "capabilities": inferred.capabilities,
            "contexts": inferred.contexts,
            "provenance": [
                {
                    "category": p.category,
                    "value": p.value,
                    "source": p.provenance,
                }
                for p in inferred.provenance
            ],
        },
        "confidence": selection["confidence"],
        "coverage": selection["coverage"],
        "broadening_recommended": selection["broadening_recommended"],
        "kits": kits_out,
        "requires_tools": sorted(
            {t for kit in kits_out for t in kit.get("requires_tools", [])}
        ),
        "pending_decisions": _pending_decisions(kits_out),
        "warnings": selection["warnings"],
        "gap": _gap_block(gap_signal),
    }
