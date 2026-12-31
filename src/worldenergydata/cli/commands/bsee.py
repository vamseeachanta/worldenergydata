"""
BSEE CLI Commands

Provides command-line interface for BSEE (Bureau of Safety and Environmental
Enforcement) data operations including data retrieval, analysis, and reporting.

Usage:
    worldenergydata bsee <command> [options]

Examples:
    worldenergydata bsee analyze --block 759 --field "Jack"
    worldenergydata bsee report --type block --id 759 --format excel
    worldenergydata bsee data --api 608114001200
    worldenergydata bsee refresh --type well
"""

import os
import shutil
import subprocess
import sys
from datetime import datetime
from enum import Enum
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from worldenergydata.common.data_resolver import (
    DataNotFoundError,
    get_data_root,
    get_data_root_safe,
)

# Initialize console
console = Console()

# Create BSEE Typer app
app = typer.Typer(
    name="bsee",
    help="BSEE data operations and analysis",
    no_args_is_help=True,
)


class ReportType(str, Enum):
    """Report type options."""

    block = "block"
    field = "field"
    lease = "lease"
    well = "well"


class OutputFormat(str, Enum):
    """Output format options."""

    excel = "excel"
    json = "json"
    html = "html"
    pdf = "pdf"


class DataType(str, Enum):
    """Data type options for refresh."""

    well = "well"
    production = "production"
    block = "block"
    lease = "lease"
    platform = "platform"
    pipeline_permit = "pipeline_permit"
    deepwater_structure = "deepwater_structure"
    pipeline_location = "pipeline_location"
    infrastructure = "infrastructure"  # All 4 infrastructure types combined
    all = "all"


def _legacy_config() -> dict:
    """Resolve the packaged BSEE defaults against the selected data root."""
    import yaml

    path = Path(__file__).resolve().parents[2] / "base_configs/modules/bsee/bsee.yml"
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    root = get_data_root().resolve()

    def resolve(value):
        if isinstance(value, dict):
            return {key: resolve(item) for key, item in value.items()}
        if isinstance(value, str):
            return str(root / Path(value.replace("\\", "/")).relative_to("data"))
        return value

    cfg["parameters"]["filepath"] = resolve(cfg["parameters"]["filepath"])
    paths = cfg["parameters"]["filepath"]
    yearly = Path(paths["bin_dir"]) / "historical_production_yearly"
    if any(yearly.glob("*.bin")):
        paths["production"]["bin"] = str(yearly)
    cfg["meta"] = {"mode": "legacy"}
    return cfg


def _query_config(
    output: Path, *, api, block, lease, field=None, production=False
) -> dict:
    """Build one group in a working directory from optional CLI selectors.

    Selectors are API10/API12 digits, decimal block, lease or field text.
    None omits a selector. The internal production switch is boolean.

    ``production`` sets the ``production_data`` flag; ProductionRouter skips
    the production loader without it.
    """
    from worldenergydata.common.validation.rules import CommonRules

    if not isinstance(output, Path) or type(production) is not bool:
        raise TypeError("Expected a working directory and a production flag")
    for selector in (lease, field):
        if selector is not None and (
            not isinstance(selector, str) or not selector.strip()
        ):
            raise ValueError("Expected a nonempty lease or field")
    if api is not None and not (
        isinstance(api, str)
        and api.isascii()
        and (
            CommonRules.api_number_10().pattern.fullmatch(api)
            or CommonRules.api_number_12().pattern.fullmatch(api)
        )
    ):
        raise ValueError("No matching BSEE wells: expected a 10- or 12-digit API")
    if block is not None and not (
        isinstance(block, str) and block.isascii() and block.isdecimal()
    ):
        raise ValueError("No matching BSEE wells: expected a decimal block number")
    cfg = _legacy_config()
    if api and len(api) == 12 and not (block or lease or field):
        numbers = [api if api.startswith("0") else int(api)]
    else:
        import pandas as pd

        from worldenergydata.bsee.data.field_names import FieldNameResolver
        from worldenergydata.bsee.data.utils.api_well_normalizer import (
            normalize_api_well_number,
        )

        binary = Path(cfg["parameters"]["filepath"]["bin_dir"])
        wells = pd.read_pickle(binary / "borehole/mv_boreholes_all.bin")
        if block:
            # Missing neighbors promote integral block numbers to floats.
            blocks = normalize_api_well_number(wells["BOTM_BLOCK_NUMBER"])
            wells = wells[blocks == block]
        if lease:
            wells = wells[
                wells["BOTM_LEASE_NUMBER"].str.strip() == lease.replace("OCS-G-", "G")
            ]
        ids = normalize_api_well_number(wells["API_WELL_NUMBER"])
        ids = ids[ids.str.fullmatch(CommonRules.api_number_12().pattern, na=False)]
        if field:
            names = FieldNameResolver(binary).get_all_field_names()
            codes = [
                code
                for code, name in names.items()
                if name.casefold() == field.casefold()
            ]
            fields = pd.read_pickle(binary / "apiraw/mv_api_list_all.bin")
            matches = fields["BOTM_FLD_NAME_CD"].str.strip().isin([field, *codes])
            ids = ids[
                ids.isin(
                    normalize_api_well_number(fields.loc[matches, "API_WELL_NUMBER"])
                )
            ]
        if api:
            ids = ids[ids.str.startswith(api) if len(api) == 10 else ids == api]
        numbers = [
            number if number.startswith("0") else int(number) for number in ids.unique()
        ]
        if not numbers:
            raise ValueError("No matching BSEE wells")

    output = output.resolve()
    (output / "Data").mkdir(parents=True, exist_ok=True)
    cfg["Analysis"] = {
        "result_folder": str(output),
        "analysis_root_folder": str(output),
        "file_name_for_overwrite": "bsee",
    }
    cfg["data"] = {
        "api": api,
        "field": field,
        "block": block,
        "lease": lease,
        "refresh": False,
        "production_data": production,
        "groups": [{"api12": numbers, "bottom_block": None, "bottom_lease": None}],
    }
    cfg["bsee"] = {"data": cfg["data"].copy()}
    return cfg


def _bin_snapshot(folder: Path) -> dict[Path, tuple[int, int]]:
    """Modification time and size of each binary file under ``folder``."""
    if not folder.is_dir():
        return {}
    marks = {}
    for path in folder.rglob("*.bin"):
        if path.is_file():
            info = path.stat()
            marks[path] = (info.st_mtime_ns, info.st_size)
    return marks


def _production_record_count(data: object) -> int | None:
    """Production rows across the per-group ``{api12: DataFrame}`` results."""
    if not isinstance(data, list):
        return None
    total = 0
    for group in data:
        if not isinstance(group, dict):
            return None
        for frame in group.values():
            count = _record_count(frame)
            if count is None:
                return None
            total += count
    return total


def _record_count(data: object) -> int | None:
    """Record count; None when the data were not found or have no length."""
    if data is None or not hasattr(data, "__len__"):
        return None
    return len(data)


def retrieval_status(data: object) -> tuple[str, str]:
    """Return (records, status) cells; missing data never read as 0 or Available."""
    return count_status(_record_count(data))


def count_status(count: int | None) -> tuple[str, str]:
    """(records, status) cells for a record count; None means not found."""
    if count is None:
        return "Not established", "[yellow]Not found[/yellow]"
    if count == 0:
        return "0", "[yellow]Empty (0 records)[/yellow]"
    return f"{count:,}", "[green]Available[/green]"


def retrieval_closing_line(rows: list[tuple[str, str, str]] | None) -> str:
    """Close the data command; not-found or empty data types are named."""
    if not rows:
        return "\n[yellow]Data retrieval produced no results[/yellow]"
    short = [label for label, _count, status in rows if "Available" not in status]
    if short:
        return (
            f"\n[yellow]Data retrieval incomplete: {len(short)} of {len(rows)} "
            f"data types not found or empty ({', '.join(short)})[/yellow]"
        )
    return "\n[green]Data retrieval completed[/green]"


@app.command()
def analyze(
    block: Optional[str] = typer.Option(  # noqa: B008
        None, "--block", "-b", help="Block number to analyze (e.g., 759)"
    ),
    field: Optional[str] = typer.Option(  # noqa: B008
        None,
        "--field",
        "-f",
        help="Field name to analyze (e.g., 'Jack', 'Thunder Horse')",
    ),
    lease: Optional[str] = typer.Option(  # noqa: B008
        None, "--lease", "-l", help="Lease number to analyze (e.g., OCS-G-12345)"
    ),
    api: Optional[str] = typer.Option(  # noqa: B008
        None, "--api", "-a", help="API number to analyze (10 or 12 digit)"
    ),
    output: Path = typer.Option(  # noqa: B008
        Path("./reports"),  # noqa: B008
        "--output",
        "-o",
        help="Output directory for analysis results",
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """
    Analyze BSEE wells and drilling timelines.

    Select wells by decimal block, field or lease text, or API10/API12 digits.
    Omit unused selectors. Output is a directory path and verbose is a flag.

    Examples:
        worldenergydata bsee analyze --block 759
        worldenergydata bsee analyze --field "Jack" --verbose
        worldenergydata bsee analyze --api 608114001200
    """
    try:
        if not isinstance(output, Path) or type(verbose) is not bool:
            raise TypeError("Expected an output directory and a verbose flag")
        if not any([block, field, lease, api]):
            console.print(
                "[red]Error:[/red] At least one of --block, --field, --lease, or --api is required"
            )
            raise typer.Exit(1)

        # Display analysis parameters
        params_table = Table(show_header=False)
        params_table.add_column("Parameter", style="dim")
        params_table.add_column("Value")

        if block:
            params_table.add_row("Block", block)
        if field:
            params_table.add_row("Field", field)
        if lease:
            params_table.add_row("Lease", lease)
        if api:
            params_table.add_row("API", api)
        params_table.add_row("Output", str(output))

        console.print(
            Panel(params_table, title="Analysis Parameters", border_style="cyan")
        )

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("[cyan]Running BSEE analysis...", total=100)

            # Import and run analysis
            try:
                from worldenergydata.bsee.bsee import bsee as BSEEModule

                progress.update(
                    task, advance=20, description="[cyan]Loading BSEE module..."
                )

                # The loader writes Data/<API>.csv only for matches. Never
                # let a previous run supply that file for a missing well.
                with TemporaryDirectory() as working_dir:
                    cfg = _query_config(
                        Path(working_dir),
                        api=api,
                        block=block,
                        field=field,
                        lease=lease,
                    )
                    cfg["analysis"] = {"flag": True}
                    progress.update(
                        task, advance=30, description="[cyan]Running analysis..."
                    )
                    result_cfg = BSEEModule().router(cfg)
                    # Copy files only, preserving existing directory permissions.
                    for source in Path(working_dir).rglob("*"):
                        if source.is_file():
                            target = output / source.relative_to(working_dir)
                            target.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copyfile(source, target)

                progress.update(
                    task, advance=50, description="[cyan]Completing analysis..."
                )

                if verbose:
                    console.print(f"\n[dim]Configuration result: {result_cfg}[/dim]")

                console.print("\n[green]Analysis completed successfully[/green]")
                console.print(f"[dim]Results saved to: {output}[/dim]")

            except ImportError as e:
                progress.update(task, completed=100)
                console.print(
                    f"[yellow]Warning:[/yellow] Could not import BSEE module: {e}"
                )
                console.print("[dim]Ensure all dependencies are installed.[/dim]")
                raise typer.Exit(1)

    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose is True:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command()
def report(
    report_type: ReportType = typer.Option(  # noqa: B008
        ReportType.field, "--type", "-t", help="Type of report to generate"
    ),
    entity_id: str = typer.Option(  # noqa: B008
        ...,
        "--id",
        "-i",
        help="Entity identifier (block number, field name, or lease number)",
    ),
    output_format: OutputFormat = typer.Option(  # noqa: B008
        OutputFormat.excel, "--format", "-f", help="Output format"
    ),
    output: Path = typer.Option(  # noqa: B008
        Path("./reports"),
        "--output",
        "-o",
        help="Output directory",  # noqa: B008
    ),
    oil_price: float = typer.Option(  # noqa: B008
        75.00, "--oil-price", help="Oil price per barrel"
    ),
    gas_price: float = typer.Option(  # noqa: B008
        3.50, "--gas-price", help="Gas price per MCF"
    ),  # noqa: B008
    discount_rate: float = typer.Option(  # noqa: B008
        0.10,
        "--discount-rate",
        "-r",
        help="Discount rate for NPV calculations (e.g., 0.10 for 10%)",
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """
    Generate comprehensive BSEE reports.

    Creates detailed reports for blocks, fields, leases, or wells including
    production data, well information, and economic analysis.

    Examples:
        worldenergydata bsee report --type block --id 759 --format excel
        worldenergydata bsee report --type field --id Jack --oil-price 80
        worldenergydata bsee report --type lease --id OCS-G-12345 --format pdf
    """
    try:
        # Create output directory
        output.mkdir(parents=True, exist_ok=True)

        # Display parameters
        console.print(
            Panel(
                f"[bold]Report Configuration[/bold]\n"
                f"Type: {report_type.value}\n"
                f"Entity: {entity_id}\n"
                f"Format: {output_format.value}\n"
                f"Oil Price: ${oil_price:.2f}/bbl\n"
                f"Gas Price: ${gas_price:.2f}/MCF\n"
                f"Discount Rate: {discount_rate:.1%}",
                border_style="cyan",
            )
        )

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(
                f"[cyan]Generating {report_type.value} report for {entity_id}...",
                total=100,
            )

            try:
                from worldenergydata.bsee.reports.comprehensive.controller_enhanced import (
                    ReportConfiguration,
                    ReportController,
                    ReportParameters,
                )
                from worldenergydata.bsee.reports.comprehensive.controller_enhanced import (
                    ReportType as CtrlReportType,
                )

                progress.update(
                    task, advance=20, description="[cyan]Loading report controller..."
                )

                # Initialize controller
                controller = ReportController()

                progress.update(
                    task, advance=20, description="[cyan]Building configuration..."
                )

                # Build report configuration
                report_config = ReportConfiguration(
                    report_type=CtrlReportType.from_string(report_type.value),
                    entity_name=entity_id,
                    output_formats=[output_format.value],
                    include_economics=True,
                    include_visualizations=True,
                )

                # Build parameters
                params = ReportParameters(
                    price_deck={
                        "oil": {"2024": oil_price, "2025": oil_price},
                        "gas": {"2024": gas_price, "2025": gas_price},
                    },
                    discount_rate=discount_rate,
                )

                progress.update(
                    task, advance=30, description="[cyan]Generating report..."
                )

                # Generate report
                result = controller.generate_report(report_config, params)

                progress.update(task, advance=30, description="[cyan]Saving report...")

                if result.get("status") == "success":
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    report_filename = f"{report_type.value}_{entity_id}_{timestamp}"
                    if output_format == OutputFormat.json:
                        import json

                        report_path = output / f"{report_filename}.json"
                        with open(report_path, "w") as f:
                            json.dump(result, f, indent=2, default=str)
                    else:
                        # For other formats, save metadata as JSON for now
                        report_path = output / f"{report_filename}_metadata.json"
                        import json

                        with open(report_path, "w") as f:
                            json.dump(result, f, indent=2, default=str)

                    console.print("\n[green]Report generated successfully[/green]")
                    console.print(f"[dim]Report saved to: {report_path}[/dim]")
                else:
                    console.print(
                        "\n[yellow]Report generation completed with issues[/yellow]"
                    )
                    if result.get("error"):
                        console.print(f"[dim]Error: {result.get('error')}[/dim]")

                    raise typer.Exit(1)

                if verbose:
                    console.print(f"\n[dim]Report result: {result}[/dim]")

            except ImportError as e:
                progress.update(task, completed=100)
                console.print(
                    f"[yellow]Warning:[/yellow] Could not import report module: {e}"
                )
                console.print("[dim]Ensure all dependencies are installed.[/dim]")
                raise typer.Exit(1) from e

        console.print(f"[dim]Output directory: {output}[/dim]")

    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command()
def data(
    api: Optional[str] = typer.Option(  # noqa: B008
        None, "--api", "-a", help="API number (10 or 12 digit)"
    ),
    block: Optional[str] = typer.Option(  # noqa: B008
        None, "--block", "-b", help="Block number"
    ),  # noqa: B008
    lease: Optional[str] = typer.Option(  # noqa: B008
        None, "--lease", "-l", help="Lease number"
    ),  # noqa: B008
    data_type: DataType = typer.Option(  # noqa: B008
        DataType.well, "--type", "-t", help="Type of data to retrieve"
    ),
    output: Optional[Path] = typer.Option(  # noqa: B008
        None, "--output", "-o", help="Output file path (optional)"
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """
    Retrieve BSEE data for a specific entity.

    Fetches well, production, or other data for the specified API, block, or lease.

    Examples:
        worldenergydata bsee data --api 608114001200
        worldenergydata bsee data --block 759 --type production
        worldenergydata bsee data --lease OCS-G-12345 --output data.json
    """
    retrieval_rows = None
    try:
        if not any([api, block, lease]):
            console.print(
                "[red]Error:[/red] At least one of --api, --block, or --lease is required"
            )
            raise typer.Exit(1)

        # Display query parameters
        params_table = Table(show_header=False)
        params_table.add_column("Parameter", style="dim")
        params_table.add_column("Value")

        if api:
            params_table.add_row("API", api)
        if block:
            params_table.add_row("Block", block)
        if lease:
            params_table.add_row("Lease", lease)
        params_table.add_row("Data Type", data_type.value)

        console.print(
            Panel(params_table, title="Query Parameters", border_style="cyan")
        )

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("[cyan]Retrieving BSEE data...", total=100)

            try:
                from worldenergydata.bsee.data.bsee_data import BSEEData

                progress.update(
                    task, advance=30, description="[cyan]Loading BSEE data module..."
                )

                bsee_data_module = BSEEData()

                progress.update(task, advance=40, description="[cyan]Fetching data...")

                with TemporaryDirectory() as working_dir:
                    cfg = _query_config(
                        Path(working_dir),
                        api=api,
                        block=block,
                        lease=lease,
                        production=data_type == DataType.production,
                    )
                    cfg, data_result = bsee_data_module.router(cfg)

                progress.update(
                    task, advance=30, description="[cyan]Processing results..."
                )

                # Display results
                well_data = data_result.get("well_data")
                # Each CLI query builds one group. Count the wells inside it.
                if (
                    isinstance(well_data, list)
                    and well_data
                    and isinstance(well_data[0], list)
                ):
                    well_data = well_data[0]
                production_requested = data_type == DataType.production
                production_count = _production_record_count(
                    data_result.get("production_data")
                )

                results_table = Table(
                    title="Data Retrieved", show_header=True, header_style="bold cyan"
                )
                results_table.add_column("Data Type", style="dim")
                results_table.add_column("Records", justify="right")
                results_table.add_column("Status")

                retrieval_rows = [("Well Data", *retrieval_status(well_data))]
                if production_requested:
                    retrieval_rows.append(
                        (
                            "Production Data",
                            *count_status(production_count),
                        )
                    )
                for label, count_text, status_text in retrieval_rows:
                    results_table.add_row(label, count_text, status_text)

                console.print(results_table)

                # Save output if specified
                if output:
                    import json

                    output_data = {
                        "query": {
                            "api": api,
                            "block": block,
                            "lease": lease,
                            "data_type": data_type.value,
                        },
                        # None means not found; 0 means found and empty.
                        "well_data_count": _record_count(well_data),
                        "retrieved_at": datetime.now().isoformat(),
                    }
                    if production_requested:
                        # Rows summed over every well's production frame.
                        output_data["production_data_count"] = production_count
                    with open(output, "w") as f:
                        json.dump(output_data, f, indent=2, default=str)
                    console.print(f"[dim]Data saved to: {output}[/dim]")

            except ImportError as e:
                progress.update(task, completed=100)
                console.print(
                    f"[yellow]Warning:[/yellow] Could not import BSEE data module: {e}"
                )
                raise typer.Exit(1) from e

        console.print(retrieval_closing_line(retrieval_rows))

    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command("infrastructure-bundle")
def infrastructure_bundle(
    field: str = typer.Option(  # noqa: B008
        ...,
        "--field",
        "-f",
        help="Field name, field code, or lease number to resolve",
    ),
    output: Path = typer.Option(  # noqa: B008
        Path("./reports/bsee/field_infrastructure"),
        "--output",
        "-o",
        help="Output directory for product-ready bundle files",
    ),
    data_root: Optional[Path] = typer.Option(  # noqa: B008
        None,
        "--data-root",
        help=(
            "BSEE bin root. Defaults to "
            "/mnt/ace/worldenergydata/data/modules/bsee/bin when present."
        ),
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """Build field-level infrastructure joins for engineering products.

    Produces a product contract bundle: field context, structures,
    pipeline segments, route/location rows, appurtenances, document index,
    and engineering summary.
    """
    try:
        from worldenergydata.bsee.pipeline.field_infrastructure import (
            build_field_infrastructure_bundle,
            default_bsee_bin_root,
            write_field_infrastructure_bundle,
        )

        resolved_data_root = data_root or default_bsee_bin_root()
        bundle = build_field_infrastructure_bundle(field, data_root=resolved_data_root)
        paths = write_field_infrastructure_bundle(bundle, output)

        summary = bundle.engineering_summary
        results = Table(
            title="Field Infrastructure Bundle",
            show_header=True,
            header_style="bold cyan",
        )
        results.add_column("Metric", style="dim")
        results.add_column("Value", justify="right")
        results.add_row("Field", str(summary["field_name"]))
        results.add_row("Field Code", str(summary["field_code"]))
        results.add_row("Contract", str(summary["product_contract_version"]))
        results.add_row("Leases", str(summary["lease_count"]))
        results.add_row(
            "Infrastructure Records", str(summary["infrastructure_record_count"])
        )
        results.add_row("Pipeline Segments", str(summary["pipeline_segment_count"]))
        results.add_row(
            "Pipeline Location Rows", str(summary["pipeline_location_row_count"])
        )
        results.add_row("Appurtenances", str(summary["appurtenance_count"]))
        results.add_row("Documents", str(summary["document_count"]))
        console.print(results)

        if verbose:
            console.print(f"[dim]Data root: {resolved_data_root}[/dim]")
            for name, path in paths.items():
                console.print(f"[dim]{name}: {path}[/dim]")
        else:
            console.print(f"[green]Wrote bundle:[/green] {output}")

    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command("field-package")
def field_package(
    bundle: Path = typer.Option(  # noqa: B008
        ...,
        "--bundle",
        "-b",
        help="Field infrastructure bundle directory",
    ),
    output: Path = typer.Option(  # noqa: B008
        Path("./reports/bsee/field_packages"),
        "--output",
        "-o",
        help="Output directory for package files",
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """Build an engineering-facing package from a field infrastructure bundle."""
    try:
        import json

        from worldenergydata.bsee.pipeline.field_package import (
            FIELD_PACKAGE_CONTRACT_VERSION,
            build_field_package,
        )

        paths = build_field_package(bundle, output)
        summary_path = bundle / "engineering_summary.json"
        summary = json.loads(summary_path.read_text(encoding="utf-8"))

        results = Table(
            title="Field Engineering Package",
            show_header=True,
            header_style="bold cyan",
        )
        results.add_column("Metric", style="dim")
        results.add_column("Value", justify="right")
        results.add_row("Field", str(summary.get("field_name", "")))
        results.add_row("Field Code", str(summary.get("field_code", "")))
        results.add_row("Contract", FIELD_PACKAGE_CONTRACT_VERSION)
        results.add_row(
            "Pipeline Segments", str(summary.get("pipeline_segment_count", 0))
        )
        results.add_row("Appurtenances", str(summary.get("appurtenance_count", 0)))
        results.add_row("Documents", str(summary.get("document_count", 0)))
        console.print(results)

        if verbose:
            for name, path in paths.items():
                console.print(f"[dim]{name}: {path}[/dim]")
        else:
            console.print(f"[green]Wrote package:[/green] {output}")

    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command("retrieve-documents")
def retrieve_documents(
    queue: Path = typer.Option(  # noqa: B008
        ...,
        "--queue",
        "-q",
        help="Field package document_queue.csv",
    ),
    output: Path = typer.Option(  # noqa: B008
        Path("./reports/bsee/field_packages/retrieved_documents"),
        "--output",
        "-o",
        help="Output directory for source_documents and download_manifest.csv",
    ),
    limit: Optional[int] = typer.Option(  # noqa: B008
        None,
        "--limit",
        "-n",
        help="Maximum number of queue rows to process",
    ),
    overwrite: bool = typer.Option(  # noqa: B008
        False,
        "--overwrite",
        help="Redownload documents even when the local PDF already exists",
    ),
    timeout: float = typer.Option(  # noqa: B008
        60.0,
        "--timeout",
        help="Per-request timeout in seconds",
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """Download BSEE scanned source documents from a field package queue."""
    try:
        from worldenergydata.bsee.pipeline.document_retrieval import (
            download_document_queue,
        )

        paths = download_document_queue(
            queue,
            output,
            limit=limit,
            overwrite=overwrite,
            timeout=timeout,
        )

        results = Table(
            title="BSEE Source Document Retrieval",
            show_header=True,
            header_style="bold cyan",
        )
        results.add_column("Metric", style="dim")
        results.add_column("Value", justify="right")
        results.add_row("Attempted", str(paths.get("attempted", 0)))
        results.add_row("Downloaded", str(paths.get("downloaded", 0)))
        results.add_row("Cached", str(paths.get("cached", 0)))
        results.add_row("Skipped", str(paths.get("skipped", 0)))
        results.add_row("Errors", str(paths.get("errors", 0)))
        console.print(results)

        console.print(f"[green]Manifest:[/green] {paths['manifest']}")
        if verbose:
            console.print(f"[dim]Documents: {paths['documents_dir']}[/dim]")

    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command("index-documents")
def index_documents(
    manifest: Path = typer.Option(  # noqa: B008
        ...,
        "--manifest",
        "-m",
        help="download_manifest.csv from retrieve-documents",
    ),
    package_dir: Path = typer.Option(  # noqa: B008
        ...,
        "--package-dir",
        "-p",
        help="Field package directory containing source document paths",
    ),
    output: Optional[Path] = typer.Option(  # noqa: B008
        None,
        "--output",
        "-o",
        help="Output CSV path. Defaults to source_document_index.csv in package dir.",
    ),
    term: Optional[list[str]] = typer.Option(  # noqa: B008
        None,
        "--term",
        help="Engineering term to search. Repeat for multiple terms.",
    ),
    max_pages: int = typer.Option(  # noqa: B008
        2,
        "--max-pages",
        help="Maximum pages to extract per PDF",
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """Build a searchable engineering index from retrieved BSEE source PDFs."""
    try:
        from worldenergydata.bsee.pipeline.source_document_index import (
            build_source_document_index,
        )

        paths = build_source_document_index(
            manifest,
            package_dir,
            output_path=output,
            terms=term,
            max_pages=max_pages,
        )

        results = Table(
            title="BSEE Source Document Index",
            show_header=True,
            header_style="bold cyan",
        )
        results.add_column("Metric", style="dim")
        results.add_column("Value", justify="right")
        results.add_row("Attempted", str(paths.get("attempted", 0)))
        results.add_row("Extracted", str(paths.get("extracted", 0)))
        results.add_row("No Text", str(paths.get("no_text", 0)))
        results.add_row("Skipped", str(paths.get("skipped", 0)))
        results.add_row("Errors", str(paths.get("errors", 0)))
        console.print(results)

        console.print(f"[green]Source document index:[/green] {paths['index']}")
        if verbose:
            console.print(f"[dim]Package directory: {package_dir}[/dim]")

    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command("ocr-documents")
def ocr_documents(
    index: Path = typer.Option(  # noqa: B008
        ...,
        "--index",
        "-i",
        help="source_document_index.csv from index-documents",
    ),
    package_dir: Path = typer.Option(  # noqa: B008
        ...,
        "--package-dir",
        "-p",
        help="Field package directory containing source document paths",
    ),
    output: Optional[Path] = typer.Option(  # noqa: B008
        None,
        "--output",
        "-o",
        help="Output CSV path. Defaults to source_document_ocr_index.csv.",
    ),
    family: Optional[list[str]] = typer.Option(  # noqa: B008
        None,
        "--family",
        help="Document family to OCR. Repeat for multiple families.",
    ),
    term: Optional[list[str]] = typer.Option(  # noqa: B008
        None,
        "--term",
        help="Engineering term to search. Repeat for multiple terms.",
    ),
    limit: Optional[int] = typer.Option(  # noqa: B008
        None,
        "--limit",
        "-n",
        help="Maximum no-text rows to OCR",
    ),
    max_pages: int = typer.Option(  # noqa: B008
        1,
        "--max-pages",
        help="Maximum pages to OCR per PDF",
    ),
    dpi: int = typer.Option(  # noqa: B008
        200,
        "--dpi",
        help="Rasterization DPI passed to pdftoppm",
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """OCR image-only BSEE source PDFs into a searchable engineering index."""
    try:
        from worldenergydata.bsee.pipeline.source_document_ocr import (
            build_source_document_ocr_index,
        )

        paths = build_source_document_ocr_index(
            index,
            package_dir,
            output_path=output,
            families=family,
            terms=term,
            limit=limit,
            max_pages=max_pages,
            dpi=dpi,
        )

        results = Table(
            title="BSEE Source Document OCR",
            show_header=True,
            header_style="bold cyan",
        )
        results.add_column("Metric", style="dim")
        results.add_column("Value", justify="right")
        results.add_row("Attempted", str(paths.get("attempted", 0)))
        results.add_row("Extracted", str(paths.get("ocr_extracted", 0)))
        results.add_row("No Text", str(paths.get("ocr_no_text", 0)))
        results.add_row("Errors", str(paths.get("errors", 0)))
        console.print(results)

        console.print(f"[green]OCR index:[/green] {paths['index']}")
        if verbose:
            console.print(f"[dim]Package directory: {package_dir}[/dim]")

    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command("import-reviewer-inputs")
def import_reviewer_inputs(
    ready_input: Path = typer.Option(  # noqa: B008
        ...,
        "--ready-input",
        "-r",
        help="Filled reviewer_ready13_input_template CSV",
    ),
    decision_log: Path = typer.Option(  # noqa: B008
        ...,
        "--decision-log",
        "-d",
        help="Current basis_review_decision_log CSV",
    ),
    output: Path = typer.Option(  # noqa: B008
        Path("./reports/bsee/field_packages/reviewer_import"),
        "--output",
        "-o",
        help="Output directory for updated decision, gate, and register files",
    ),
    sqlite_product: Optional[Path] = typer.Option(  # noqa: B008
        None,
        "--sqlite-product",
        help="Optional SQLite product file to update with latest reviewer import tables",
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Enable verbose output"
    ),
) -> None:
    """Import filled reviewer rows and regenerate fail-closed gate products."""
    try:
        from worldenergydata.bsee.pipeline.reviewer_input_import import (
            import_reviewer_ready_inputs,
        )

        paths = import_reviewer_ready_inputs(
            ready_input,
            decision_log,
            output,
            sqlite_product_path=sqlite_product,
        )

        results = Table(
            title="BSEE Reviewer Input Import",
            show_header=True,
            header_style="bold cyan",
        )
        results.add_column("Metric", style="dim")
        results.add_column("Value", justify="right")
        results.add_row("Import Ready", str(paths.get("import_ready", 0)))
        results.add_row("Import Blocked", str(paths.get("import_blocked", 0)))
        results.add_row("Verified Rows", str(paths.get("verified_rows", 0)))
        console.print(results)

        console.print(
            f"[green]Updated decision log:[/green] {paths['updated_decision_log']}"
        )
        console.print(f"[green]Import manifest:[/green] {paths['import_manifest']}")
        console.print(f"[green]HTML report:[/green] {paths['html_report']}")
        if paths.get("sqlite_product"):
            console.print(f"[green]SQLite product:[/green] {paths['sqlite_product']}")
        if verbose:
            console.print(f"[dim]Staging audit: {paths['staging_audit']}[/dim]")
            console.print(f"[dim]Promotion gate: {paths['promotion_gate_audit']}[/dim]")
            console.print(f"[dim]Verified register: {paths['verified_register']}[/dim]")

    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command()
def refresh(
    data_type: DataType = typer.Option(  # noqa: B008
        DataType.all, "--type", "-t", help="Type of data to refresh"
    ),
    force: bool = typer.Option(  # noqa: B008
        False, "--force", "-f", help="Force refresh even if data is current"
    ),
    verbose: bool = typer.Option(  # noqa: B008
        False,
        "--verbose",
        "-v",
        help="Enable verbose output for typed refreshes only",
    ),
    dry_run: bool = typer.Option(  # noqa: B008
        False, "--dry-run", help="Preview the full refresh without downloading data"
    ),
    directory: Optional[str] = typer.Option(  # noqa: B008
        None, "--dir", help="Limit the registry to one cache directory, such as war"
    ),
    write_digests: Optional[Path] = typer.Option(  # noqa: B008
        None, "--write-digests", help="Save SHA-256 digests for newly written bins"
    ),
    verify: Optional[Path] = typer.Option(  # noqa: B008
        None, "--verify", help="Check cached bins offline against trusted digest JSON"
    ),
) -> None:
    """
    Refresh BOEM/BSEE data or verify the local cache.

    The default full refresh runs scripts/refresh_bsee_all.py from a repository
    checkout, using its URL registry, progress output and backup handling.
    Other data types use the existing refresh router.

    Examples:
        worldenergydata bsee refresh --dry-run
        worldenergydata bsee refresh --dir war --force --write-digests war.json
        worldenergydata bsee refresh --dir war --verify war.json
        worldenergydata bsee refresh --type well --verbose
        worldenergydata bsee refresh --type production --force
        worldenergydata bsee refresh --type platform
        worldenergydata bsee refresh --type infrastructure
    """
    registry_args = ["--dry-run"] if dry_run else []
    for option, value in (
        ("--dir", directory),
        ("--write-digests", write_digests),
        ("--verify", verify),
    ):
        if value is not None:
            registry_args.extend([option, str(value)])
    if registry_args and data_type != DataType.all:
        raise typer.BadParameter(
            f"{registry_args[0]} is only supported with --type all"
        )

    if data_type in (DataType.block, DataType.lease):
        raise typer.BadParameter(f"Refresh does not support --type {data_type.value}")

    if data_type == DataType.all:
        script = Path(__file__).resolve().parents[4] / "scripts" / "refresh_bsee_all.py"
        if not script.is_file():
            console.print("[red]Full refresh requires a repository checkout.[/red]")
            raise typer.Exit(1)
        command = [sys.executable, str(script)]
        if force:
            command.append("--force")
        command.extend(registry_args)
        try:
            result = subprocess.run(command, check=False)
        except OSError as exc:
            console.print(f"[red]Could not start full refresh:[/red] {exc}")
            raise typer.Exit(1) from exc
        exit_code = result.returncode
        if exit_code < 0:
            exit_code = 128 - exit_code
        raise typer.Exit(exit_code)

    try:
        console.print(
            Panel(
                f"[bold]Data Refresh[/bold]\nType: {data_type.value}\nForce: {force}",
                border_style="cyan",
            )
        )

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(
                f"[cyan]Refreshing {data_type.value} data...", total=100
            )

            try:
                from worldenergydata.bsee.data.refresh.data_refresh import (
                    DataRefresh,
                )

                progress.update(
                    task, advance=20, description="[cyan]Loading refresh module..."
                )

                refresh_module = DataRefresh()

                # Build configuration based on data type
                infrastructure_types = [
                    DataType.platform,
                    DataType.pipeline_permit,
                    DataType.deepwater_structure,
                    DataType.pipeline_location,
                    DataType.infrastructure,
                ]

                # Use enhanced mode for infrastructure types
                use_enhanced = data_type in infrastructure_types

                cfg = {
                    "basename": "bsee",
                    "data": {
                        "refresh": True,
                        "apm": data_type == DataType.well,
                        "production": data_type == DataType.production,
                        "platform": data_type
                        in [DataType.platform, DataType.infrastructure],
                        "pipeline_permit": data_type
                        in [
                            DataType.pipeline_permit,
                            DataType.infrastructure,
                        ],
                        "deepwater_structure": data_type
                        in [
                            DataType.deepwater_structure,
                            DataType.infrastructure,
                        ],
                        "pipeline_location": data_type
                        in [
                            DataType.pipeline_location,
                            DataType.infrastructure,
                        ],
                    },
                    "meta": {
                        "mode": "enhanced" if use_enhanced else "legacy",
                    },
                }

                progress.update(
                    task,
                    advance=30,
                    description=f"[cyan]Refreshing {data_type.value} data...",
                )

                target = None
                if not use_enhanced:
                    cfg["parameters"] = _legacy_config()["parameters"]
                    paths = cfg["parameters"]["filepath"]
                    target = paths[
                        "apm" if data_type == DataType.well else "production"
                    ]
                    if data_type == DataType.well and Path(target["zip"]).is_dir():
                        Path(target["bin"]).mkdir(parents=True, exist_ok=True)
                    before = _bin_snapshot(Path(target["bin"]))

                # Run refresh
                result_cfg, _ = refresh_module.router(cfg)

                progress.update(
                    task, advance=50, description="[cyan]Completing refresh..."
                )

                if target is not None:
                    after = _bin_snapshot(Path(target["bin"]))
                    written = [p for p, mark in after.items() if before.get(p) != mark]
                    if not written:
                        console.print(
                            f"\n[red]Error:[/red] {data_type.value} refresh wrote no "
                            f"binary files from {target['zip']}"
                        )
                        raise typer.Exit(1)
                    console.print(f"[dim]Binary files written: {len(written)}[/dim]")

                console.print("\n[green]Data refresh completed successfully[/green]")

                if verbose:
                    console.print(f"[dim]Configuration: {result_cfg}[/dim]")

            except ImportError as e:
                progress.update(task, completed=100)
                console.print(
                    f"[yellow]Warning:[/yellow] Could not import refresh module: {e}"
                )
                console.print("[dim]Ensure all dependencies are installed.[/dim]")
                raise typer.Exit(1) from e

    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        if verbose:
            import traceback

            console.print(f"[dim]{traceback.format_exc()}[/dim]")
        raise typer.Exit(1)


@app.command()
def stats(
    verbose: bool = typer.Option(  # noqa: B008
        False, "--verbose", "-v", help="Show detailed statistics"
    ),
) -> None:
    """
    Display BSEE data statistics.

    Shows summary statistics about available BSEE data including counts
    of wells, production records, and data freshness.
    """
    try:
        data_dir = get_data_root() / "modules" / "bsee"
    except DataNotFoundError as e:
        # An explicit WED_DATA_ROOT that does not resolve is an error, never a
        # silent fallback to the project's own data directory.
        if os.environ.get("WED_DATA_ROOT"):
            console.print(f"[red]Error:[/red] {e}")
            raise typer.Exit(1) from e
        data_dir = get_data_root_safe() / "modules" / "bsee"

    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("[cyan]Loading BSEE data statistics...", total=100)

            # Initialize statistics
            stats_data = {
                "wells": 0,
                "production_records": 0,
                "blocks": 0,
                "leases": 0,
                "fields": 0,
                "last_updated": "Unknown",
            }

            try:
                progress.update(
                    task, advance=30, description="[cyan]Checking data directories..."
                )

                # Check for data directories and count files
                total_files = 0
                total_size = 0
                for f in data_dir.rglob("*"):
                    if f.is_file():
                        total_files += 1
                        total_size += f.stat().st_size
                stats_data["data_files"] = total_files
                stats_data["data_size_mb"] = total_size / 1_000_000

                progress.update(
                    task, advance=40, description="[cyan]Gathering statistics..."
                )

                # Try to load actual data if available
                try:
                    from worldenergydata.bsee.data.bsee_data import BSEEData

                    _bsee_data = BSEEData()  # noqa: F841
                    stats_data["module_loaded"] = True
                except ImportError:
                    pass

                progress.update(
                    task, advance=30, description="[cyan]Formatting results..."
                )

            except Exception as e:
                progress.update(task, completed=100)
                if verbose:
                    console.print(f"[dim]Error loading statistics: {e}[/dim]")

        # Create statistics table
        table = Table(
            title="BSEE Data Statistics", show_header=True, header_style="bold cyan"
        )

        table.add_column("Metric", style="dim")
        table.add_column("Value", justify="right")

        # Display statistics
        if stats_data.get("data_files", 0) > 0:
            table.add_row("Data Files", f"{stats_data.get('data_files', 0):,}")
            table.add_row("Data Size", f"{stats_data.get('data_size_mb', 0):.2f} MB")
        else:
            table.add_row("Data Files", "[yellow]No data files found[/yellow]")

        table.add_row("", "")  # Spacer
        table.add_row(
            "[dim]Module Status[/dim]",
            (
                "[green]Available[/green]"
                if stats_data.get("module_loaded")
                else "[yellow]Not loaded[/yellow]"
            ),
        )

        if verbose:
            table.add_row("", "")
            table.add_row("[dim]Data Directories[/dim]", "")
            status = (
                "[green]Exists[/green]"
                if data_dir.exists()
                else "[yellow]Not found[/yellow]"
            )
            table.add_row(f"  {data_dir}", status)

        console.print(table)

        console.print(
            "\n[dim]Use 'worldenergydata bsee refresh' to download/update data[/dim]"
        )

    except Exception as e:
        console.print(f"[red]Error:[/red] {str(e)}")
        raise typer.Exit(1)


@app.callback()
def callback() -> None:
    """
    BSEE (Bureau of Safety and Environmental Enforcement) data operations.

    Access Gulf of Mexico well data, production records, and generate
    comprehensive reports for blocks, fields, leases, and individual wells.
    """
    pass


@app.command("lease-history")
def lease_history_command(
    target: str = typer.Argument(  # noqa: B008
        ..., help="Area code (e.g. MC) with BLOCK, or a lease number (e.g. G28148)"
    ),
    block: Optional[str] = typer.Argument(  # noqa: B008
        None, help="Block number when TARGET is an area code"
    ),
    source: Optional[Path] = typer.Option(  # noqa: B008
        None,
        "--source",
        "-s",
        help=(
            "Folder holding the four BOEM raw lease archives or extracted "
            "members. Defaults to the latest run under "
            "<data root>/modules/bsee/boem_lease_raw."
        ),
    ),
    fetch: bool = typer.Option(  # noqa: B008
        False, "--fetch", help="Download and validate the BOEM archives first"
    ),
    output: Optional[Path] = typer.Option(  # noqa: B008
        None, "--output", "-o", help="Write the full timeline to .csv or .json"
    ),
) -> None:
    """Ownership and assignment timeline of an offshore lease or block (BOEM).

    Examples:
        worldenergydata bsee lease-history MC 252
        worldenergydata bsee lease-history G28148 -o g28148.csv
    """
    import pandas as pd

    from worldenergydata.bsee.boem_lease_fetch import (
        fetch_boem_lease_archives,
        latest_run,
    )
    from worldenergydata.bsee.boem_lease_history import lease_history

    raw_root = get_data_root() / "modules" / "bsee" / "boem_lease_raw"
    try:
        if fetch:
            fetch_boem_lease_archives(raw_root)
        folder = source or latest_run(raw_root)
        history = lease_history(target, block, source=folder)
    except (FileNotFoundError, LookupError, ValueError, PermissionError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.suffix.lower() == ".json":
            history.to_json(output, orient="records", date_format="iso", indent=2)
        else:
            history.to_csv(output, index=False)
        console.print(f"[green]Wrote {len(history)} rows:[/green] {output}")
        return

    table = Table(title=f"Lease history: {target} {block or ''}".strip())
    for column in ("lease", "date", "event", "assignee", "share %", "source"):
        table.add_column(column)
    for row in history.itertuples(index=False):
        share = "" if pd.isna(row.share_pct) else f"{row.share_pct:g}"
        table.add_row(
            row.lease_number,
            str(row.event_date or ""),
            row.event,
            str(row.assignee or row.status or row.field_name_code or ""),
            share,
            f"{row.source_file.rsplit('/', 1)[-1]}:{row.source_record}",
        )
    console.print(table)
