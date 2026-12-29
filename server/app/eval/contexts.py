"""
Measure which catalog domains caller contexts fit.

The context filter (:mod:`app.context_filter`) decides on a context alone,
so it can be measured without tasks and kits: a file lists contexts with the
domains each belongs to, and this module runs them through
:func:`app.domain_matching.match_domains` with the configured settings
against the domains of the catalog.

The file is YAML::

    cases:
      - id: shop-api
        kind: coding          # any label; results are grouped by it
        split: held-out       # any label
        domains: [software-development]   # what it belongs to; may be empty
        context: Building a Python web API for a small shop.

A domain the catalog does not declare is ignored, so one file serves
several catalogs. The two errors are not equal: a context that *misses* its
domain loses kits it needs, one that is *kept* for a domain it does not
belong to only gets kits it can ignore. *Unsure* contexts fit no domain
clearly, so the agent is told to judge all their kits.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app import embeddings
from app.domain_matching import MatchRule, match_domains
from app.visibility import VisibleCatalog

#: Lets every domain match, to read the scores.
_ANY = MatchRule(min_score=-2.0, max_gap=2.0, sure_score=-2.0)
_CASE_KEYS = ("id", "kind", "split", "domains", "context")


@dataclass(frozen=True)
class ContextCase:
    """One context, the declared domains it belongs to and what it got."""

    id: str
    group: str
    context: str
    expected: tuple[str, ...]
    matched: tuple[str, ...]
    scores: dict[str, float]
    sure: tuple[str, ...]

    @property
    def unsure(self) -> bool:
        """Whether domains matched, but none clearly."""
        return bool(self.matched) and not self.sure

    @property
    def missed(self) -> bool:
        """Whether a domain it belongs to did not match."""
        return not set(self.expected) <= set(self.matched)

    @property
    def kept(self) -> bool:
        """Whether a domain it does not belong to matched."""
        return not set(self.matched) <= set(self.expected)

    @property
    def score(self) -> float:
        """The score that decides: of the worst domain it belongs to, else
        the best of all."""
        if self.expected:
            return min(self.scores[d] for d in self.expected)
        return max(self.scores.values())


def run_context_eval(
    catalog: VisibleCatalog, cases_file: Path | str, settings: Any
) -> dict[str, Any]:
    """
    Match every context of *cases_file* against the domains of *catalog*.

    :param catalog: The catalog, that of a plain folder: cases name domains
        by their bare ids.
    :param cases_file: The contexts, see this module.
    :param settings: Application settings (model, cache and match rule).
    :returns: ``{domains, groups, cases}``; a group is ``{contexts, belong,
        missed, kept, unsure, scores}`` with the *scores* (minimum, quartiles,
        maximum) by which its contexts were decided.
    :raises ValueError: If the catalog declares no domain, there is no
        embedding model, or a case lacks a key.
    """
    registry = {domain.id: domain for domain in catalog.domains.values()}
    embedder = embeddings.get_embedder(settings)
    if not registry or embedder is None:
        raise ValueError("needs a catalog with domains and an embedding model")
    rule = MatchRule(
        settings.domain_min_score,
        settings.domain_max_gap,
        settings.domain_sure_score,
    )
    cases = []
    for raw in _read_cases(cases_file):
        found = [
            match_domains(
                raw["context"],
                list(registry.values()),
                rule=each,
                embedder=embedder,
                cache_dir=Path(settings.embeddings_cache_dir),
            )
            for each in (rule, _ANY)
        ]
        matched, scores = found
        if matched is None or scores is None:
            raise ValueError("the embedding model failed")
        cases.append(
            ContextCase(
                id=raw["id"],
                group=f"{raw['kind']}, {raw['split']}",
                context=raw["context"],
                expected=tuple(d for d in raw["domains"] if d in registry),
                matched=tuple(matched),
                scores={i: match.score for i, match in scores.items()},
                sure=tuple(i for i, match in matched.items() if match.sure),
            )
        )
    groups = dict.fromkeys(case.group for case in cases)
    return {
        "domains": sorted(registry),
        "groups": {
            g: _summary([c for c in cases if c.group == g]) for g in groups
        },
        "cases": [
            {
                "id": c.id,
                "group": c.group,
                "expected": list(c.expected),
                "matched": list(c.matched),
                "sure": list(c.sure),
                "scores": c.scores,
                "missed": c.missed,
                "kept": c.kept,
                "unsure": c.unsure,
            }
            for c in cases
        ],
    }


def _read_cases(cases_file: Path | str) -> list[dict[str, Any]]:
    """Return the cases of *cases_file*, each with every key it needs."""
    cases = yaml.safe_load(Path(cases_file).read_text())["cases"]
    for number, raw in enumerate(cases, start=1):
        missing = [key for key in _CASE_KEYS if key not in raw]
        if missing:
            raise ValueError(
                f"{cases_file}: case {raw.get('id', number)!r} has no "
                f"{', '.join(missing)}"
            )
    return cases


def _summary(cases: Sequence[ContextCase]) -> dict[str, Any]:
    ordered = sorted(case.score for case in cases)
    last = len(ordered) - 1
    return {
        "contexts": len(cases),
        "belong": sum(bool(case.expected) for case in cases),
        "missed": sum(case.missed for case in cases),
        "kept": sum(case.kept for case in cases),
        "unsure": sum(case.unsure for case in cases),
        "scores": [round(ordered[last * q // 4], 3) for q in range(5)],
    }


def format_context_text(report: dict[str, Any]) -> str:
    """Render the report of :func:`run_context_eval` as plain text."""
    lines = [
        f"Domains: {', '.join(report['domains'])}",
        "",
        f"{'contexts':<28}{'n':>4}{'belong':>8}{'missed':>8}{'kept':>6}"
        f"{'unsure':>8}"
        f"  scores (min, quartiles, max)",
    ]
    for name, g in report["groups"].items():
        scores = " ".join(f"{s:>7.3f}" for s in g["scores"])
        lines.append(
            f"{name:<28}{g['contexts']:>4}{g['belong']:>8}{g['missed']:>8}"
            f"{g['kept']:>6}{g['unsure']:>8}  {scores}"
        )
    for error in ("missed", "kept"):
        lines += ["", f"{error}:"]
        lines += [
            f"  {c['id']} ({c['group']}): {c['scores']}"
            for c in report["cases"]
            if c[error]
        ]
    return "\n".join(lines)


__all__ = ["ContextCase", "format_context_text", "run_context_eval"]
