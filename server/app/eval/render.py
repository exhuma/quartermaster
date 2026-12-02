"""Rich presentation for the eval CLI. All ``rich`` imports live here.

``report.py`` stays pure (data only); this module turns its report/diff dicts
into console output. It renders the same fields the plain ``format_text`` /
``format_diff_text`` show, so the two views stay in sync. Only the interactive
CLI uses this; the MCP tool and REST job service render nothing.
"""

from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

from .report import fmt_findings


def build_progress(*, disable: bool) -> Progress:
    """A progress bar bound to stderr, so it never pollutes stdout output.

    ``disable`` no-ops it (for non-TTY / piped runs), keeping CI logs clean.
    """
    return Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=Console(stderr=True),
        transient=False,
        disable=disable,
    )


def _totals_panel(report: dict[str, Any]) -> Panel:
    t = report["totals"]
    failed = t["failed"]
    style = "red" if failed else "green"
    body = (
        f"[bold]{t['cases']}[/bold] cases  ·  "
        f"[green]{t['passed']} passed[/green]  ·  "
        f"[{'red' if failed else 'dim'}]{failed} failed[/]"
    )
    return Panel(body, title="Kit-selection eval", border_style=style)


def render_report(report: dict[str, Any], console: Console) -> None:
    """Render a full report to ``console`` as panels and tables."""
    console.print(_totals_panel(report))

    failing = [c for c in report["cases"] if not c["passed"]]
    if failing:
        table = Table(title="Failing cases", title_style="bold red")
        table.add_column("case", style="cyan", no_wrap=True)
        table.add_column("top kits")
        table.add_column("findings")
        for c in failing:
            table.add_row(
                c["id"],
                ", ".join(c["kits"][:3]) or "—",
                fmt_findings(c["findings"]),
            )
        console.print(table)
    else:
        console.print("[green]No failing cases.[/green]")

    interference = report.get("interference_tally") or {}
    if interference:
        table = Table(
            title="Cross-kit interference (one kit out-ranking another's probe)"
        )
        table.add_column("displacer", style="cyan")
        table.add_column("probes", justify="right")
        table.add_column("out-ranks")
        for displacer, info in interference.items():
            displaced = ", ".join(
                f"{kit}×{n}" for kit, n in info["displaces"].items()
            )
            table.add_row(displacer, str(info["count"]), displaced)
        console.print(table)

    if report["engine_drift"]:
        console.print(
            Panel(
                ", ".join(report["engine_drift"]),
                title="WARNING · engine drift (selection without embeddings)",
                border_style="yellow",
            )
        )


def _diff_totals_panel(diff: dict[str, Any]) -> Panel:
    bt, ct = diff["totals"]["baseline"], diff["totals"]["candidate"]
    if bt and ct:
        body = (
            f"cases {bt['cases']}→{ct['cases']}  ·  "
            f"passed {bt['passed']}→{ct['passed']}  ·  "
            f"failed {bt['failed']}→{ct['failed']}"
        )
    else:
        body = "(totals unavailable)"
    regressed = bool(diff["newly_failing"] or diff["kits"]["newly_missing"])
    return Panel(
        body,
        title="Kit-selection eval diff (baseline → candidate)",
        border_style="red" if regressed else "green",
    )


def render_diff(diff: dict[str, Any], console: Console) -> None:
    """Render a before/after diff to ``console``."""
    console.print(_diff_totals_panel(diff))

    def _section(title: str, items: list[Any], style: str) -> None:
        # A styled header line then the items; a single-column table would
        # squeeze these long titles into a narrow column and wrap them badly.
        console.print(f"\n[{style} bold]{title}[/]")
        if items:
            for item in items:
                console.print(f"  {item}")
        else:
            console.print("  [dim](none)[/dim]")

    _section("Regressions — newly failing", diff["newly_failing"], "red")
    _section("Improvements — newly passing", diff["newly_passing"], "green")
    _section(
        "Kits their own probe STOPPED selecting",
        diff["kits"]["newly_missing"],
        "red",
    )
    _section(
        "Kits their own probe STARTED selecting",
        diff["kits"]["newly_resolving"],
        "green",
    )
    _section(
        "Self-probe rank shifts",
        [
            f"{s['kit']}: rank {s['baseline_rank']} → {s['candidate_rank']}"
            for s in diff["rank_shifts"]
        ],
        "cyan",
    )
    _section("Cases added (candidate only)", diff["added_cases"], "dim")
    _section("Cases removed (baseline only)", diff["removed_cases"], "dim")
