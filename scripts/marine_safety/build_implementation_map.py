#!/usr/bin/env python3
"""Write the package-local implementation map of the marine safety package (#2445).

The families and their classifications below are curated by reading the code;
this script only adds what the code itself states: line spans, definition
kinds, file digests, the groups of definitions with identical bodies, the
outputs of every casualty-severity route on a fixed set of counts, and a
check of the two great-circle routes against each other and the closed form.

digitalmodel's ``docs/registry/implementation-map.yaml`` is not changed: its
``check_map`` refuses a row whose path is not a file of the digitalmodel
checkout (see worldenergydata #2503).

Usage::

    python scripts/marine_safety/build_implementation_map.py          # write
    python scripts/marine_safety/build_implementation_map.py --check  # compare
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = "packages/worldenergydata-marine_safety/src/worldenergydata/marine_safety"
MAP_PATH = ROOT / PKG / "docs" / "implementation-map.json"

CROSS = f"{PKG}/cross_database.py"
MATCHER = f"{PKG}/analysis/correlation/matcher.py"
CORRELATOR = f"{PKG}/analysis/incidents/incident_correlator.py"
BASE = f"{PKG}/importers/base_importer.py"
API = f"{PKG}/api.py"

# (path, symbol, relation, basis, targets)
FAMILIES = [
    {
        "id": "file-loading-and-normalization",
        "title": "File loading and normalization to the unified schema",
        "rows": [
            (
                CROSS,
                "CrossDatabaseAnalyzer._load_from_importer",
                "implements",
                "Instantiates the MAIB, IMO or TSB file importer, calls read_source() and "
                "parse_record(), applies the source normalizer and counts records left out "
                "(not parsed, no identifier, negative casualty count). No database write.",
                ["_normalize_maib", "_normalize_imo", "_normalize_tsb"],
            ),
            (
                CROSS,
                "_normalize_maib",
                "implements",
                "Maps a parsed MAIB record to SCHEMA_COLUMNS; counts through _casualty_count, "
                "severity through _calc_severity.",
                ["_casualty_count", "_calc_severity"],
            ),
            (
                CROSS,
                "_normalize_imo",
                "implements",
                "Maps a parsed IMO GISIS record to SCHEMA_COLUMNS; same count and severity rules.",
                ["_casualty_count", "_calc_severity"],
            ),
            (
                CROSS,
                "_normalize_tsb",
                "implements",
                "Maps a parsed TSB record to SCHEMA_COLUMNS; same count and severity rules.",
                ["_casualty_count", "_calc_severity"],
            ),
            (
                CROSS,
                "_casualty_count",
                "helper",
                "An absent count is None (unknown, #2450); a negative count "
                "raises ValueError (#2445).",
                [],
            ),
            (
                CROSS,
                "_normalize_date",
                "helper",
                "First ten characters of the value, or None; no parsing or time zone.",
                [],
            ),
        ],
    },
    {
        "id": "incident-and-region-categories",
        "title": "Incident, vessel and region categories",
        "rows": [
            (
                CROSS,
                "_normalize_incident_type",
                "implements",
                "Exact lookup in _INCIDENT_TYPE_MAP, then the first substring match in map order, "
                "else 'other'. Implementation policy, not a qualified taxonomy.",
                [],
            ),
            (
                CROSS,
                "_normalize_vessel_type",
                "implements",
                "Exact lookup in _VESSEL_TYPE_MAP, then the first substring match, else 'other'.",
                [],
            ),
            (
                CROSS,
                "_normalize_vessel_type_maib",
                "implements",
                "MAIB-specific vessel category rules on the ship type fields.",
                [],
            ),
            (
                CROSS,
                "_normalize_region_maib",
                "implements",
                "Ordered string rules on the coastal state, with a "
                "source-specific fallback region.",
                [],
            ),
            (
                CROSS,
                "_normalize_region_imo",
                "implements",
                "Ordered string rules on the location description, with a fallback region.",
                [],
            ),
            (
                CROSS,
                "_normalize_region_tsb",
                "implements",
                "Ordered string rules on province and region, with a fallback region.",
                [],
            ),
        ],
    },
    {
        "id": "casualty-severity",
        "title": "Casualty severity from fatality, injury and missing-person counts",
        "rows": [
            (
                CROSS,
                "_calc_severity",
                "implements",
                "The DataFrame query labels incidents fatal, very_serious, serious or moderate. "
                "A known positive fatality count gives fatal even when injuries are unknown. "
                "Otherwise both counts must be known or the result is None.",
                ["_casualty_count"],
            ),
            (
                f"{PKG}/processors/data_normalizer.py",
                "DataNormalizer.normalize_severity",
                "implements",
                "Integer 1-5: a given integer is clipped to 1-5, a known word is mapped, otherwise "
                "fatality bands 1/5/10 and injury bands 5/10/20; default 2. Different bands from "
                "the three routes below (see severity_routes).",
                [],
            ),
            (
                f"{PKG}/importers/imo_parser.py",
                "calculate_severity",
                "implements",
                "Integer 1-5 from fatalities + missing (bands 1/5/10) then injuries (bands 1/10); "
                "refuses a negative or NaN count.",
                [],
            ),
            (
                f"{PKG}/importers/ntsb_importer.py",
                "NTSBImporter._calculate_severity",
                "implements",
                "Same bands as imo_parser.calculate_severity without the count check; its body is "
                "identical to ATSBImporter._calculate_severity (see identical_body_groups).",
                [],
            ),
            (
                f"{PKG}/importers/atsb_importer.py",
                "ATSBImporter._calculate_severity",
                "implements",
                "Copy of NTSBImporter._calculate_severity.",
                [],
            ),
        ],
    },
    {
        "id": "filtered-query",
        "title": "Filtered incident query",
        "rows": [
            (
                CROSS,
                "CrossDatabaseAnalyzer.query",
                "implements",
                "Loads the base frame, then exact membership filters and inclusive year bounds; "
                "returns counts after filtering and an empty correlations dictionary.",
                [],
            ),
            (
                API,
                "IncidentsQuery._execute",
                "delegates",
                "Builds a CrossDatabaseQuery from the normalized filters and returns "
                "CrossDatabaseAnalyzer.query(...).data.",
                ["CrossDatabaseAnalyzer.query"],
            ),
        ],
    },
    {
        "id": "descriptive-aggregation",
        "title": "Descriptive counts of incident records",
        "rows": [
            (
                CROSS,
                "CrossDatabaseAnalyzer.trend_analysis",
                "implements",
                "Counts dated records by year, source and type; undated records are counted beside "
                "the table. No exposure denominator.",
                ["_dated"],
            ),
            (
                CROSS,
                "CrossDatabaseAnalyzer.top_incident_types",
                "implements",
                "Counts records by type and keeps the n largest.",
                [],
            ),
            (
                CROSS,
                "CrossDatabaseAnalyzer.risk_hotspots",
                "implements",
                "Region by type count matrix, zero-filled.",
                [],
            ),
            (
                API,
                "IncidentsQuery.trends",
                "delegates",
                "Returns trend_analysis(data).",
                ["CrossDatabaseAnalyzer.trend_analysis"],
            ),
            (
                API,
                "IncidentsQuery.top_types",
                "delegates",
                "Returns top_incident_types(data, n).",
                ["CrossDatabaseAnalyzer.top_incident_types"],
            ),
            (
                API,
                "IncidentsQuery.risk_hotspots",
                "delegates",
                "Returns risk_hotspots(data).",
                ["CrossDatabaseAnalyzer.risk_hotspots"],
            ),
            (
                f"{PKG}/marine_safety.py",
                "MarineSafety._run_incident_stats",
                "delegates",
                "CSV engine workflow: delegates type and trend counts to CrossDatabaseAnalyzer and "
                "builds its own by-source count with value_counts().",
                [
                    "CrossDatabaseAnalyzer.top_incident_types",
                    "CrossDatabaseAnalyzer.trend_analysis",
                ],
            ),
            (
                f"{PKG}/analysis/incidents/hatch_statistics.py",
                "HatchStatistics.get_severity_distribution",
                "implements",
                "Counts existing severity labels of a record list; no severity formula.",
                [],
            ),
            (
                f"{PKG}/reports/quality_dashboard.py",
                "DataQualityDashboard._calculate_severity_distribution",
                "implements",
                "SQL count of stored severity_level values; no severity formula.",
                [],
            ),
            (
                f"{PKG}/analysis/cause_statistics.py",
                "CauseStatistics.calculate_cause_severity_crosstab",
                "implements",
                "Cause by stored severity contingency table; no severity formula.",
                [],
            ),
            (
                "scripts/marine_safety/analyze_marine_safety_database.py",
                "analyze_database",
                "implements",
                "Script outside the package: SQL counts by source, type and other fields of a "
                "database file. No equivalence with the DataFrame route is claimed.",
                [],
            ),
        ],
    },
    {
        "id": "source-overlap-and-mean-severity",
        "title": "Source overlap and mean severity score",
        "rows": [
            (
                CROSS,
                "CrossDatabaseAnalyzer.correlations",
                "implements",
                "Mean SEVERITY_SCORES value per type over known severities, vessel type by region "
                "counts, the share of type/year/region groups with two or more sources, and yearly "
                "totals. A shared group does not establish that two records are one event.",
                ["_dated"],
            ),
            (
                API,
                "IncidentsQuery.correlations",
                "delegates",
                "Returns correlations(data).",
                ["CrossDatabaseAnalyzer.correlations"],
            ),
        ],
    },
    {
        "id": "individual-record-matching",
        "title": "Matching two incident records",
        "rows": [
            (
                MATCHER,
                "IncidentMatcher.calculate_confidence",
                "implements",
                "Scores IMO, name, location and date; 0.0 when the dates are beyond the tolerance "
                "or fewer than two points including a date or place are shared; 1.0 for equal IMO "
                "numbers within the tolerance; otherwise the weighted mean "
                "of the available scores. "
                "Defaults: 3 days, 50 km, name similarity 0.8, weights 0.40/0.25/0.20/0.15.",
                [
                    "IncidentMatcher._combine_scores",
                    "IncidentMatcher._match_by_location",
                    "IncidentMatcher._match_by_date",
                ],
            ),
            (
                MATCHER,
                "IncidentMatcher._combine_scores",
                "helper",
                "Weighted mean over the scores present, weights renormalized.",
                [],
            ),
            (
                MATCHER,
                "IncidentMatcher._match_by_imo",
                "helper",
                "Exact IMO number comparison.",
                [],
            ),
            (
                MATCHER,
                "IncidentMatcher._match_by_vessel_name",
                "helper",
                "Fuzzy name similarity on normalized vessel names.",
                [],
            ),
            (
                CORRELATOR,
                "IncidentCorrelator._compare",
                "implements",
                "Second, separate matching route: rejects beyond 5 days, 100 km or Jaccard name "
                "similarity 0.75 (defaults), needs two scores including a "
                "date or place, and returns "
                "the unweighted mean. Different defaults and weighting from IncidentMatcher.",
                ["_haversine", "_days_apart", "_jaccard_similarity"],
            ),
            (
                CORRELATOR,
                "_jaccard_similarity",
                "helper",
                "Token-set Jaccard similarity of upper-cased names.",
                [],
            ),
        ],
    },
    {
        "id": "matching-distance-and-time",
        "title": "Great-circle distance and date proximity for matching",
        "rows": [
            (
                MATCHER,
                "IncidentMatcher._haversine_distance",
                "implements",
                "Haversine great-circle distance, EARTH_RADIUS_KM = 6371.0, degrees in, km out.",
                [],
            ),
            (
                MATCHER,
                "IncidentMatcher._match_by_location",
                "implements",
                "Rejects out-of-range coordinates; score falls linearly from 1 at 0 km to 0 at the "
                "threshold.",
                ["IncidentMatcher._haversine_distance"],
            ),
            (
                MATCHER,
                "IncidentMatcher._match_by_date",
                "implements",
                "Score falls linearly from 1 at 0 days to 0 at the tolerance.",
                ["IncidentMatcher._days_apart"],
            ),
            (
                MATCHER,
                "IncidentMatcher._days_apart",
                "helper",
                "Whole days between two dates.",
                [],
            ),
            (
                CORRELATOR,
                "_haversine",
                "implements",
                "Second haversine implementation, _EARTH_RADIUS_KM = 6371.0; infinite distance "
                "when a longitude is missing. Agrees with IncidentMatcher._haversine_distance "
                "(see great_circle_check).",
                [],
            ),
            (
                CORRELATOR,
                "_days_apart",
                "helper",
                "Whole days between two date strings; tries four formats, the first that parses "
                "wins (day-first and month-first are both tried).",
                [],
            ),
        ],
    },
    {
        "id": "database-batch-import",
        "title": "Database batch import",
        "rows": [
            (
                BASE,
                "BaseImporter.import_data",
                "implements",
                "Reads, parses and maps records, skips duplicates, commits in batches.",
                ["BaseImporter._commit_batch", "BaseImporter.is_duplicate"],
            ),
            (
                BASE,
                "BaseImporter._commit_batch",
                "implements",
                "A failed commit is rolled back, counted and raised as BatchCommitError (#2445).",
                [],
            ),
            (
                BASE,
                "BaseImporter.is_duplicate",
                "implements",
                "Duplicate when (source_agency, source_incident_id) was accepted in this run or is "
                "stored already; a record without both fields is not reported as a duplicate.",
                ["BaseImporter._record_key"],
            ),
            (
                BASE,
                "BaseImporter._record_key",
                "helper",
                "Returns (source_agency, source_incident_id) or None.",
                [],
            ),
        ],
    },
]

OUTSIDE_PACKAGE = [
    {
        "path": "packages/worldenergydata-marine/src/worldenergydata/marine/vessel_gis.py",
        "symbol": "haversine_nm",
        "basis": "Independent great-circle distance in nautical "
        "miles in another package; not a row.",
    },
    {
        "path": "packages/worldenergydata-texas_rrc/src/"
        "worldenergydata/texas_rrc/infrastructure/spatial.py",
        "symbol": "haversine_miles",
        "basis": "Independent great-circle distance in statute miles "
        "in another package; not a row.",
    },
]

# Counts (fatalities, injuries, missing) on which every severity route is run.
SEVERITY_CASES = [
    (0, 0, 0),
    (0, 1, 0),
    (0, 4, 0),
    (0, 5, 0),
    (0, 9, 0),
    (0, 10, 0),
    (0, 20, 0),
    (1, 0, 0),
    (0, 0, 1),
    (4, 0, 0),
    (5, 0, 0),
    (10, 0, 0),
]

# Point pairs (lat1, lon1, lat2, lon2) in degrees for the great-circle check.
GREAT_CIRCLE_CASES = [
    (0.0, 0.0, 90.0, 0.0),
    (0.0, 0.0, 0.0, 90.0),
    (51.5, -0.1, 40.7, -74.0),
    (-33.9, 151.2, 35.7, 139.7),
    (29.0, -89.0, 29.1, -89.1),
]


def definitions(path: str) -> dict[str, ast.AST]:
    """Qualified function and class definitions of a file, without importing it."""
    found: dict[str, ast.AST] = {}

    def visit(node: ast.AST, prefix: str = "") -> None:
        for child in ast.iter_child_nodes(node):
            name = prefix
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}.{child.name}" if prefix else child.name
                found[name] = child
            visit(child, name)

    visit(ast.parse((ROOT / path).read_text(encoding="utf-8")))
    return found


def body_digest(node: ast.AST) -> str:
    """SHA-256 of the definition without docstrings or locations.

    The name, arguments, defaults and decorators stay part of the digest.
    """

    class Strip(ast.NodeTransformer):
        def generic_visit(self, current: ast.AST) -> ast.AST:
            super().generic_visit(current)
            body = getattr(current, "body", None)
            if (
                isinstance(
                    current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                )
                and body
                and isinstance(body[0], ast.Expr)
                and isinstance(getattr(body[0], "value", None), ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                current.body = body[1:] or [ast.Pass()]
            return current

    stripped = Strip().visit(ast.parse(ast.unparse(node)))
    return hashlib.sha256(
        ast.dump(stripped, include_attributes=False).encode()
    ).hexdigest()


def kind_of(symbol: str, node: ast.AST) -> str:
    if isinstance(node, ast.ClassDef):
        return "class"
    return "method" if "." in symbol else "function"


def file_sha256(path: str) -> str:
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def identical_body_groups(families: list[dict]) -> list[dict]:
    """Groups of two or more enrolled definitions whose bodies are identical."""
    by_digest: dict[str, list[dict]] = {}
    for family in families:
        for row in family["implementations"]:
            by_digest.setdefault(row["body_digest"], []).append(
                {"path": row["path"], "symbol": row["symbol"]}
            )
    return [
        {"body_digest": digest, "members": members}
        for digest, members in sorted(by_digest.items())
        if len(members) > 1
    ]


def severity_routes() -> dict:
    """Run every casualty-severity route on SEVERITY_CASES."""
    sys.path.insert(0, str(ROOT / "packages/worldenergydata-marine_safety/src"))
    from worldenergydata.marine_safety.cross_database import _calc_severity
    from worldenergydata.marine_safety.importers.atsb_importer import ATSBImporter
    from worldenergydata.marine_safety.importers.imo_parser import calculate_severity
    from worldenergydata.marine_safety.importers.ntsb_importer import NTSBImporter
    from worldenergydata.marine_safety.processors.data_normalizer import DataNormalizer

    normalizer = DataNormalizer.__new__(DataNormalizer)
    routes = {
        "_calc_severity": lambda f, i, m: _calc_severity(f, i),
        "DataNormalizer.normalize_severity": (
            lambda f, i, m: normalizer.normalize_severity(None, f, i)
        ),
        "calculate_severity": calculate_severity,
        "NTSBImporter._calculate_severity": (
            lambda f, i, m: NTSBImporter._calculate_severity(None, f, i, m)
        ),
        "ATSBImporter._calculate_severity": (
            lambda f, i, m: ATSBImporter._calculate_severity(None, f, i, m)
        ),
    }
    rows = []
    for fatalities, injuries, missing in SEVERITY_CASES:
        rows.append(
            {
                "fatalities": fatalities,
                "injuries": injuries,
                "missing": missing,
                "outputs": {
                    name: route(fatalities, injuries, missing)
                    for name, route in routes.items()
                },
            }
        )
    return {
        "note": (
            "Outputs of each route on the same counts, computed from the code. "
            "_calc_severity returns a label and ignores missing persons; the other routes "
            "return 1-5. DataNormalizer.normalize_severity ignores missing persons and uses "
            "different bands. Which scale a source requires is not established (U3)."
        ),
        "cases": rows,
    }


def great_circle_check() -> dict:
    """Both great-circle routes against each other and the quarter-meridian closed form."""
    sys.path.insert(0, str(ROOT / "packages/worldenergydata-marine_safety/src"))
    from worldenergydata.marine_safety.analysis.correlation.matcher import (
        IncidentMatcher,
    )
    from worldenergydata.marine_safety.analysis.incidents.incident_correlator import (
        _haversine,
    )

    matcher = IncidentMatcher.__new__(IncidentMatcher)
    rows = []
    for lat1, lon1, lat2, lon2 in GREAT_CIRCLE_CASES:
        rows.append(
            {
                "points_deg": [lat1, lon1, lat2, lon2],
                "matcher_km": round(
                    matcher._haversine_distance(lat1, lon1, lat2, lon2), 6
                ),
                "correlator_km": round(_haversine(lat1, lon1, lat2, lon2), 6),
            }
        )
    return {
        "comparator": "cross-implementation and closed-form",
        "closed_form": "quarter meridian and quarter equator = pi * 6371.0 / 2 km",
        "closed_form_km": round(math.pi * 6371.0 / 2, 6),
        "cases": rows,
    }


def revision() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def build(rev: str) -> dict:
    families = []
    for spec in FAMILIES:
        rows = []
        for path, symbol, relation, basis, targets in spec["rows"]:
            node = definitions(path)[symbol]
            rows.append(
                {
                    "path": path,
                    "symbol": symbol,
                    "line": node.lineno,
                    "end_line": node.end_lineno,
                    "kind": kind_of(symbol, node),
                    "file_sha256": file_sha256(path),
                    "body_digest": body_digest(node),
                    "relation": relation,
                    "basis": basis,
                    "targets": targets,
                }
            )
        implementations = sum(1 for row in rows if row["relation"] == "implements")
        families.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "counted": False,
                "qualification": "NOT_EVALUATED",
                "implementing_rows": implementations,
                "implementations": rows,
            }
        )
    return {
        "schema_version": 1,
        "repository": "worldenergydata",
        "revision": rev,
        "status": "pending_review",
        "scope": (
            "Package-local enrollment of the method families of agent-pack.md section 3 and "
            "the section 9 follow-up (#2445), following the drilling and compatibility maps. "
            "Classifications are curated by reading the code; spans, digests, identical-body "
            "groups, severity outputs and the great-circle check are computed by "
            "scripts/marine_safety/build_implementation_map.py. No family is counted; counting "
            "is a review decision."
        ),
        "external_map": {
            "repository": "digitalmodel",
            "path": "docs/registry/implementation-map.yaml",
            "in_package_rows": 0,
            "evidence": (
                "The file names 'repository: digitalmodel' and its check_map refuses a row "
                "whose path is not a file of the digitalmodel checkout (see #2503)."
            ),
        },
        "families": families,
        "identical_body_groups": identical_body_groups(families),
        "severity_routes": severity_routes(),
        "great_circle_check": great_circle_check(),
        "outside_package": OUTSIDE_PACKAGE,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit 1 when the committed map differs, ignoring revision",
    )
    args = parser.parse_args()
    if args.check:
        committed = json.loads(MAP_PATH.read_text(encoding="utf-8"))
        fresh = build(committed["revision"])
        if fresh != committed:
            print(
                "implementation map is out of date; run without --check",
                file=sys.stderr,
            )
            return 1
        return 0
    MAP_PATH.write_text(
        json.dumps(build(revision()), indent=2) + "\n", encoding="utf-8"
    )
    print(MAP_PATH.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
