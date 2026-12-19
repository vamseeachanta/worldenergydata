# ABOUTME: CLI commands for cross-source incident correlation and deduplication.
# ABOUTME: Provides matching, linking, and statistics for related incidents.

"""
Marine Safety CLI - Correlation Commands

Commands for cross-source incident correlation and deduplication.
"""

import sys
from typing import Optional

import click
from rich.table import Table
from sqlalchemy import func

from worldenergydata.marine_safety.cli_utils import (
    console,
    create_progress_spinner,
)


def _find_incident(session, reference: str):
    """Return the incident for an agency record number, with or without its source."""
    from worldenergydata.marine_safety.database.models import Incident

    source, _, number = reference.rpartition(":")
    query = session.query(Incident).filter(Incident.source_incident_id == number)
    if source:
        query = query.filter(Incident.source_agency == source.lower())
    found = query.all()
    if not found:
        raise ValueError(f"No incident {reference} in the database")
    if len(found) > 1:
        names = ", ".join(sorted(_reference(incident) for incident in found))
        raise ValueError(f"{reference} is not unique. Use one of: {names}")
    return found[0]


def _reference(incident) -> str:
    """Return SOURCE:NUMBER, the form that the link command accepts."""
    source = getattr(incident.source_agency, "value", incident.source_agency)
    return f"{source}:{incident.source_incident_id}"


@click.group()
def correlate():
    """Cross-source incident correlation and deduplication"""
    pass


@correlate.command(name="find-matches")
@click.option(
    "--source",
    type=click.Choice(["all", "ntsb", "imo", "atsb", "uscg"], case_sensitive=False),
    default="all",
    help="Source to correlate (default: all)",
)
@click.option(
    "--min-confidence",
    type=float,
    default=0.7,
    help="Minimum confidence threshold (default: 0.7)",
)
@click.option(
    "--date-tolerance", type=int, default=3, help="Date tolerance in days (default: 3)"
)
@click.option(
    "--location-threshold",
    type=float,
    default=50.0,
    help="Location threshold in km (default: 50)",
)
@click.option("--limit", type=int, help="Limit number of incidents to process")
@click.option("--db-url", help="Database connection URL")
@click.option("--verbose", is_flag=True, help="Enable verbose output")
def find_matches(
    source: str,
    min_confidence: float,
    date_tolerance: int,
    location_threshold: float,
    limit: Optional[int],
    db_url: Optional[str],
    verbose: bool,
):
    """
    Find matching incidents across data sources

    Identifies potential duplicate incidents across different data sources
    using IMO number, vessel name similarity, and location/date proximity.

    Examples:
        marine-safety correlate find-matches
        marine-safety correlate find-matches --source ntsb --min-confidence 0.8
        marine-safety correlate find-matches --date-tolerance 5 --verbose
    """
    try:
        from worldenergydata.marine_safety.analysis.correlation import (
            IncidentDeduplicator,
            MatchConfig,
        )
        from worldenergydata.marine_safety.constants import DataSource
        from worldenergydata.marine_safety.database.db_manager import (
            get_session,
        )
        from worldenergydata.marine_safety.database.models import Incident

        if verbose:
            console.print(f"[dim]Source filter: {source}[/dim]")
            console.print(f"[dim]Min confidence: {min_confidence}[/dim]")
            console.print(f"[dim]Date tolerance: {date_tolerance} days[/dim]")
            console.print(f"[dim]Location threshold: {location_threshold} km[/dim]")

        # Configure matcher
        config = MatchConfig(
            min_confidence=min_confidence,
            date_tolerance_days=date_tolerance,
            location_threshold_km=location_threshold,
        )

        # Get database session
        session = get_session(db_url)

        # Initialize deduplicator
        deduplicator = IncidentDeduplicator(session=session, config=config)

        with create_progress_spinner("Matching") as progress:
            task = progress.add_task(
                "[cyan]Finding cross-source matches...", total=None
            )

            # Find matches. The generator returns its metrics when it ends.
            metrics = None

            def collect():
                nonlocal metrics
                metrics = yield from deduplicator.find_cross_source_matches(
                    source_agency=None if source == "all" else DataSource(source),
                    limit=limit,
                )

            results = list(collect())

            progress.update(task, completed=True)

        if metrics.errors:
            raise RuntimeError("; ".join(metrics.errors))

        matches = [match for result in results for match in result.matches]

        # Display results
        if not matches:
            console.print(
                "\n[yellow]No matches found above confidence threshold[/yellow]"
            )
            return

        console.print(f"\n[green]Found {len(matches)} potential matches[/green]\n")

        # Display match table
        table = Table(
            title="Cross-Source Matches", show_header=True, header_style="bold cyan"
        )
        table.add_column("Incident 1", style="dim", overflow="fold")
        table.add_column("Incident 2", style="dim", overflow="fold")
        table.add_column("Match Type")
        table.add_column("Confidence", justify="right")
        table.add_column("IMO", justify="center")
        table.add_column("Name", justify="center")
        table.add_column("Loc", justify="center")

        for match in matches[:50]:  # Show first 50
            scores = match.component_scores
            table.add_row(
                _reference(session.get(Incident, match.incident_id_1)),
                _reference(session.get(Incident, match.incident_id_2)),
                match.match_type.value,
                f"{match.confidence_score:.2f}",
                *(
                    "Y" if scores.get(part, 0.0) > 0.5 else "N"
                    for part in ("imo", "name", "location")
                ),
            )

        console.print(table)

        if len(matches) > 50:
            console.print(f"\n[dim]Showing 50 of {len(matches)} matches[/dim]")

        # Show summary stats
        quality = deduplicator.calculate_quality_metrics(results)
        high = quality["high_confidence_count"]
        console.print("\n[bold]Quality Metrics:[/bold]")
        console.print(f"  Average confidence: {quality['average_confidence']:.2f}")
        console.print(f"  High confidence (0.9 or more): {high}")
        console.print(f"  Lower confidence: {len(matches) - high}")

    except ImportError as e:
        console.print(f"[red]x Import Error:[/red] {str(e)}", style="bold")
        sys.exit(1)
    except Exception as e:
        console.print(f"[red]x Error:[/red] {str(e)}", style="bold")
        if verbose:
            import traceback

            console.print(traceback.format_exc())
        sys.exit(1)


@correlate.command(name="link")
@click.argument("incident_id_1", type=str)
@click.argument("incident_id_2", type=str)
@click.option(
    "--confidence",
    type=float,
    default=1.0,
    help="Confidence score (default: 1.0 for manual links)",
)
@click.option(
    "--match-type",
    type=click.Choice(["manual", "imo", "name", "location", "combined"]),
    default="manual",
    help="Match type (default: manual)",
)
@click.option("--db-url", help="Database connection URL")
def link_incidents(
    incident_id_1: str,
    incident_id_2: str,
    confidence: float,
    match_type: str,
    db_url: Optional[str],
):
    """
    Manually link two incidents as related/duplicate

    Give each incident by its agency record number. Add the source, as
    find-matches shows it, when two agencies use the same number.

    Examples:
        marine-safety correlate link MAR22MA001 MO-2022-001
        marine-safety correlate link ntsb:MAR22MA001 atsb:MO-2022-001 --match-type imo
    """
    try:
        from worldenergydata.marine_safety.analysis.correlation import (
            IncidentDeduplicator,
        )
        from worldenergydata.marine_safety.database.db_manager import (
            get_session,
        )

        session = get_session(db_url)
        deduplicator = IncidentDeduplicator(session=session)

        first = _find_incident(session, incident_id_1)
        second = _find_incident(session, incident_id_2)
        if first.incident_id == second.incident_id:
            raise ValueError("An incident cannot be linked to itself")

        # Create link
        link = deduplicator.link_incidents(
            first.incident_id,
            second.incident_id,
            match_type=match_type,
            confidence=confidence,
            verified=match_type == "manual",
        )

        console.print("[green]v Linked incidents:[/green]")
        console.print(f"  {_reference(first)} <-> {_reference(second)}")
        console.print(f"  Confidence: {link.confidence_score:.2f}")
        console.print(f"  Match type: {link.match_type}")

    except Exception as e:
        console.print(f"[red]x Error:[/red] {str(e)}", style="bold")
        sys.exit(1)


@correlate.command(name="stats")
@click.option("--db-url", help="Database connection URL")
@click.option("--verbose", is_flag=True, help="Show detailed statistics")
def correlation_stats(db_url: Optional[str], verbose: bool):
    """
    Display correlation statistics

    Examples:
        marine-safety correlate stats
        marine-safety correlate stats --verbose
    """
    try:
        from worldenergydata.marine_safety.database.db_manager import (
            get_session,
        )
        from worldenergydata.marine_safety.database.models import IncidentLink

        session = get_session(db_url)

        # Count links
        total_links = session.query(func.count(IncidentLink.link_id)).scalar() or 0
        verified_links = (
            session.query(func.count(IncidentLink.link_id))
            .filter(IncidentLink.verified == True)  # noqa: E712
            .scalar()
            or 0
        )

        # Count by match type
        type_counts = (
            session.query(IncidentLink.match_type, func.count(IncidentLink.link_id))
            .group_by(IncidentLink.match_type)
            .all()
        )

        # Confidence distribution
        avg_confidence = (
            session.query(func.avg(IncidentLink.confidence_score)).scalar() or 0
        )

        # Display
        table = Table(
            title="Correlation Statistics", show_header=True, header_style="bold cyan"
        )
        table.add_column("Metric", style="dim")
        table.add_column("Value", justify="right")

        table.add_row("Total Links", str(total_links))
        table.add_row("Verified Links", str(verified_links))
        table.add_row("Avg Confidence", f"{float(avg_confidence):.2f}")

        if type_counts:
            table.add_row("", "")
            table.add_row("[bold]By Match Type[/bold]", "")
            for match_type, count in type_counts:
                table.add_row(f"  {match_type}", str(count))

        console.print(table)

    except Exception as e:
        console.print(f"[red]x Error:[/red] {str(e)}", style="bold")
        sys.exit(1)
