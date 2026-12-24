"""
Leave out the kits made for other work than the caller's.

A caller may say what the work is about, who it is for and its field (the
``context`` of ``resolve_kits``). Kits tagged with a catalog domain
(:mod:`app.domains`) that the context fits (:mod:`app.domain_matching`) and
untagged kits stay; the others leave the candidates before anything is
ranked, mandatory kits included.

This is about relevance, not about access: :mod:`app.visibility` alone
decides what a caller may see, whatever the context. So where the context
cannot be judged (no embedding model, or it is not loaded yet) every kit
stays, and what was left out is named in the response, for the agent to call
again with a clearer context.

A context may also fit a domain only just, or much less than another domain.
The kits made for it stay, but the
caller knows the work better than a similarity does: such kits are marked as
*unsure*, for the agent to judge.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from app import domains as domains_mod
from app.domain_matching import MatchRule, match_domains
from app.retrieval_documents import KitDocument, served_domains

#: ``none``: there was nothing to filter by (no context, or no kit with a
#: domain). ``applied``: the context decided. ``skipped``: it could not be
#: judged, so every kit stayed.
FilterState = Literal["none", "applied", "skipped"]


@dataclass(frozen=True)
class LeftOut:
    """
    What a context left out of one domain.

    A kit made for several domains counts for each of them, since naming any
    of them would bring it back.

    :param kits: Number of kits.
    :param mandatory: How many of them are mandatory for the caller.
    """

    kits: int
    mandatory: int


@dataclass(frozen=True)
class ContextFilter:
    """
    What a context did to the caller's kits.

    :param state: Whether it decided anything.
    :param matched: The domains it fits, ``{id: score}``, best first.
    :param left_out: What was left out, by domain, sorted by id.
    :param unsure: The kits that stayed although none of their domains fits
        clearly, with those that may fit, ``{kit: ids}``.
    :param distant: Those of them for which another domain is much closer.
        They rank behind the other kits that are offered.
    """

    state: FilterState = "none"
    matched: Mapping[str, float] = field(default_factory=dict)
    left_out: Mapping[str, LeftOut] = field(default_factory=dict)
    unsure: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    distant: frozenset[str] = frozenset()


def filter_by_context(
    docs: Sequence[KitDocument],
    context: str | None,
    *,
    pins: Mapping[str, str],
    subject: Any,
    settings: Any,
    embedder: Any,
) -> tuple[list[KitDocument], ContextFilter]:
    """
    Return the documents of the kits that fit *context*, and what it did.

    A kit fits by the tags of the major the caller is served, with all its
    majors or none. Tags no ``catalog.toml`` declares do not count.

    :param docs: The caller's documents
        (:func:`app.retrieval_documents.build_documents`).
    :param context: What the work is about; ``None`` keeps every kit.
    :param pins: The caller's per-kit major-version pins.
    :param subject: As for :func:`~app.retrieval_documents.build_documents`.
    :param settings: Application settings; needed with an *embedder* only.
    :param embedder: An embedder, or ``None`` when none is ready.
    """
    if not context or not any(doc.domains for doc in docs):
        return list(docs), ContextFilter()
    skipped = list(docs), ContextFilter("skipped")
    if embedder is None:
        return skipped
    tags = served_domains(docs, pins, subject)
    registry, _problems = domains_mod.load_registry(subject)
    served = sorted({tag for own in tags.values() for tag in own})
    matched = match_domains(
        context,
        [registry[domain_id] for domain_id in served],
        rule=MatchRule(
            settings.domain_min_score,
            settings.domain_max_gap,
            settings.domain_sure_score,
        ),
        embedder=embedder,
        cache_dir=Path(settings.embeddings_cache_dir),
    )
    if matched is None:
        return skipped
    dropped = {
        kit: own
        for kit, own in tags.items()
        if own and matched.keys().isdisjoint(own)
    }
    clear = {domain for domain, match in matched.items() if match.sure}
    unsure = {
        kit: tuple(tag for tag in own if tag in matched)
        for kit, own in tags.items()
        if own and kit not in dropped and clear.isdisjoint(own)
    }
    return (
        [doc for doc in docs if doc.name not in dropped],
        ContextFilter(
            "applied",
            {domain: match.score for domain, match in matched.items()},
            _count(docs, dropped),
            unsure,
            frozenset(
                kit
                for kit, fits in unsure.items()
                if all(matched[domain].distant for domain in fits)
            ),
        ),
    )


def _count(
    docs: Sequence[KitDocument], dropped: Mapping[str, tuple[str, ...]]
) -> dict[str, LeftOut]:
    """Return how many *dropped* kits there are, by domain."""
    mandatory = {doc.name for doc in docs if doc.mandatory}
    by_domain: dict[str, list[str]] = {}
    for kit, tags in dropped.items():
        for tag in tags:
            by_domain.setdefault(tag, []).append(kit)
    return {
        tag: LeftOut(len(kits), len(mandatory.intersection(kits)))
        for tag, kits in sorted(by_domain.items())
    }


__all__ = ["ContextFilter", "FilterState", "LeftOut", "filter_by_context"]
