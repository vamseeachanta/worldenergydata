# ABOUTME: CLI commands for Canadian oil and gas data operations
# ABOUTME: Provides collect, analyze, and UWI validation for AER and BCER data

"""
Canada CLI Commands

Provides command-line interface for Canadian oil and gas data operations
including data collection from AER (Alberta) and BCER (British Columbia),
analysis, and UWI validation.

Usage:
    worldenergydata canada <command> [options]

Examples:
    worldenergydata canada collect --provinces AB BC
    worldenergydata canada analyze --province AB
    worldenergydata canada status --verbose
    worldenergydata canada validate-uwi 100/06-01-048-09W4/0
"""

import re
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Annotated, List, Literal, Optional
from uuid import uuid4

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from worldenergydata.cli.verdicts import completion_line

# Initialize console
console = Console()

# Create Canada Typer app
app = typer.Typer(
    name="canada",
    help="Canadian oil & gas data operations (AER/BCER)",
    no_args_is_help=True,
)


class Province(str, Enum):
    """Canadian provinces with oil and gas data."""

    AB = "AB"  # Alberta
    BC = "BC"  # British Columbia


class DataType(str, Enum):
    """Data type options for collection."""

    wells = "wells"
    production = "production"
    facilities = "facilities"
    licenses = "licenses"
    all = "all"


class OutputFormat(str, Enum):
    """Output format options."""

    json = "json"
    parquet = "parquet"
    csv = "csv"
    excel = "excel"


# Province configuration
PROVINCE_CONFIG = {
    "AB": {
        "name": "Alberta",
        "regulator": "AER",
        "full_name": "Alberta Energy Regulator",
    },
    "BC": {
        "name": "British Columbia",
        "regulator": "BCER",
        "full_name": "BC Energy Regulator",
    },
}


@app.command()
def collect(
    provinces: List[Province] = typer.Option(
        [Province.AB],
        "--provinces",
        "-p",
        help="Provinces: AB (Alberta), BC (British Columbia)",
    ),
    data_types: List[DataType] = typer.Option(
        [DataType.wells],
        "--types",
        "-t",
        help="Data types: wells, production, facilities, licenses, all",
    ),
    output: Path = typer.Option(
        Path("./data/canada"),
        "--output",
        "-o",
        help="Output directory for collected data",
    ),
    format: OutputFormat = typer.Option(
        OutputFormat.csv, "--format", "-f", help="Output format for collected data"
    ),
    start_date: Optional[str] = typer.Option(
        None, "--start-date", help="Start date for data collection (YYYY-MM-DD)"
    ),
    end_date: Optional[str] = typer.Option(
        None, "--end-date", help="End date for data collection (YYYY-MM-DD)"
    ),
    verbose: bool = typer.Option(
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """
    Collect data from Canadian regulators.

    Downloads oil and gas data from AER (Alberta Energy Regulator)
    and BCER (BC Energy Regulator) for the specified data types.

    Examples:
        worldenergydata canada collect --provinces AB
        worldenergydata canada collect --provinces AB BC --types wells production
        worldenergydata canada collect --types all --format csv
    """
    try:
        # Convert 'all' to all data types
        types_to_collect = []
        for t in data_types:
            if t == DataType.all:
                types_to_collect = [
                    DataType.wells.value,
                    DataType.production.value,
                    DataType.facilities.value,
                    DataType.licenses.value,
                ]
                break
            else:
                types_to_collect.append(t.value)

        province_list = [p.value for p in provinces]

        # Display collection parameters
        params_table = Table(show_header=False)
        params_table.add_column("Parameter", style="dim")
        params_table.add_column("Value")

        params_table.add_row("Provinces", ", ".join(province_list))
        params_table.add_row("Data Types", ", ".join(types_to_collect))
        params_table.add_row("Output Directory", str(output))
        params_table.add_row("Output Format", format.value)
        if start_date:
            params_table.add_row("Start Date", start_date)
        if end_date:
            params_table.add_row("End Date", end_date)

        console.print(
            Panel(params_table, title="Collection Parameters", border_style="cyan")
        )

        # Create output directory
        output.mkdir(parents=True, exist_ok=True)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(
                "[cyan]Initializing Canada data collection...", total=100
            )

            try:
                from worldenergydata.canada.canada import Canada

                progress.update(
                    task, advance=10, description="[cyan]Loading Canada module..."
                )

                # Build configuration
                cfg = {
                    "basename": "canada",
                    "module": "canada",
                    "provinces": province_list,
                    "data_types": types_to_collect,
                    "output": {
                        "directory": str(output),
                        "format": format.value,
                    },
                    "date_range": {
                        "start": start_date,
                        "end": end_date,
                    },
                }

                progress.update(
                    task, advance=20, description="[cyan]Connecting to regulators..."
                )

                # Run the collection through Canada router
                canada = Canada()
                result_cfg = canada.router(cfg)

                progress.update(
                    task, advance=50, description="[cyan]Processing data..."
                )

                collected = result_cfg.get("canada", {}).get("data_collected", [])

                progress.update(
                    task, advance=20, description="[cyan]Completing collection..."
                )

                if verbose:
                    console.print(f"\n[dim]Configuration result: {result_cfg}[/dim]")

                # Create results table
                results_table = Table(
                    title="Collection Results",
                    show_header=True,
                    header_style="bold cyan",
                )
                results_table.add_column("Province", style="dim")
                results_table.add_column("Data Type")
                results_table.add_column("Status")

                for prov in province_list:
                    for dt in types_to_collect:
                        key = f"{prov}_{dt}"
                        if key in collected or dt in collected:
                            results_table.add_row(
                                PROVINCE_CONFIG[prov]["name"],
                                dt,
                                "[green]Collected[/green]",
                            )
                        else:
                            results_table.add_row(
                                PROVINCE_CONFIG[prov]["name"],
                                dt,
                                "[yellow]Pending[/yellow]",
                            )

                console.print(results_table)
                requested = [
                    f"{p}_{dt}" for p in province_list for dt in types_to_collect
                ]
                done = [
                    f"{p}_{dt}"
                    for p in province_list
                    for dt in types_to_collect
                    if f"{p}_{dt}" in collected or dt in collected
                ]
                console.print(completion_line("Data collection", requested, done))
                console.print(f"[dim]Data saved to: {output}[/dim]")

            except ImportError as e:
                progress.update(task, completed=100)
                console.print(
                    f"[yellow]Warning:[/yellow] Could not import Canada module: {e}"
                )
                console.print("[dim]Ensure all dependencies are installed.[/dim]")
                raise typer.Exit(1)

    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command()
def analyze(
    province: Optional[Province] = typer.Option(
        None,
        "--province",
        "-p",
        help="Province to analyze: AB (Alberta), BC (British Columbia)",
    ),
    field: Optional[str] = typer.Option(
        None, "--field", "-f", help="Field name to analyze"
    ),
    operator: Optional[str] = typer.Option(
        None, "--operator", help="Operator name to filter analysis"
    ),
    include_economics: bool = typer.Option(
        False,
        "--include-economics",
        help="Include economic analysis (production value, etc.)",
    ),
    output: Path = typer.Option(
        Path("./reports/canada"),
        "--output",
        "-o",
        help="Output directory for analysis results",
    ),
    data_path: Path = typer.Option(
        Path("./data/canada"),
        "--data-path",
        help="Input directory containing Canada data",
    ),
    verbose: bool = typer.Option(
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """
    Run Canadian data analysis.

    Performs analysis on Canadian oil and gas data including production
    statistics, well counts, and optionally economic metrics.

    Examples:
        worldenergydata canada analyze
        worldenergydata canada analyze --province AB
        worldenergydata canada analyze --field "PEMBINA" --include-economics
    """
    try:
        # Display analysis parameters
        params_table = Table(show_header=False)
        params_table.add_column("Parameter", style="dim")
        params_table.add_column("Value")

        if province:
            params_table.add_row("Province", PROVINCE_CONFIG[province.value]["name"])
        if field:
            params_table.add_row("Field", field)
        if operator:
            params_table.add_row("Operator", operator)
        params_table.add_row("Include Economics", "Yes" if include_economics else "No")
        params_table.add_row("Data Path", str(data_path))
        params_table.add_row("Output", str(output))

        console.print(
            Panel(params_table, title="Analysis Parameters", border_style="cyan")
        )

        # Create output directory
        output.mkdir(parents=True, exist_ok=True)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(
                "[cyan]Running Canadian data analysis...", total=100
            )

            try:
                from worldenergydata.canada.analysis import CanadaAnalysis

                progress.update(
                    task, advance=20, description="[cyan]Loading analysis module..."
                )

                # Build analysis configuration
                config = {
                    "input_path": str(data_path),
                    "output_path": str(output),
                    "province": province.value if province else None,
                    "field": field,
                    "operator": operator,
                    "include_economics": include_economics,
                }

                progress.update(task, advance=20, description="[cyan]Loading data...")

                analysis = CanadaAnalysis(config)
                results = analysis.run()

                progress.update(
                    task, advance=40, description="[cyan]Generating report..."
                )

                # Save results
                import json

                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                results_file = (
                    output / f"canada_analysis_{timestamp}_{uuid4().hex}.json"
                )

                with open(results_file, "x") as f:
                    json.dump(results, f, indent=2, default=str)

                progress.update(
                    task, advance=20, description="[cyan]Completing analysis..."
                )

                if verbose:
                    console.print(f"\n[dim]Results: {results}[/dim]")

                console.print("\n[green]Analysis completed successfully[/green]")
                console.print(f"[dim]Results saved to: {results_file}[/dim]")

            except ImportError as e:
                progress.update(task, completed=100)
                console.print(
                    f"[yellow]Warning:[/yellow] Could not import analysis module: {e}"
                )
                console.print(
                    "[dim]Run 'worldenergydata canada collect' first to download data.[/dim]"
                )
                raise typer.Exit(1)
            except FileNotFoundError:
                progress.update(task, completed=100)
                console.print(
                    "[yellow]Warning:[/yellow] No Canada data found. "
                    "Run 'worldenergydata canada collect' first."
                )
                raise typer.Exit(1)

    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command("validate-uwi")
def validate_uwi(
    uwi: str = typer.Argument(
        ..., help="Canadian UWI to validate (e.g., '100/06-01-048-09W4/0')"
    ),
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Show detailed validation information"),
    ] = False,
    province: Annotated[
        Literal["auto", "AB", "BC"],
        typer.Option("--province", help="Resolve W6 border locations with AB or BC."),
    ] = "auto",
) -> None:
    """
    Validate and parse a Canadian UWI.

    Accept compact or separated DLS text with an event and a boolean verbose
    flag. Province must be auto, AB or BC. In W6 range 13, townships 076–088,
    auto accepts only forms valid in both provinces. Use --province AB or BC
    for province-specific codes. This checks format and component bounds
    without establishing whether a surveyed parcel exists.

    Examples:
        worldenergydata canada validate-uwi 100/06-01-048-09W4/0
        worldenergydata canada validate-uwi 100062604809W400
        worldenergydata canada validate-uwi "102113600605W4 2"
    """
    try:
        if not isinstance(uwi, str) or not isinstance(verbose, bool):
            raise TypeError("Expected UWI text and a boolean verbose flag")
        if not isinstance(province, str) or province not in ("auto", "AB", "BC"):
            raise ValueError("Expected auto, AB or BC")
        # DLS components and Alberta codes: AER, UWI Description, pp. 2-9.
        # https://static.aer.ca/prd/documents/applications/UWI-Description.pdf
        cleaned = uwi.replace("/", "").replace("-", "").replace(" ", "").upper()
        errors = []
        validation_result = {
            "survey_system": cleaned[:1],
            "location_exception": cleaned[1:3],
            "lsd": cleaned[3:5],
            "section": cleaned[5:7],
            "township": cleaned[7:10],
            "range": cleaned[10:12],
            "meridian": cleaned[12:14],
        }
        if len(cleaned) not in (15, 16):
            errors.append("DLS UWI must contain 15 or 16 characters")
        if validation_result["survey_system"] != "1":
            errors.append("Invalid DLS survey system")
        meridian = validation_result["meridian"]
        # B.C. Ministry of Energy, Petroleum Tenure presentation, slide 30.
        # Compare fixed-width fields. The component checks below reject
        # non-digits. Range 13 straddles the provincial boundary.
        in_bc = (
            meridian == "W6"
            and "076" <= validation_result["township"] <= "088"
            and "13" <= validation_result["range"] <= "26"
        )
        in_alberta = meridian in {"W4", "W5", "W6"} and (
            not in_bc or validation_result["range"] == "13"
        )
        if (province == "BC" and not in_bc) or (province == "AB" and not in_alberta):
            errors.append("Location outside the selected province")
        # In auto mode both sets of rules apply where the bounds overlap.
        bc = in_bc and province != "AB"
        alberta = in_alberta and province != "BC"
        exception = validation_result["location_exception"]
        # Numeric, oil sands, quadrant/road allowance and water source codes.
        pattern = (
            r"00|0[2-9]|[1-9][0-9]|[A-H][A-HJ-NP-Z]|[A-DSW][02-9]|[FO][1-9]"
            if alberta and not bc
            else r"[0-9]{2}"
        )
        if not re.fullmatch(pattern, exception) or (bc and exception == "01"):
            errors.append("Invalid location exception")

        max_range = {"W4": 30, "W5": 30, "W6": 26 if bc else 14}.get(meridian, 34)
        for component, maximum in (
            ("lsd", 16),
            ("section", 36),
            ("township", 126),
            ("range", max_range),
        ):
            value = validation_result[component]
            if not re.fullmatch("[0-9]+", value) or not 1 <= int(value) <= maximum:
                errors.append(f"Invalid {component}: '{value}' (must be 1-{maximum})")

        if not re.fullmatch("[WE][1-6]", meridian):
            errors.append(f"Invalid meridian: '{meridian}'")
        # BC Energy Regulator, Unique Well Identifier Format, p. 1.
        # Position 15 is numeric in B.C. and the event never uses 1.
        event = cleaned[14:]
        padding = "[0-9]" if bc and not alberta else "0"
        if len(event) == 2 and re.fullmatch(padding, event[0]):
            event = event[1]
        validation_result["event_sequence"] = event
        if not re.fullmatch("[02-9]" if alberta or bc else "[0-9]", event):
            errors.append(f"Invalid event sequence: '{event}'")
        if errors and alberta and bc:
            errors.append("For province-specific codes use --province AB or BC")

        # Display results
        if not errors:
            console.print(
                Panel(
                    f"[bold green]Valid Canadian UWI[/bold green]\n\n"
                    f"Input: {uwi}\n"
                    "Format: DLS (Dominion Land Survey)",
                    border_style="green",
                )
            )
        else:
            console.print(
                Panel(
                    f"[bold red]Invalid UWI[/bold red]\n\n"
                    f"Input: {uwi}\n"
                    f"Errors: {'; '.join(errors)}",
                    border_style="red",
                )
            )

        # Show parsed components
        components_table = Table(
            title="UWI Components", show_header=True, header_style="bold cyan"
        )
        components_table.add_column("Component")
        components_table.add_column("Value")
        components_table.add_column("Description")

        components_table.add_row(
            "Survey System", validation_result["survey_system"], "1 = DLS"
        )
        components_table.add_row(
            "Location Exception",
            validation_result["location_exception"],
            "Location exception code",
        )
        if validation_result["lsd"]:
            components_table.add_row(
                "LSD", validation_result["lsd"], "Legal Subdivision (1-16)"
            )
        if validation_result["section"]:
            components_table.add_row(
                "Section", validation_result["section"], "Section (1-36)"
            )
        if validation_result["township"]:
            components_table.add_row(
                "Township", validation_result["township"], "Township number"
            )
        if validation_result["range"]:
            components_table.add_row(
                "Range", validation_result["range"], "Range number"
            )
        if validation_result["meridian"]:
            components_table.add_row(
                "Meridian", validation_result["meridian"], "Survey meridian"
            )
        if validation_result["event_sequence"]:
            components_table.add_row(
                "Event Sequence",
                validation_result["event_sequence"],
                "Event sequence code",
            )

        console.print(components_table)

        # Format examples
        if verbose or errors:
            console.print("\n[dim]Valid Canadian UWI formats:[/dim]")
            console.print("[dim]  100/06-01-048-09W4/0  (standard DLS format)[/dim]")
            console.print("[dim]  100062604809W400     (compact format)[/dim]")
            console.print("[dim]  102113600605W4 2     (with event code)[/dim]")
            console.print("\n[dim]Components: DLL/AA-BB-CCC-DD-WM/S[/dim]")
            console.print(
                "[dim]  D = Survey system, LL = Location exception, AA = LSD[/dim]"
            )
            console.print("[dim]  BB = Section, CCC = Township, DD = Range[/dim]")
            console.print("[dim]  W = Direction, M = Meridian, S = Sequence[/dim]")

        if errors:
            raise typer.Exit(1)

    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        raise typer.Exit(1)


@app.command()
def status(
    data_path: Path = typer.Option(
        Path("./data/canada"), "--data-path", "-d", help="Path to Canada data directory"
    ),
    verbose: bool = typer.Option(
        False, "--verbose", "-v", help="Show detailed status information"
    ),
) -> None:
    """
    Show Canadian data status.

    Displays information about available Canadian oil and gas data
    including file counts, data freshness, and province coverage.

    Examples:
        worldenergydata canada status
        worldenergydata canada status --verbose
    """
    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("[cyan]Loading Canada data status...", total=100)

            status_data = {
                "data_files": 0,
                "data_size_mb": 0,
                "data_types": {},
                "provinces_covered": [],
                "last_updated": "Unknown",
            }

            progress.update(
                task, advance=30, description="[cyan]Checking data directories..."
            )

            if data_path.exists():
                total_files = 0
                total_size = 0
                data_types_found = {}
                provinces_found = set()

                for f in data_path.rglob("*"):
                    if f.is_file():
                        total_files += 1
                        total_size += f.stat().st_size

                        stem = f.stem.lower()
                        parent = f.parent.name.lower()

                        # Check for data types
                        for dtype in ["wells", "production", "facilities", "licenses"]:
                            if dtype in stem or dtype in parent:
                                data_types_found[dtype] = (
                                    data_types_found.get(dtype, 0) + 1
                                )
                                break

                        # Check for provinces
                        for prov in ["ab", "alberta", "bc", "british_columbia"]:
                            if re.search(
                                rf"(?<![a-z0-9]){prov}(?![a-z0-9])", f"{stem} {parent}"
                            ):
                                if prov in ["ab", "alberta"]:
                                    provinces_found.add("AB")
                                elif prov in ["bc", "british_columbia"]:
                                    provinces_found.add("BC")

                        # Track last modified
                        mtime = datetime.fromtimestamp(f.stat().st_mtime)
                        if status_data["last_updated"] == "Unknown":
                            status_data["last_updated"] = mtime.isoformat()
                        else:
                            existing = datetime.fromisoformat(
                                status_data["last_updated"]
                            )
                            if mtime > existing:
                                status_data["last_updated"] = mtime.isoformat()

                status_data["data_files"] = total_files
                status_data["data_size_mb"] = total_size / 1_000_000
                status_data["data_types"] = data_types_found
                status_data["provinces_covered"] = sorted(list(provinces_found))

            progress.update(task, advance=70, description="[cyan]Formatting results...")

        # Create status table
        table = Table(
            title="Canada Data Status", show_header=True, header_style="bold cyan"
        )

        table.add_column("Metric", style="dim")
        table.add_column("Value", justify="right")

        if status_data["data_files"] > 0:
            table.add_row("Data Files", f"{status_data['data_files']:,}")
            table.add_row("Data Size", f"{status_data['data_size_mb']:.2f} MB")
            table.add_row(
                "Last Updated",
                (
                    status_data["last_updated"][:19]
                    if status_data["last_updated"] != "Unknown"
                    else "Unknown"
                ),
            )
            if status_data["provinces_covered"]:
                province_names = [
                    PROVINCE_CONFIG[p]["name"] for p in status_data["provinces_covered"]
                ]
                table.add_row("Provinces Covered", ", ".join(province_names))
        else:
            table.add_row("Data Files", "[yellow]No data files found[/yellow]")

        table.add_row("", "")
        table.add_row("Data Directory", str(data_path))

        console.print(table)

        # Show provinces breakdown
        if verbose:
            provinces_table = Table(
                title="Province Coverage", show_header=True, header_style="bold cyan"
            )
            provinces_table.add_column("Province")
            provinces_table.add_column("Regulator")
            provinces_table.add_column("Status")

            for prov_code, prov_info in PROVINCE_CONFIG.items():
                if prov_code in status_data["provinces_covered"]:
                    provinces_table.add_row(
                        prov_info["name"],
                        prov_info["full_name"],
                        "[green]Data Available[/green]",
                    )
                else:
                    provinces_table.add_row(
                        prov_info["name"],
                        prov_info["full_name"],
                        "[yellow]No data[/yellow]",
                    )

            console.print(provinces_table)

        # Show data types breakdown
        if status_data["data_types"] and verbose:
            types_table = Table(
                title="Data Types Breakdown", show_header=True, header_style="bold cyan"
            )
            types_table.add_column("Data Type")
            types_table.add_column("Files", justify="right")
            types_table.add_column("Status")

            all_types = ["wells", "production", "facilities", "licenses"]
            for dtype in all_types:
                count = status_data["data_types"].get(dtype, 0)
                if count > 0:
                    types_table.add_row(
                        dtype.capitalize(), str(count), "[green]Available[/green]"
                    )
                else:
                    types_table.add_row(
                        dtype.capitalize(), "0", "[yellow]Not collected[/yellow]"
                    )

            console.print(types_table)

        console.print(
            "\n[dim]Use 'worldenergydata canada collect' to download data[/dim]"
        )
        console.print("[dim]Use 'worldenergydata canada analyze' to run analysis[/dim]")

    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.callback()
def callback() -> None:
    """
    Canadian oil and gas data operations.

    Access Canadian oil and gas data from AER (Alberta Energy Regulator)
    and BCER (BC Energy Regulator) including well information,
    production statistics, facilities, and licenses.
    """
    pass
