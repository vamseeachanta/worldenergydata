"""JSON-only command adapter for the scope cross-check against held ranges (#1900)."""

import json
from pathlib import Path

import typer


def cost_crosscheck(
    scope_file: Path = typer.Argument(..., help="JSON scope file"),
    root: Path = typer.Option(
        Path("."),
        "--root",
        help="Repository root holding data/modules/cost",
    ),
) -> None:
    """Compare scope quantities and quotes with held industry ranges, as JSON."""
    from worldenergydata.cost.scope_crosscheck import cross_check, load_scope_json

    try:
        try:
            payload = scope_file.read_bytes()
        except OSError:
            raise ValueError("scope JSON file could not be read") from None
        result = cross_check(load_scope_json(payload), root=root)
    except (ValueError, UnicodeError) as error:
        typer.echo(json.dumps({"error": str(error)}, allow_nan=False))
        raise typer.Exit(code=1) from error
    typer.echo(json.dumps(result, allow_nan=False))
