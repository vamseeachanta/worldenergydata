"""Lower Tertiary CLI commands.

Surface for portfolio-level analyses across the LT-2026 field roster.

Usage:
    worldenergydata lower-tertiary portfolio-economics --output-csv ... --output-html ...
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from worldenergydata.lower_tertiary.comprehensive_report import (
    assemble_comprehensive_report,
    render_all,
)
from worldenergydata.lower_tertiary.portfolio_analytics import (
    ANALYTICS_CSV_NAMES,
    portfolio_analytics_to_csv,
    portfolio_analytics_to_html,
    run_portfolio_analytics,
)
from worldenergydata.lower_tertiary.portfolio_economics import (
    portfolio_to_csv,
    portfolio_to_html,
    run_portfolio,
)

console = Console()
app = typer.Typer(
    name="lower-tertiary",
    help="Lower Tertiary portfolio analyses (10 GoM fields)",
    no_args_is_help=True,
)


def _check_outputs(output_html: Optional[Path], *csv_paths: Path) -> None:
    if output_html is None:
        return
    html = output_html.resolve()
    for csv in csv_paths:
        if html == csv.resolve() or (
            html.exists() and csv.exists() and html.samefile(csv)
        ):
            raise typer.BadParameter("--output-html must differ from CSV output paths")


@app.command("portfolio-economics")
def portfolio_economics(
    output_csv: Path = typer.Option(
        ...,
        "--output-csv",
        help="Path to write the per-field summary CSV",
    ),
    output_html: Optional[Path] = typer.Option(
        None,
        "--output-html",
        help="Optional path to write the buyer-presentable HTML report",
    ),
    discount_rate: float = typer.Option(
        0.10, "--discount-rate", help="Annual discount rate (e.g. 0.10 for 10%)"
    ),
    oil_price: float = typer.Option(
        70.0, "--oil-price", help="Base-case oil price in USD/bbl"
    ),
) -> None:
    """Run portfolio-level economics across all 10 LT-2026 fields."""
    if not -1 < discount_rate <= 1:
        raise typer.BadParameter(
            "--discount-rate must be greater than -1 and at most 1"
        )
    if not math.isfinite(oil_price):
        raise typer.BadParameter("--oil-price must be finite")
    _check_outputs(output_html, output_csv)
    run = run_portfolio(
        discount_rate=discount_rate,
        oil_price_usd_per_bbl=oil_price,
    )
    csv_path = portfolio_to_csv(run, output_csv)
    console.print(f"[green]Wrote CSV:[/] {csv_path}")
    if output_html is not None:
        html_path = portfolio_to_html(run, output_html)
        console.print(f"[green]Wrote HTML:[/] {html_path}")
    console.print(
        f"[bold]Fields analyzed:[/] {len(run.results)} &middot; "
        f"[bold]Total cum capex:[/] ${sum(r.capex_mm_usd for r in run.results):,.0f} M"
    )


@app.command("portfolio-analytics")
def portfolio_analytics(
    output_dir: Path = typer.Option(
        ...,
        "--output-dir",
        help="Directory to write the selected section CSVs",
    ),
    output_html: Optional[Path] = typer.Option(
        None,
        "--output-html",
        help="Optional path to write the combined HTML report",
    ),
    section: str = typer.Option(
        "all",
        "--section",
        help="Which section(s) to render: technology|operator|hse|cost_benchmark|all",
    ),
) -> None:
    """Run cross-field analytics across all 10 LT-2026 fields (#376)."""
    if section != "all" and section not in ANALYTICS_CSV_NAMES:
        console.print(
            f"[red]Unknown section {section!r}. Valid: {sorted(ANALYTICS_CSV_NAMES) + ['all']}[/]"
        )
        raise typer.Exit(code=1)
    _check_outputs(
        output_html, *(output_dir / name for name in ANALYTICS_CSV_NAMES.values())
    )
    run = run_portfolio_analytics()
    csv_paths = portfolio_analytics_to_csv(run, output_dir, section=section)
    for name, path in csv_paths.items():
        console.print(f"[green]Wrote {name} CSV:[/] {path}")
    if output_html is not None:
        html_path = portfolio_analytics_to_html(run, output_html)
        console.print(f"[green]Wrote HTML:[/] {html_path}")
    console.print(
        f"[bold]Sections rendered:[/] {section} &middot; "
        f"[bold]Fields:[/] {len(run.field_ids)}"
    )


@app.command("comprehensive-report")
def comprehensive_report(
    output_dir: Path = typer.Option(
        Path("reports/lower_tertiary"),
        "--output-dir",
        help="Directory to write the report outputs (MD + HTML + PDF)",
    ),
) -> None:
    """Assemble the LT comprehensive report (#377): MD + HTML + PDF."""
    result = assemble_comprehensive_report()
    paths = render_all(result, output_dir)
    for name, path in paths.items():
        console.print(f"[green]Wrote {name}:[/] {path}")
    console.print(
        f"[bold]Fields covered:[/] {len(result.economics_run.results)} &middot; "
        f"[bold]Executive findings:[/] {len(result.executive_summary)}"
    )
