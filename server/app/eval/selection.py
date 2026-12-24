"""
Retrieval-quality metrics for "task -> expected kits" selection pipelines.

A *selection pipeline* is anything that turns a free-text task into a ranked
list of kit names: ``resolve_kits``' hybrid retrieval, with or without its
rerank step, or a variant under study. Every pipeline runs over the same
cases and is scored here, so their numbers sit in one comparison table.

This module is pure: it scores rankings, it does not produce them (see
``runner.run_selection_eval``).

Metrics, per pipeline, over the *positive* cases (at least one expected kit):

* ``recall@k`` — share of a case's expected kits found in its top *k*,
  averaged over cases.
* ``precision@k`` — share of the top *k* that is expected. The denominator is
  the number of kits actually in the top *k*, so a pipeline that returns fewer
  than *k* kits is not penalised for the empty slots (an empty top *k* scores
  0).
* ``recall@all`` — recall over everything the pipeline delivers.
* ``mrr`` — mean reciprocal rank of the first expected kit (0 when none is
  returned).
* ``miss@5`` — share of cases with no expected kit in the top 5.

Over the positive cases that also name kits they must not select
(``kits_forbid``): a pipeline delivers up to ``limit`` kits however well
they fit the task, so a forbidden kit that the case's context does not leave
out often comes along; what matters is where it ranks.

* ``forbid@1`` — share of those cases whose first kit, the one
  ``resolve_kits`` inlines, is forbidden.
* ``ordered`` — share of those cases whose expected kits are all delivered
  and all rank ahead of every forbidden kit.

Over every case: ``mean_kits`` (kits delivered) and ``mean_tokens`` (the
approximate size of the ``resolve_kits``-style response for those kits).
Over the *negative* cases (no kit expected): ``empty_rate`` (the pipeline
returned nothing) and ``mean_kits``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from statistics import mean
from typing import Any, Protocol

from .corpus import Case

RECALL_KS = (1, 3, 5)
PRECISION_KS = (1, 3, 5)
MISS_K = 5


@dataclass(frozen=True)
class Ranking:
    """
    One pipeline's answer for one task.

    :param kits: Kit names, best first: everything the pipeline would deliver.
    :param engine: What produced the ranking (e.g. ``hybrid`` or ``bm25``),
        so a silent degrade is visible in the report.
    :param tokens: Tokens of the response that delivers *kits*.
    """

    kits: list[str]
    engine: str
    tokens: int = 0


class SelectionPipeline(Protocol):
    """A named task -> ranked kits function, compared by the harness."""

    name: str

    def rank(self, task: str, context: str | None = None) -> Ranking:
        """Return the ranked kits the pipeline would deliver for *task* in
        *context* (what the work is about; ``None`` for none)."""
        ...


@dataclass
class CaseResult:
    """A scored case: what was expected, what came back, at what size."""

    case_id: str
    source: str
    expected: list[str]
    kits: list[str]
    engine: str
    tokens: int
    forbidden: list[str] = field(default_factory=list)
    first_hit_rank: int | None = field(init=False)

    def __post_init__(self) -> None:
        wanted = set(self.expected)
        self.first_hit_rank = next(
            (i + 1 for i, k in enumerate(self.kits) if k in wanted), None
        )

    @property
    def ordered(self) -> bool | None:
        """Whether every expected kit is delivered ahead of every forbidden
        kit; ``None`` when the case forbids no kit or expects none."""
        if not self.forbidden or not self.expected:
            return None
        rank = {kit: i for i, kit in enumerate(self.kits)}
        if any(e not in rank for e in self.expected):
            return False
        last = max(rank[e] for e in self.expected)
        return all(rank.get(f, len(self.kits)) > last for f in self.forbidden)


def recall_at(expected: Sequence[str], kits: Sequence[str], k: int) -> float:
    """Return the share of *expected* found in the top *k* of *kits*."""
    if not expected:
        return 0.0
    top = set(kits[:k])
    return sum(1 for e in expected if e in top) / len(expected)


def precision_at(expected: Sequence[str], kits: Sequence[str], k: int) -> float:
    """Return the share of the (possibly shorter) top *k* that is expected."""
    top = list(kits[:k])
    if not top:
        return 0.0
    wanted = set(expected)
    return sum(1 for kit in top if kit in wanted) / len(top)


def _avg(values: list[float]) -> float:
    return round(mean(values), 4) if values else 0.0


def summarize(results: list[CaseResult]) -> dict[str, Any]:
    """
    Aggregate one pipeline's scored cases into the report metrics.

    :param results: The pipeline's results, one per case.
    :returns: ``{cases, positives, negatives, recall@k…, recall@all,
        precision@k…, mrr, miss@5, mean_kits, mean_tokens, forbid@1, ordered,
        negatives_empty_rate, negatives_mean_kits, engines}``.
    """
    pos = [r for r in results if r.expected]
    neg = [r for r in results if not r.expected]
    out: dict[str, Any] = {
        "cases": len(results),
        "positives": len(pos),
        "negatives": len(neg),
    }
    for k in RECALL_KS:
        out[f"recall@{k}"] = _avg(
            [recall_at(r.expected, r.kits, k) for r in pos]
        )
    for k in PRECISION_KS:
        out[f"precision@{k}"] = _avg(
            [precision_at(r.expected, r.kits, k) for r in pos]
        )
    out["recall@all"] = _avg(
        [recall_at(r.expected, r.kits, len(r.kits)) for r in pos]
    )
    out["mrr"] = _avg(
        [1 / r.first_hit_rank if r.first_hit_rank else 0.0 for r in pos]
    )
    out[f"miss@{MISS_K}"] = _avg(
        [
            0.0 if r.first_hit_rank and r.first_hit_rank <= MISS_K else 1.0
            for r in pos
        ]
    )
    out["mean_kits"] = _avg([float(len(r.kits)) for r in results])
    out["mean_tokens"] = round(_avg([float(r.tokens) for r in results]))
    guarded = [r for r in pos if r.ordered is not None]
    out["forbid@1"] = _avg(
        [
            1.0 if r.kits[:1] and r.kits[0] in r.forbidden else 0.0
            for r in guarded
        ]
    )
    out["ordered"] = _avg([1.0 if r.ordered else 0.0 for r in guarded])
    out["negatives_empty_rate"] = _avg([0.0 if r.kits else 1.0 for r in neg])
    out["negatives_mean_kits"] = _avg([float(len(r.kits)) for r in neg])
    engines: dict[str, int] = {}
    for r in results:
        engines[r.engine] = engines.get(r.engine, 0) + 1
    out["engines"] = dict(sorted(engines.items()))
    return out


def build_selection_report(
    cases: list[Case], results: dict[str, list[CaseResult]]
) -> dict[str, Any]:
    """
    Build the comparison report for several pipelines over the same cases.

    :param cases: The evaluated cases (for the corpus breakdown).
    :param results: Pipeline name -> its per-case results, in case order.
    :returns: ``{corpus, pipelines: {name: {overall, by_source}}, cases}``;
        ``cases`` lists each case with every pipeline's top 5 and the rank of
        its first expected kit, for drilling into misses.
    """
    sources = sorted({c.source for c in cases})
    corpus: dict[str, Any] = {
        "cases": len(cases),
        "negatives": sum(1 for c in cases if not c.kits_include),
        "by_source": {
            s: sum(1 for c in cases if c.source == s) for s in sources
        },
    }
    pipelines = {
        name: {
            "overall": summarize(rs),
            "by_source": {
                s: summarize([r for r in rs if r.source == s]) for s in sources
            },
        }
        for name, rs in results.items()
    }
    per_case = [
        {
            "id": c.id,
            "task": c.task,
            "context": c.context,
            "expected": c.kits_include,
            "forbidden": c.kits_forbid,
            "pipelines": {
                name: {
                    "top5": rs[i].kits[:MISS_K],
                    "first_hit_rank": rs[i].first_hit_rank,
                    "ordered": rs[i].ordered,
                    "kits": len(rs[i].kits),
                    "tokens": rs[i].tokens,
                }
                for name, rs in results.items()
            },
        }
        for i, c in enumerate(cases)
    ]
    return {"corpus": corpus, "pipelines": pipelines, "cases": per_case}


_COLUMNS = (
    "recall@1",
    "recall@3",
    "recall@5",
    "recall@all",
    "precision@3",
    "precision@5",
    "mrr",
    f"miss@{MISS_K}",
    "mean_kits",
    "mean_tokens",
    "forbid@1",
    "ordered",
    "negatives_empty_rate",
)


def _table(rows: list[tuple[str, dict[str, Any]]]) -> list[str]:
    widths = [max(len(c), 7) + 2 for c in _COLUMNS]
    head = f"{'pipeline':<24}" + "".join(
        f"{c:>{w}}" for c, w in zip(_COLUMNS, widths, strict=True)
    )
    lines = [head, "-" * len(head)]
    for label, m in rows:
        lines.append(
            f"{label:<24}"
            + "".join(
                f"{m[c]:>{w}}" for c, w in zip(_COLUMNS, widths, strict=True)
            )
        )
    return lines


def format_selection_text(report: dict[str, Any]) -> str:
    """Render the comparison report as a plain-text table."""
    corpus = report["corpus"]
    parts = ", ".join(f"{s}={n}" for s, n in corpus["by_source"].items())
    lines = [
        f"Selection eval: {corpus['cases']} cases ({parts}; "
        f"{corpus['negatives']} expect no kit)",
        "",
    ]
    rows: list[tuple[str, dict[str, Any]]] = []
    for name, p in report["pipelines"].items():
        rows.append((name, p["overall"]))
        rows.extend((f"  {s}", m) for s, m in p["by_source"].items())
    lines.extend(_table(rows))
    lines.append("")
    for name, p in report["pipelines"].items():
        lines.append(f"engines[{name}]: {p['overall']['engines']}")
    misses = [
        c
        for c in report["cases"]
        if c["expected"]
        and any(
            v["first_hit_rank"] is None or v["first_hit_rank"] > MISS_K
            for v in c["pipelines"].values()
        )
    ]
    if misses:
        lines += ["", f"Misses (no expected kit in a top {MISS_K}):"]
        lines += _case_lines(misses)
    disordered = [
        c
        for c in report["cases"]
        if any(v["ordered"] is False for v in c["pipelines"].values())
    ]
    if disordered:
        lines += ["", "Forbidden kit ahead of an expected kit:"]
        lines += _case_lines(disordered, forbidden=True)
    return "\n".join(lines)


def _case_lines(
    cases: list[dict[str, Any]], *, forbidden: bool = False
) -> list[str]:
    """List cases with their expected (and forbidden) kits and each
    pipeline's top 5."""
    lines = []
    for c in cases:
        line = f"  {c['id']}: expected {c['expected']}"
        if forbidden:
            line += f", forbidden {c['forbidden']}"
        lines.append(line)
        for name, v in c["pipelines"].items():
            lines.append(f"    {name}: {v['top5']}")
    return lines
