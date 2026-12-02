"""Scoring and analysis over kit-selection records. Pure, no I/O.

A *record* is one selection outcome:

    {
      "id", "task", "source", "engine",
      "kits": [{"name", "score"}, ...],     # kits resolve_kits would deliver
      "expect": {kits_include, kits_forbid},
    }

``build_report`` turns a list of records into a structured report: per-case
verdicts, cross-kit interference (which kit out-ranks another on that kit's
own self-probe) and engine drift (selection ran without embeddings).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

# The engines of a selection with embeddings; anything else (``bm25``,
# ``bm25+rerank``) means the embedding model was unavailable.
EXPECTED_ENGINES = {"hybrid", "hybrid+rerank"}

# Finding kinds that make a case "fail".
FAILING_KINDS = {"missing-kit", "forbidden-kit", "engine-drift"}

# Number of top kits credited with "capturing" a kit's slot when the kit is
# absent from its own probe entirely.
_DISPLACER_CAP = 3


def _kit_names(rec: dict[str, Any]) -> list[str]:
    return [str(k.get("name")) for k in (rec.get("kits") or [])]


def verdict_for(rec: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a list of findings (empty == PASS) for one record."""
    findings: list[dict[str, Any]] = []
    kits = set(_kit_names(rec))
    expect = rec.get("expect") or {}
    for kit in expect.get("kits_include") or []:
        if kit not in kits:
            findings.append({"kind": "missing-kit", "kit": kit})
    for kit in expect.get("kits_forbid") or []:
        if kit in kits:
            findings.append({"kind": "forbidden-kit", "kit": kit})
    if rec.get("engine") not in EXPECTED_ENGINES:
        findings.append({"kind": "engine-drift", "engine": rec.get("engine")})
    return findings


def self_probe_displacement(
    rec: dict[str, Any],
) -> tuple[str | None, int | None, list[str]]:
    """For a kit's own self-probe, who out-ranks it?

    Returns ``(own_kit, self_rank, displacers)``. ``self_rank`` is the kit's
    index in its own ranked results (0 = top), or ``None`` when it is absent.
    ``displacers`` are the kits that ranked above it (or the top few that
    captured its slot when it is absent). All ``(None, None, [])`` for cases
    that are not single-kit self-probes.
    """
    if rec.get("source") != "self-probe":
        return None, None, []
    include = (rec.get("expect") or {}).get("kits_include") or []
    if len(include) != 1:
        return None, None, []
    own = include[0]
    ranked = _kit_names(rec)
    if own in ranked:
        idx = ranked.index(own)
        return own, idx, ranked[:idx]
    return own, None, ranked[:_DISPLACER_CAP]


def build_report(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Turn selection records into a scored report."""
    cases: list[dict[str, Any]] = []
    engine_drift: list[str] = []
    # displacer kit -> {displaced kit: count}
    interference: dict[str, dict[str, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    for rec in records:
        cid = str(rec.get("id"))
        findings = verdict_for(rec)
        own, self_rank, displacers = self_probe_displacement(rec)
        for displacer in displacers:
            if own:
                interference[displacer][own] += 1
        if rec.get("engine") not in EXPECTED_ENGINES:
            engine_drift.append(cid)
        cases.append(
            {
                "id": cid,
                "source": rec.get("source"),
                "engine": rec.get("engine"),
                "task": rec.get("task"),
                "kits": _kit_names(rec),
                "findings": findings,
                "self_kit": own,
                "self_rank": self_rank,
                "displaced_by": displacers if self_rank != 0 else [],
                "passed": not any(f["kind"] in FAILING_KINDS for f in findings),
            }
        )

    failing = [c for c in cases if not c["passed"]]
    return {
        "totals": {
            "cases": len(cases),
            "passed": len(cases) - len(failing),
            "failed": len(failing),
        },
        "cases": cases,
        "interference_tally": {
            displacer: {
                "count": sum(displaced.values()),
                "displaces": dict(displaced),
            }
            for displacer, displaced in sorted(
                interference.items(),
                key=lambda kv: -sum(kv[1].values()),
            )
        },
        "engine_drift": engine_drift,
    }


def fmt_findings(findings: list[dict[str, Any]]) -> str:
    """Render a case's findings on one line."""
    parts = []
    for f in findings:
        if f["kind"] in ("missing-kit", "forbidden-kit"):
            parts.append(f"{f['kind']}={f['kit']}")
        elif f["kind"] == "engine-drift":
            parts.append(f"engine-drift={f['engine']}")
    return "; ".join(parts)


def format_text(report: dict[str, Any]) -> str:
    """Render a human-readable report (for the CLI)."""
    t = report["totals"]
    out: list[str] = ["=" * 72]
    out.append(
        f"KIT-SELECTION EVAL  —  {t['cases']} cases: "
        f"{t['passed']} passed, {t['failed']} failed"
    )
    out.append("=" * 72)

    out.append("\n## Failing cases")
    failing = [c for c in report["cases"] if not c["passed"]]
    if not failing:
        out.append("  (none)")
    for c in failing:
        out.append(f"  x {c['id']}  top={c['kits'][:3]}")
        out.append(f"      {fmt_findings(c['findings'])}")

    out.append(
        "\n## Cross-kit interference (one kit out-ranking another's probe)"
    )
    interference = report.get("interference_tally") or {}
    if not interference:
        out.append("  (none)")
    for displacer, info in interference.items():
        displaced = ", ".join(
            f"{kit}x{n}" for kit, n in info["displaces"].items()
        )
        out.append(
            f"  {displacer}: out-ranks {info['count']} probe(s): {displaced}"
        )

    if report["engine_drift"]:
        out.append("\n## WARNING engine drift (ran without embeddings)")
        out.extend(f"  {cid}" for cid in report["engine_drift"])
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# before/after regression diff (evaluate the impact of a kit change)
# --------------------------------------------------------------------------- #
def _pass_map(report: dict[str, Any]) -> dict[str, bool]:
    return {c["id"]: bool(c["passed"]) for c in report.get("cases", [])}


def _self_resolution_map(report: dict[str, Any]) -> dict[str, bool]:
    """kit -> did its own self-probe select it (no missing-kit)."""
    out: dict[str, bool] = {}
    for c in report.get("cases", []):
        kit = c.get("self_kit")
        if not kit:
            continue
        missing = any(
            f.get("kind") == "missing-kit" and f.get("kit") == kit
            for f in c.get("findings", [])
        )
        out[kit] = not missing
    return out


def _self_rank_map(report: dict[str, Any]) -> dict[str, int | None]:
    return {
        c["self_kit"]: c.get("self_rank")
        for c in report.get("cases", [])
        if c.get("self_kit")
    }


def diff_reports(
    baseline: dict[str, Any], candidate: dict[str, Any]
) -> dict[str, Any]:
    """Compare two reports to show what a kit change moved.

    Surfaces cases that flipped pass/fail, kits that started/stopped being
    selected by their own probe, and rank shifts in a kit's own probe. Pure
    over the two report dicts.
    """
    b_pass, c_pass = _pass_map(baseline), _pass_map(candidate)
    common_ids = b_pass.keys() & c_pass.keys()

    b_res, c_res = (
        _self_resolution_map(baseline),
        _self_resolution_map(candidate),
    )
    common_kits = b_res.keys() & c_res.keys()

    b_rank, c_rank = _self_rank_map(baseline), _self_rank_map(candidate)
    rank_shifts = [
        {"kit": k, "baseline_rank": b_rank[k], "candidate_rank": c_rank[k]}
        for k in sorted(b_rank.keys() & c_rank.keys())
        if b_rank[k] != c_rank[k]
    ]

    return {
        "totals": {
            "baseline": baseline.get("totals"),
            "candidate": candidate.get("totals"),
        },
        "newly_failing": sorted(
            i for i in common_ids if b_pass[i] and not c_pass[i]
        ),
        "newly_passing": sorted(
            i for i in common_ids if not b_pass[i] and c_pass[i]
        ),
        "kits": {
            "newly_missing": sorted(
                k for k in common_kits if b_res[k] and not c_res[k]
            ),
            "newly_resolving": sorted(
                k for k in common_kits if not b_res[k] and c_res[k]
            ),
        },
        "rank_shifts": rank_shifts,
        "added_cases": sorted(c_pass.keys() - b_pass.keys()),
        "removed_cases": sorted(b_pass.keys() - c_pass.keys()),
    }


def format_diff_text(diff: dict[str, Any]) -> str:
    """Render a before/after diff for the CLI."""
    bt, ct = diff["totals"]["baseline"], diff["totals"]["candidate"]
    out: list[str] = [
        "=" * 72,
        "KIT-SELECTION EVAL DIFF (baseline -> candidate)",
    ]
    if bt and ct:
        out.append(
            f"  cases {bt['cases']}->{ct['cases']}, "
            f"passed {bt['passed']}->{ct['passed']}, "
            f"failed {bt['failed']}->{ct['failed']}"
        )
    out.append("=" * 72)

    def _section(title: str, items: list[Any]) -> None:
        out.append(f"\n## {title}")
        if not items:
            out.append("  (none)")
        else:
            out.extend(f"  {i}" for i in items)

    _section("Regressions — newly failing cases", diff["newly_failing"])
    _section("Improvements — newly passing cases", diff["newly_passing"])
    _section(
        "Kits their own probe STOPPED selecting",
        diff["kits"]["newly_missing"],
    )
    _section(
        "Kits their own probe STARTED selecting",
        diff["kits"]["newly_resolving"],
    )
    _section(
        "Self-probe rank shifts",
        [
            f"{s['kit']}: rank {s['baseline_rank']} -> {s['candidate_rank']}"
            for s in diff["rank_shifts"]
        ],
    )
    _section("Cases added (candidate only)", diff["added_cases"])
    _section("Cases removed (baseline only)", diff["removed_cases"])
    return "\n".join(out)
