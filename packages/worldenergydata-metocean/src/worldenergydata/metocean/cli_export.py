# ABOUTME: Data export commands for metocean CLI.
# ABOUTME: Provides commands to export data in CSV, JSON, and NetCDF formats.

"""
Metocean CLI Export Commands

Commands for exporting metocean data to various file formats.
"""

import csv
from pathlib import Path
from typing import Optional

import typer
from rich.progress import Progress, SpinnerColumn, TextColumn

from worldenergydata.metocean.cli_fetch import (
    export_observations_to_file,
    export_water_level_to_file,
)
from worldenergydata.metocean.cli_utils import SourceChoice, console, parse_date
from worldenergydata.metocean.clients import COOPSClient, FetchResult, NDBCClient
from worldenergydata.metocean.constants import DataSource
from worldenergydata.metocean.exceptions import ValidationError
from worldenergydata.metocean.utils import validate_datetime_range, validate_station_id

# Export commands group
export_app = typer.Typer(help="Export data to files")


def _fetch_for_export(
    station: str, source: SourceChoice, start: Optional[str], end: Optional[str]
) -> FetchResult:
    """Fetch an NDBC or CO-OPS station for paired YYYY-MM-DD dates or live data."""
    if not isinstance(source, str) or source not in (
        SourceChoice.ndbc,
        SourceChoice.coops,
    ):
        raise typer.BadParameter("--source must be ndbc or coops")
    if not isinstance(station, str):
        raise typer.BadParameter("--station must be a station ID")
    try:
        station = validate_station_id(station, DataSource(source))
    except ValidationError as exc:
        raise typer.BadParameter(
            f"--station: {exc.details.get('reason', exc.message)}"
        ) from exc

    dates = None
    if start is not None or end is not None:
        message = "Supply both --start and --end as YYYY-MM-DD, or omit both"
        if not isinstance(start, str) or not isinstance(end, str):
            raise typer.BadParameter(message)
        try:
            first, last = parse_date(start), parse_date(end)
        except typer.Exit as exc:
            raise typer.BadParameter(message) from exc
        if (first.date().isoformat(), last.date().isoformat()) != (start, end):
            raise typer.BadParameter(message)
        try:
            dates = validate_datetime_range(first, last)
        except ValidationError as exc:
            raise typer.BadParameter("--start must be on or before --end") from exc

    client_type = NDBCClient if source == SourceChoice.ndbc else COOPSClient
    with client_type() as client:
        if dates is None:
            return client.fetch_realtime(station)
        return client.fetch_historical(station, *dates)


@export_app.command("csv")
def export_csv(
    output: Path = typer.Option(..., "--output", "-o", help="Output file path"),
    station: str = typer.Option(..., "--station", "-s", help="Station ID"),
    source: SourceChoice = typer.Option(
        SourceChoice.ndbc, "--source", help="Data source"
    ),
    start: Optional[str] = typer.Option(
        None, "--start", help="Start date (YYYY-MM-DD)"
    ),
    end: Optional[str] = typer.Option(None, "--end", help="End date (YYYY-MM-DD)"),
) -> None:
    """Export CSV to a file. Give both --start and --end or neither for live data."""
    if (
        not isinstance(output, Path)
        or not output.name.strip()
        or "\0" in str(output)
        or output.is_dir()
    ):
        raise typer.BadParameter("--output must name a file")
    with Progress(
        SpinnerColumn(),
        TextColumn("[cyan]Preparing station export..."),
        console=console,
    ) as progress:
        progress.add_task("fetch", total=None)

        try:
            result = _fetch_for_export(station, source, start, end)
            if source == SourceChoice.ndbc:
                headers = [
                    "station_id",
                    "observation_time",
                    "wave_height_m",
                    "dominant_wave_period_s",
                    "wind_speed_ms",
                    "wind_direction_deg",
                    "sea_surface_temp_c",
                    "pressure_hpa",
                ]
            else:
                headers = [
                    "station_id",
                    "observation_time",
                    "water_level_m",
                    "sigma",
                    "quality_flag",
                    "datum",
                ]
        except typer.BadParameter:
            raise
        except Exception as e:
            console.print(f"[red]Error fetching data: {e}[/red]")
            raise typer.Exit(1)

    if not result.data:
        console.print("[yellow]No data to export[/yellow]")
        raise typer.Exit(0)

    with open(output, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)

        for obs in result.data:
            if source == SourceChoice.ndbc:
                row = [
                    obs.station_id,
                    obs.observation_time.isoformat(),
                    obs.wave_height_m,
                    obs.dominant_wave_period_s,
                    obs.wind_speed_ms,
                    obs.wind_direction_deg,
                    obs.sea_surface_temp_c,
                    obs.pressure_hpa,
                ]
            else:
                row = [
                    obs.station_id,
                    obs.observation_time.isoformat(),
                    obs.water_level_m,
                    obs.sigma,
                    obs.quality_flag,
                    obs.datum,
                ]
            writer.writerow(row)

    console.print(f"[green]Exported {len(result.data)} records to {output}[/green]")


@export_app.command("json")
def export_json(
    output: Path = typer.Option(..., "--output", "-o", help="Output file path"),
    station: str = typer.Option(..., "--station", "-s", help="Station ID"),
    source: SourceChoice = typer.Option(
        SourceChoice.ndbc, "--source", help="Data source"
    ),
    start: Optional[str] = typer.Option(
        None, "--start", help="Start date (YYYY-MM-DD)"
    ),
    end: Optional[str] = typer.Option(None, "--end", help="End date (YYYY-MM-DD)"),
) -> None:
    """Export JSON to a file. Give both --start and --end or neither for live data."""
    if (
        not isinstance(output, Path)
        or not output.name.strip()
        or "\0" in str(output)
        or output.is_dir()
    ):
        raise typer.BadParameter("--output must name a file")
    with Progress(
        SpinnerColumn(),
        TextColumn("[cyan]Preparing station export..."),
        console=console,
    ) as progress:
        progress.add_task("fetch", total=None)

        try:
            result = _fetch_for_export(station, source, start, end)
            if source == SourceChoice.ndbc:
                export_observations_to_file(result.data, output)
            else:
                export_water_level_to_file(result.data, output)
        except typer.BadParameter:
            raise
        except Exception as e:
            console.print(f"[red]Error fetching data: {e}[/red]")
            raise typer.Exit(1)

    console.print(f"[green]Exported {len(result.data)} records to {output}[/green]")


@export_app.command("netcdf")
def export_netcdf(
    output: Path = typer.Option(..., "--output", "-o", help="Output file path"),
    station: str = typer.Option(..., "--station", "-s", help="Station ID"),
    source: SourceChoice = typer.Option(
        SourceChoice.ndbc, "--source", help="Data source"
    ),
    start: Optional[str] = typer.Option(
        None, "--start", help="Start date (YYYY-MM-DD)"
    ),
    end: Optional[str] = typer.Option(None, "--end", help="End date (YYYY-MM-DD)"),
) -> None:
    """Export data to CF-compliant NetCDF."""
    try:
        import netCDF4  # noqa: F401
    except ImportError:
        console.print(
            "[yellow]NetCDF export requires netCDF4 package.[/yellow]\n"
            "[dim]Install with: pip install netCDF4[/dim]"
        )
        raise typer.Exit(1)

    # The command printed a note and exited 0 without writing --output (#2506).
    console.print(
        f"[yellow]NetCDF export is not implemented; nothing was written to {output} "
        f"for station {station}.[/yellow]"
    )
    console.print("[dim]Consider using CSV or JSON export for now.[/dim]")
    raise typer.Exit(1)
