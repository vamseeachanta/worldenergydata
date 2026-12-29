"""Contracts for the marine safety package-local implementation map (#2445).

Line numbers and file digests in the map describe its recorded revision and
are not compared with the current files. What is compared with the current
code: every row resolves to a definition, every pack family is enrolled, the
identical-body groups, the outputs of each casualty-severity route, and the
two great-circle routes against each other and the closed form.
"""

import importlib.util
import json
import math
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
BUILDER_PATH = ROOT / "scripts/marine_safety/build_implementation_map.py"
_SPEC = importlib.util.spec_from_file_location("ms_build_map", BUILDER_PATH)
builder = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(builder)

FAMILY_IDS = [
    "file-loading-and-normalization",
    "incident-and-region-categories",
    "casualty-severity",
    "filtered-query",
    "descriptive-aggregation",
    "source-overlap-and-mean-severity",
    "individual-record-matching",
    "matching-distance-and-time",
    "database-batch-import",
]


@pytest.fixture(scope="module")
def inventory():
    return json.loads(builder.MAP_PATH.read_text(encoding="utf-8"))


def rows(inventory):
    return [
        row for family in inventory["families"] for row in family["implementations"]
    ]


def test_pack_families_are_enrolled_and_not_counted(inventory):
    assert inventory["status"] == "pending_review"
    assert re.fullmatch(r"[0-9a-f]{40}", inventory["revision"])
    assert [family["id"] for family in inventory["families"]] == FAMILY_IDS
    for family in inventory["families"]:
        assert family["counted"] is False
        assert family["qualification"] == "NOT_EVALUATED"
        implementing = [
            r for r in family["implementations"] if r["relation"] == "implements"
        ]
        assert family["implementing_rows"] == len(implementing) >= 1


def test_rows_resolve_to_definitions_of_the_named_kind(inventory):
    for row in rows(inventory):
        assert row["relation"] in {"implements", "delegates", "helper"}
        assert row["basis"]
        found = builder.definitions(row["path"])
        assert row["symbol"] in found, (row["path"], row["symbol"])
        assert row["kind"] == builder.kind_of(row["symbol"], found[row["symbol"]])
        if row["relation"] == "delegates":
            assert row["targets"], row["symbol"]


def test_map_matches_the_curated_spec(inventory):
    """A row added to the spec but not written to the map, or the reverse, fails."""
    expected = [
        (path, symbol, relation, basis)
        for family in builder.FAMILIES
        for path, symbol, relation, basis, _ in family["rows"]
    ]
    assert [
        (r["path"], r["symbol"], r["relation"], r["basis"]) for r in rows(inventory)
    ] == expected


def test_both_matching_routes_and_both_great_circle_routes_are_rows(inventory):
    symbols = {row["symbol"] for row in rows(inventory)}
    assert {
        "IncidentMatcher.calculate_confidence",
        "IncidentCorrelator._compare",
    } <= symbols
    assert {"IncidentMatcher._haversine_distance", "_haversine"} <= symbols


def test_identical_body_groups_match_the_code(inventory):
    current = {}
    for row in rows(inventory):
        digest = builder.body_digest(builder.definitions(row["path"])[row["symbol"]])
        current.setdefault(digest, []).append(row["symbol"])
    groups = sorted(sorted(m) for m in current.values() if len(m) > 1)
    recorded = sorted(
        sorted(member["symbol"] for member in group["members"])
        for group in inventory["identical_body_groups"]
    )
    assert groups == recorded
    assert [
        "ATSBImporter._calculate_severity",
        "NTSBImporter._calculate_severity",
    ] in recorded


def test_body_digest_ignores_docstrings_but_not_code():
    import ast

    plain = ast.parse("def f(a):\n    return a + 1\n").body[0]
    documented = ast.parse('def f(a):\n    """Doc."""\n    return a + 1\n').body[0]
    changed = ast.parse("def f(a):\n    return a + 2\n").body[0]
    assert builder.body_digest(plain) == builder.body_digest(documented)
    assert builder.body_digest(plain) != builder.body_digest(changed)


def test_severity_route_outputs_match_the_code(inventory):
    assert inventory["severity_routes"] == builder.severity_routes()


def test_query_severity_documents_fatality_precedence(inventory):
    from worldenergydata.marine_safety.cross_database import _calc_severity

    basis = next(r["basis"] for r in rows(inventory) if r["symbol"] == "_calc_severity")
    assert "positive fatality count gives fatal even when injuries are unknown" in basis
    assert "Otherwise both counts must be known" in basis
    assert _calc_severity(1, None) == "fatal"
    assert _calc_severity(0, None) is None


def test_severity_routes_disagree_where_the_map_says(inventory):
    cases = {
        (c["fatalities"], c["injuries"], c["missing"]): c["outputs"]
        for c in inventory["severity_routes"]["cases"]
    }
    # 20 injuries: the normalizer's band gives 4, the importer routes give 3.
    assert cases[(0, 20, 0)]["DataNormalizer.normalize_severity"] == 4
    assert cases[(0, 20, 0)]["calculate_severity"] == 3
    # One missing person: 3 on the importer routes; the query route and the
    # normalizer take no missing-person count.
    assert cases[(0, 0, 1)]["calculate_severity"] == 3
    assert cases[(0, 0, 1)]["_calc_severity"] == "moderate"
    assert cases[(0, 0, 1)]["DataNormalizer.normalize_severity"] == 2


def test_great_circle_routes_agree_with_each_other_and_the_closed_form(inventory):
    check = builder.great_circle_check()
    assert inventory["great_circle_check"] == check
    quarter = math.pi * 6371.0 / 2
    for case in check["cases"]:
        assert case["matcher_km"] == pytest.approx(case["correlator_km"], abs=1e-6)
        if case["points_deg"] in ([0.0, 0.0, 90.0, 0.0], [0.0, 0.0, 0.0, 90.0]):
            assert case["matcher_km"] == pytest.approx(quarter, abs=1e-6)
