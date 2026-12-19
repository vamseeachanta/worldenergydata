"""JSON-only command adapter for the concept CAPEX/OPEX/ABEX entry point (#1925)."""

import json
from pathlib import Path

import typer


def cost_estimate(
    scope_file: Path = typer.Argument(..., help="JSON concept scope file"),
    benchmarks: Path = typer.Option(
        Path("reports/cost/unit_cost_benchmarks.csv"),
        "--benchmarks",
        help="Project unit-cost benchmark CSV",
    ),
    indices: Path = typer.Option(
        Path("data/modules/cost/curated/cost_component_timeseries.csv"),
        "--indices",
        help="Cost index time series CSV used for escalation",
    ),
) -> None:
    """Return CAPEX, OPEX and ABEX for one concept in a stated money year as JSON."""
    from worldenergydata.cost.concept_estimate import estimate_concept, scope_from_json
    from worldenergydata.cost.scope_check import load_scope_json

    try:
        try:
            payload = scope_file.read_bytes()
        except OSError:
            raise ValueError("scope JSON file could not be read") from None
        scope, money_year, held_out = scope_from_json(load_scope_json(payload))
        result = estimate_concept(
            scope,
            money_year,
            benchmark_path=benchmarks,
            indices_path=indices,
            held_out_projects=held_out,
        )
    except (ValueError, UnicodeError, FileNotFoundError) as error:
        typer.echo(json.dumps({"error": str(error)}, allow_nan=False))
        raise typer.Exit(code=1) from error
    except OSError as error:
        typer.echo(json.dumps({"error": "an input table could not be read"}))
        raise typer.Exit(code=1) from error
    typer.echo(json.dumps(result.as_dict(), allow_nan=False))
