# ABOUTME: CLI commands for Mexico CNH oil and gas data operations
# ABOUTME: Provides scrape, analyze, and validation commands for Mexican data

"""
Mexico CNH CLI Commands

Provides command-line interface for Mexican oil and gas data operations
including Selenium-based scraping from CNH SIH dashboard, open data downloads,
and Clave del Pozo (well key) validation.

Usage:
    worldenergydata mexico-cnh <command> [options]

Examples:
    worldenergydata mexico-cnh scrape --types production wells
    worldenergydata mexico-cnh download-open-data --output ./data/mexico_cnh
    worldenergydata mexico-cnh status --verbose
    worldenergydata mexico-cnh validate-clave 01-58-030-036-00006-00
"""

import re
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Annotated, List, Optional

import typer
from pydantic import validate_call
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from worldenergydata.cli.verdicts import completion_line

# Initialize console
console = Console()

# Create Mexico CNH Typer app
app = typer.Typer(
    name="mexico-cnh",
    help="Mexico CNH oil & gas data operations (Selenium scraping)",
    no_args_is_help=True,
)


class DataType(str, Enum):
    """Data type options for collection."""

    production = "production"
    wells = "wells"
    fields = "fields"
    contracts = "contracts"
    reserves = "reserves"
    all = "all"


class OutputFormat(str, Enum):
    """Output format options."""

    json = "json"
    parquet = "parquet"
    csv = "csv"
    excel = "excel"


class DataSource(str, Enum):
    """Data source options."""

    sih = "sih"  # Sistema de Informacion de Hidrocarburos (requires Selenium)
    open_data = "open_data"  # Datos Abiertos (direct download)
    all = "all"


# Data source configuration
DATA_SOURCES = {
    "sih": {
        "name": "SIH Dashboard",
        "full_name": "Sistema de Informacion de Hidrocarburos",
        "requires_selenium": True,
        "url": "https://sih.hidrocarburos.gob.mx",
    },
    "open_data": {
        "name": "Datos Abiertos",
        "full_name": "CNH Open Data Portal",
        "requires_selenium": False,
        "url": "https://datos.gob.mx/busca/organization/cnh",
    },
}


@app.command()
def scrape(
    data_types: List[DataType] = typer.Option(
        [DataType.production],
        "--types",
        "-t",
        help="Data types: production, wells, fields, contracts, reserves, all",
    ),
    headless: bool = typer.Option(
        True,
        "--headless/--no-headless",
        help="Run browser in headless mode",
    ),
    output: Path = typer.Option(
        Path("./data/mexico_cnh"),
        "--output",
        "-o",
        help="Output directory for scraped data",
    ),
    format: OutputFormat = typer.Option(
        OutputFormat.csv,
        "--format",
        "-f",
        help="Output format for scraped data",
    ),
    timeout: int = typer.Option(
        60,
        "--timeout",
        help="Page load timeout in seconds",
    ),
    start_date: Optional[str] = typer.Option(
        None,
        "--start-date",
        help="Start date for data scraping (YYYY-MM-DD)",
    ),
    end_date: Optional[str] = typer.Option(
        None,
        "--end-date",
        help="End date for data scraping (YYYY-MM-DD)",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Enable verbose output",
    ),
) -> None:
    """
    Scrape data from CNH SIH dashboard (requires Selenium).

    Downloads oil and gas data from the CNH Sistema de Informacion de
    Hidrocarburos (SIH) dashboard using Selenium WebDriver.

    Note: Requires Chrome/Chromium and ChromeDriver to be installed.

    Examples:
        worldenergydata mexico-cnh scrape --types production
        worldenergydata mexico-cnh scrape --types wells fields --no-headless
        worldenergydata mexico-cnh scrape --types all --format csv
    """
    try:
        # Convert 'all' to all data types
        types_to_scrape = []
        for t in data_types:
            if t == DataType.all:
                types_to_scrape = [
                    DataType.production.value,
                    DataType.wells.value,
                    DataType.fields.value,
                    DataType.contracts.value,
                    DataType.reserves.value,
                ]
                break
            else:
                types_to_scrape.append(t.value)

        # Display scraping parameters
        params_table = Table(show_header=False)
        params_table.add_column("Parameter", style="dim")
        params_table.add_column("Value")

        params_table.add_row("Data Types", ", ".join(types_to_scrape))
        params_table.add_row("Browser Mode", "Headless" if headless else "Visible")
        params_table.add_row("Output Directory", str(output))
        params_table.add_row("Output Format", format.value)
        params_table.add_row("Timeout", f"{timeout} seconds")
        if start_date:
            params_table.add_row("Start Date", start_date)
        if end_date:
            params_table.add_row("End Date", end_date)

        console.print(
            Panel(params_table, title="Scraping Parameters", border_style="cyan")
        )

        # Create output directory
        output.mkdir(parents=True, exist_ok=True)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(
                "[cyan]Initializing Mexico CNH data scraping...", total=100
            )

            try:
                from worldenergydata.mexico_cnh.mexico_cnh import MexicoCNH

                progress.update(
                    task, advance=10, description="[cyan]Loading Mexico CNH module..."
                )

                # Build configuration
                cfg = {
                    "basename": "mexico_cnh",
                    "module": "mexico_cnh",
                    "data_types": types_to_scrape,
                    "scraper": {
                        "headless": headless,
                        "timeout": timeout,
                    },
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
                    task, advance=20, description="[cyan]Initializing Selenium..."
                )

                # Run the scraping through Mexico CNH router
                mexico = MexicoCNH()
                result_cfg = mexico.router(cfg)

                progress.update(task, advance=50, description="[cyan]Scraping data...")

                scraped = result_cfg.get("mexico_cnh", {}).get("data_scraped", [])

                progress.update(
                    task, advance=20, description="[cyan]Completing scraping..."
                )

                if verbose:
                    console.print(f"\n[dim]Configuration result: {result_cfg}[/dim]")

                # Create results table
                results_table = Table(
                    title="Scraping Results",
                    show_header=True,
                    header_style="bold cyan",
                )
                results_table.add_column("Data Type")
                results_table.add_column("Status")
                results_table.add_column("Records", justify="right")

                for dt in types_to_scrape:
                    if dt in scraped or any(dt in s for s in scraped):
                        record_count = result_cfg.get("mexico_cnh", {}).get(
                            f"{dt}_count", "N/A"
                        )
                        results_table.add_row(
                            dt.capitalize(),
                            "[green]Scraped[/green]",
                            str(record_count),
                        )
                    else:
                        results_table.add_row(
                            dt.capitalize(),
                            "[yellow]Pending[/yellow]",
                            "-",
                        )

                console.print(results_table)
                console.print(
                    completion_line(
                        "Data scraping",
                        types_to_scrape,
                        [
                            dt
                            for dt in types_to_scrape
                            if dt in scraped or any(dt in s for s in scraped)
                        ],
                    )
                )
                console.print(f"[dim]Data saved to: {output}[/dim]")

            except ImportError as e:
                progress.update(task, completed=100)
                console.print(
                    f"[yellow]Warning:[/yellow] Could not import Mexico CNH module: {e}"
                )
                console.print(
                    "[dim]Ensure Selenium and ChromeDriver are installed.[/dim]"
                )
                console.print(
                    "[dim]Install with: pip install selenium webdriver-manager[/dim]"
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


@app.command("download-open-data")
def download_open_data(
    data_types: List[DataType] = typer.Option(
        [DataType.production],
        "--types",
        "-t",
        help="Data types to download: production, wells, fields, contracts, reserves, all",
    ),
    output: Path = typer.Option(
        Path("./data/mexico_cnh/open_data"),
        "--output",
        "-o",
        help="Output directory for downloaded data",
    ),
    format: OutputFormat = typer.Option(
        OutputFormat.csv,
        "--format",
        "-f",
        help="Output format for downloaded data",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Enable verbose output",
    ),
) -> None:
    """
    Download data from CNH open data portal (no Selenium needed).

    Downloads oil and gas data from the CNH Datos Abiertos portal
    using direct HTTP requests. This is faster than scraping but
    may have less current data than the SIH dashboard.

    Examples:
        worldenergydata mexico-cnh download-open-data
        worldenergydata mexico-cnh download-open-data --types production wells
        worldenergydata mexico-cnh download-open-data --format parquet
    """
    try:
        # Convert 'all' to all data types
        types_to_download = []
        for t in data_types:
            if t == DataType.all:
                types_to_download = [
                    DataType.production.value,
                    DataType.wells.value,
                    DataType.fields.value,
                    DataType.contracts.value,
                    DataType.reserves.value,
                ]
                break
            else:
                types_to_download.append(t.value)

        # Display download parameters
        params_table = Table(show_header=False)
        params_table.add_column("Parameter", style="dim")
        params_table.add_column("Value")

        params_table.add_row("Data Types", ", ".join(types_to_download))
        params_table.add_row("Output Directory", str(output))
        params_table.add_row("Output Format", format.value)
        params_table.add_row("Source", DATA_SOURCES["open_data"]["full_name"])

        console.print(
            Panel(params_table, title="Download Parameters", border_style="cyan")
        )

        # Create output directory
        output.mkdir(parents=True, exist_ok=True)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(
                "[cyan]Downloading from CNH Open Data portal...", total=100
            )

            try:
                from worldenergydata.mexico_cnh.mexico_cnh import MexicoCNH

                progress.update(
                    task, advance=20, description="[cyan]Loading Mexico CNH module..."
                )

                # Build configuration for open data download
                cfg = {
                    "basename": "mexico_cnh",
                    "module": "mexico_cnh",
                    "source": "open_data",
                    "data_types": types_to_download,
                    "output": {
                        "directory": str(output),
                        "format": format.value,
                    },
                }

                progress.update(
                    task, advance=30, description="[cyan]Connecting to CNH..."
                )

                # Run the download through Mexico CNH router
                mexico = MexicoCNH()
                result_cfg = mexico.router(cfg)

                progress.update(
                    task, advance=30, description="[cyan]Processing data..."
                )

                downloaded = result_cfg.get("mexico_cnh", {}).get("data_downloaded", [])

                progress.update(
                    task, advance=20, description="[cyan]Completing download..."
                )

                if verbose:
                    console.print(f"\n[dim]Configuration result: {result_cfg}[/dim]")

                # Create results table
                results_table = Table(
                    title="Download Results",
                    show_header=True,
                    header_style="bold cyan",
                )
                results_table.add_column("Data Type")
                results_table.add_column("Status")
                results_table.add_column("File Size", justify="right")

                for dt in types_to_download:
                    if dt in downloaded:
                        file_size = result_cfg.get("mexico_cnh", {}).get(
                            f"{dt}_size", "N/A"
                        )
                        results_table.add_row(
                            dt.capitalize(),
                            "[green]Downloaded[/green]",
                            str(file_size),
                        )
                    else:
                        results_table.add_row(
                            dt.capitalize(),
                            "[yellow]Pending[/yellow]",
                            "-",
                        )

                console.print(results_table)
                console.print(
                    completion_line("Download", types_to_download, downloaded)
                )
                console.print(f"[dim]Data saved to: {output}[/dim]")

            except ImportError as e:
                progress.update(task, completed=100)
                console.print(
                    f"[yellow]Warning:[/yellow] Could not import Mexico CNH module: {e}"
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


@app.command("validate-clave")
@validate_call(config={"strict": True})
def validate_clave(
    clave: Annotated[str, typer.Argument(help="Mexican well key (Clave del Pozo)")],
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Show detailed validation information"),
    ] = False,
) -> None:
    """
    Validate and parse a Mexican well key (Clave del Pozo).

    Pass 17 ASCII digits plus an optional two-digit extension, either compact
    or in groups separated by hyphens or spaces. Well type 00 is invalid.
    The well code contains the operator registration and consecutive well number.
    The verbose flag also shows the compact key.

    Examples:
        worldenergydata mexico-cnh validate-clave 01-58-030-036-00006-00
        worldenergydata mexico-cnh validate-clave 0158030036000060001 --verbose
    """
    # CNH Annex I, section 4.III(d). Preserve leading zeros in both parts.
    # https://sidof.segob.gob.mx/notas/docFuente/5709565
    key = clave.strip().replace(" ", "-")
    if "-" in key and not re.fullmatch(
        r"[0-9]{2}-[0-9]{2}-[0-9]{3}-[0-9]{3}-?[0-9]{5}-[0-9]{2}(-[0-9]{2})?", key
    ):
        console.print("[red]Invalid Clave del Pozo. Check field boundaries.[/red]")
        raise typer.Exit(1)
    digits = key.replace("-", "")
    if not re.fullmatch(r"(?!00)[0-9]{17}([0-9]{2})?", digits):
        console.print(
            "[red]Invalid Clave del Pozo. Expected 17 or 19 digits and a well type.[/red]"
        )
        raise typer.Exit(1)

    console.print(
        "[green]Valid Clave del Pozo format[/green] (code assignments unchecked)"
    )
    table = Table(title="Clave Components")
    table.add_column("Component")
    table.add_column("Value")
    table.add_row("Well Type", digits[:2])
    table.add_row("Field 2", digits[2:4])
    table.add_row("Field 3", digits[4:7])
    table.add_row("Well Code", digits[7:15])
    table.add_row("Operator Registration", digits[7:10])
    table.add_row("Well Number", digits[10:15])
    table.add_row("Field 5", digits[15:17])
    if digits[17:]:
        table.add_row("Extension", digits[17:])
    console.print(table)
    if verbose:
        console.print(f"Compact key: {digits}")
        console.print("Example with extension: 01-58-030-036-00006-00-01")


@app.command()
@validate_call(config={"strict": True})
def status(
    data_path: Annotated[
        Path,
        typer.Option("--data-path", "-d", help="Path to Mexico CNH data directory"),
    ] = Path("./data/mexico_cnh"),
    check_selenium: Annotated[
        bool,
        typer.Option(
            "--check-selenium", help="Check if Selenium and ChromeDriver are available"
        ),
    ] = False,
    verbose: Annotated[
        bool, typer.Option("--verbose", "-v", help="Show detailed status information")
    ] = False,
) -> None:
    """
    Show Mexico CNH data status.

    Supply a directory path. A missing directory has no coverage. Count
    nonempty data files, including gzip-compressed files, and ignore bulk
    download receipts. The verbose flag shows sources and types. A filename
    tag takes precedence over the nearest matching directory, up to and
    including the selected directory. The Selenium check is optional.

    Examples:
        worldenergydata mexico-cnh status
        worldenergydata mexico-cnh status --check-selenium
        worldenergydata mexico-cnh status --verbose
    """
    if data_path.exists() and not data_path.is_dir():
        raise typer.BadParameter("Expected a directory.", param_hint="--data-path")

    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(
                "[cyan]Loading Mexico CNH data status...", total=100
            )

            status_data = {
                "data_files": 0,
                "empty_files": 0,
                "data_size_mb": 0,
                "data_types": {},
                "sources": [],
                "last_updated": "Unknown",
                "selenium_available": None,
            }

            progress.update(
                task, advance=30, description="[cyan]Checking data directories..."
            )

            all_types = [item.value for item in DataType if item != DataType.all]
            if data_path.exists():
                total_files = 0
                total_size = 0
                data_types_found = {}
                sources_found = set()

                supported = {".csv", ".json", ".parquet", ".xls", ".xlsx"}
                # BulkProductionClient writes <sha256>.<uuid hex>.json per download.
                receipt = re.compile(r"[0-9a-f]{64}\.[0-9a-f]{32}\.json", re.I)
                # Give "." and ".." their directory names, keeping named symlinks.
                root = (
                    data_path.resolve() if data_path.name in ("", "..") else data_path
                )
                # Filenames can combine tags, e.g. open_data_wells_2025.csv.
                tags = "|".join([*all_types, *DATA_SOURCES])
                file_tag = re.compile(rf"(?<![a-z0-9])({tags})(?![a-z0-9])")
                for f in root.rglob("*"):
                    data_file = f.with_suffix("") if f.suffix.lower() == ".gz" else f
                    if (
                        data_file.suffix.lower() not in supported
                        or receipt.fullmatch(data_file.name)
                        or not f.is_file()
                    ):
                        continue
                    stat = f.stat()
                    if stat.st_size == 0:
                        status_data["empty_files"] += 1
                        continue
                    total_files += 1
                    total_size += stat.st_size
                    # Only whole directory names count, from the file up to root.
                    names = file_tag.findall(data_file.stem.lower())
                    folders = f.parent.relative_to(root.parent).parts
                    names.extend(part.lower() for part in reversed(folders))
                    sources_found.update(DATA_SOURCES.keys() & names)
                    for dtype in names:
                        if dtype in all_types:
                            data_types_found[dtype] = data_types_found.get(dtype, 0) + 1
                            break

                    # Track last modified
                    mtime = datetime.fromtimestamp(stat.st_mtime)
                    if status_data["last_updated"] == "Unknown":
                        status_data["last_updated"] = mtime.isoformat()
                    else:
                        existing = datetime.fromisoformat(status_data["last_updated"])
                        if mtime > existing:
                            status_data["last_updated"] = mtime.isoformat()

                status_data["data_files"] = total_files
                status_data["data_size_mb"] = total_size / 1_000_000
                status_data["data_types"] = data_types_found
                status_data["sources"] = sorted(list(sources_found))

            progress.update(
                task, advance=40, description="[cyan]Checking dependencies..."
            )

            # Check Selenium availability if requested
            if check_selenium:
                try:
                    from selenium import webdriver  # noqa: F401
                    from selenium.webdriver.chrome.service import Service  # noqa: F401

                    status_data["selenium_available"] = True
                except ImportError:
                    status_data["selenium_available"] = False

            progress.update(task, advance=30, description="[cyan]Formatting results...")

        # Create status table
        table = Table(
            title="Mexico CNH Data Status",
            show_header=True,
            header_style="bold cyan",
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
            if status_data["sources"]:
                source_names = [DATA_SOURCES[s]["name"] for s in status_data["sources"]]
                table.add_row("Data Sources", ", ".join(source_names))
        else:
            table.add_row("Data Files", "[yellow]No data files found[/yellow]")

        if status_data["empty_files"]:
            table.add_row("Empty Files", str(status_data["empty_files"]))
        table.add_row("", "")
        table.add_row("Data Directory", str(data_path))

        if status_data["selenium_available"] is not None:
            if status_data["selenium_available"]:
                table.add_row("Selenium", "[green]Available[/green]")
            else:
                table.add_row("Selenium", "[red]Not installed[/red]")

        console.print(table)

        # Show data sources info
        if verbose:
            sources_table = Table(
                title="Data Sources",
                show_header=True,
                header_style="bold cyan",
            )
            sources_table.add_column("Source")
            sources_table.add_column("Full Name")
            sources_table.add_column("Requires Selenium")
            sources_table.add_column("Status")

            for source_id, source_info in DATA_SOURCES.items():
                selenium_req = "Yes" if source_info["requires_selenium"] else "No"
                if source_id in status_data["sources"]:
                    status_str = "[green]Data Available[/green]"
                else:
                    status_str = "[yellow]No data[/yellow]"
                sources_table.add_row(
                    source_info["name"],
                    source_info["full_name"],
                    selenium_req,
                    status_str,
                )

            console.print(sources_table)

        # Show data types breakdown
        if verbose:
            types_table = Table(
                title="Data Types Breakdown",
                show_header=True,
                header_style="bold cyan",
            )
            types_table.add_column("Data Type")
            types_table.add_column("Files", justify="right")
            types_table.add_column("Status")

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
            "\n[dim]Use 'worldenergydata mexico-cnh scrape' to scrape SIH data[/dim]"
        )
        console.print(
            "[dim]Use 'worldenergydata mexico-cnh download-open-data' for direct downloads[/dim]"
        )

    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.callback()
def callback() -> None:
    """
    Mexico CNH oil and gas data operations.

    Access Mexican oil and gas data from CNH (Comision Nacional de
    Hidrocarburos) including production statistics, well information,
    field data, and contract details.

    Data Sources:
        - SIH Dashboard: Requires Selenium for web scraping
        - Open Data Portal: Direct HTTP download (no Selenium)
    """
    pass
