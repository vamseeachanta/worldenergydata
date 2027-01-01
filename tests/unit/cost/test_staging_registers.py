"""Row-count, key and provenance checks for the regional cost staging registers (#1897).

The four ``data/modules/cost/staging/<region>-2016-2026.csv`` tranches feed the
curated ``sanctioned_projects.csv`` in a later merge. Before that merge every row
must be uniquely keyed, cite a source, and hold well-formed values. Blank cells are
allowed: the register leaves a figure blank when no public source gives it.
"""

from __future__ import annotations

import csv
import math
from datetime import date
from pathlib import Path

import pytest

from worldenergydata.cost.data_collection.operator_statement_registry import (
    validate_url,
)

ROOT = Path(__file__).resolve().parents[3]
STAGING = ROOT / "data" / "modules" / "cost" / "staging"

# Pinned row counts. A tranche that grows or shrinks must update this table in
# the same change, so a lost or duplicated batch of rows cannot pass unnoticed.
EXPECTED_ROWS = {
    "africa-middle-east-2016-2026.csv": 41,
    "americas-2016-2026.csv": 33,
    "asia-pacific-caspian-2016-2026.csv": 43,
    "europe-2016-2026.csv": 66,
}

# Columns every tranche carries (the sanctioned_projects.csv core plus the
# quantity columns #1897 adds).
REQUIRED_COLUMNS = {
    "PROJECT",
    "OPERATOR",
    "REGION",
    "COUNTRY",
    "WATER_DEPTH_M",
    "FID_YEAR",
    "FIRST_OIL_YEAR",
    "SANCTIONED_CAPEX_USD_MM",
    "CAPEX_BASIS",
    "WELL_COUNT",
    "DEVELOPMENT_TYPE",
    "HOST_TYPE",
    "SURF_KM",
    "SOURCE_TITLE",
    "SOURCE_URL",
    "ACCESSED_DATE",
    "CAPEX_STATEMENT_YEAR",
    "CAPEX_SCOPE",
    "PRODUCER_WELLS",
    "INJECTOR_WELLS",
    "SUBSEA_TREES",
    "MANIFOLDS",
    "UMBILICAL_KM",
    "RISER_COUNT",
    "RISER_TYPE",
    "TIEBACK_KM",
    "PARTNERS",
}

NON_NEGATIVE_NUMBERS = (
    "WATER_DEPTH_M",
    "SANCTIONED_CAPEX_USD_MM",
    "WELL_COUNT",
    "PRODUCER_WELLS",
    "INJECTOR_WELLS",
    "SUBSEA_TREES",
    "MANIFOLDS",
    "SURF_KM",
    "UMBILICAL_KM",
    "TIEBACK_KM",
    "RISER_COUNT",
    "PEAK_PRODUCTION_BOEPD",
    "RECOVERABLE_RESOURCE_MMBOE",
)


def _rows(name: str) -> tuple[list[str], list[dict[str, str]]]:
    with (STAGING / name).open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def test_every_regional_tranche_is_pinned():
    on_disk = {p.name for p in STAGING.glob("*-2016-2026.csv")}
    assert on_disk == set(EXPECTED_ROWS)


@pytest.mark.parametrize("name", sorted(EXPECTED_ROWS))
def test_row_count(name):
    _, rows = _rows(name)
    assert len(rows) == EXPECTED_ROWS[name]


@pytest.mark.parametrize("name", sorted(EXPECTED_ROWS))
def test_required_columns_present(name):
    header, _ = _rows(name)
    assert REQUIRED_COLUMNS <= set(header), REQUIRED_COLUMNS - set(header)
    assert len(header) == len(set(header)), "duplicate column names"


@pytest.mark.parametrize("name", sorted(EXPECTED_ROWS))
def test_project_key_unique_and_present(name):
    _, rows = _rows(name)
    keys = [r["PROJECT"].strip().casefold() for r in rows]
    assert all(keys), "blank PROJECT"
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    assert not dupes, dupes


def test_project_key_unique_across_tranches():
    seen: dict[str, str] = {}
    clashes = []
    for name in sorted(EXPECTED_ROWS):
        for row in _rows(name)[1]:
            key = row["PROJECT"].strip().casefold()
            if key in seen:
                clashes.append((row["PROJECT"], seen[key], name))
            seen[key] = name
    assert not clashes, clashes


@pytest.mark.parametrize("name", sorted(EXPECTED_ROWS))
def test_every_row_cites_a_source(name):
    """Check the source URL and access date text in each staging CSV."""
    _, rows = _rows(name)
    bad = []
    for r in rows:
        url = r.get("SOURCE_URL")
        accessed = r.get("ACCESSED_DATE")
        try:
            if (
                not isinstance(url, str)
                or not validate_url(url).startswith(("http://", "https://"))
                or not isinstance(accessed, str)
                or date.fromisoformat(accessed.strip()).isoformat() != accessed.strip()
            ):
                bad.append(r["PROJECT"])
        except ValueError:
            bad.append(r["PROJECT"])
    assert not bad, bad


@pytest.mark.parametrize(
    "url",
    [
        "https:// /release",
        "https://Operator release",
        "http://exam\tple.org/release",
        None,
    ],
)
def test_staging_rejects_invalid_or_missing_source_url(tmp_path, monkeypatch, url):
    name = "americas-2016-2026.csv"
    _, rows = _rows(name)
    row = next(r for r in rows if r["PROJECT"] == "Fenix (CMA-1)")
    if url is None:
        row.pop("SOURCE_URL")
    else:
        row["SOURCE_URL"] = url
    monkeypatch.setitem(globals(), "STAGING", tmp_path)
    with (tmp_path / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(AssertionError, match="Fenix"):
        test_every_row_cites_a_source(name)


@pytest.mark.parametrize("name", sorted(EXPECTED_ROWS))
def test_numbers_are_well_formed(name):
    _, rows = _rows(name)
    bad = []
    for r in rows:
        for col in NON_NEGATIVE_NUMBERS:
            value = (r.get(col) or "").strip()
            if not value:
                continue
            try:
                number = float(value)
                if not math.isfinite(number) or number < 0:
                    bad.append((r["PROJECT"], col, value))
            except ValueError:
                bad.append((r["PROJECT"], col, value))
    assert not bad, bad


@pytest.mark.parametrize("name", sorted(EXPECTED_ROWS))
def test_years_are_in_window_and_ordered(name):
    _, rows = _rows(name)
    bad = []
    for r in rows:
        fid = r["FID_YEAR"].strip()
        first = r["FIRST_OIL_YEAR"].strip()
        if fid and not (fid.isdigit() and 2016 <= int(fid) <= 2026):
            bad.append((r["PROJECT"], "FID_YEAR", fid))
        if first and not first.isdigit():
            bad.append((r["PROJECT"], "FIRST_OIL_YEAR", first))
        elif fid.isdigit() and first and int(first) < int(fid):
            bad.append((r["PROJECT"], "first oil before FID", f"{fid}>{first}"))
    assert not bad, bad


@pytest.mark.parametrize("name", sorted(EXPECTED_ROWS))
def test_well_split_matches_total(name):
    _, rows = _rows(name)
    bad = []
    for r in rows:
        prod, inj, total = (
            r[c].strip() for c in ("PRODUCER_WELLS", "INJECTOR_WELLS", "WELL_COUNT")
        )
        if prod and inj and total and float(prod) + float(inj) != float(total):
            bad.append((r["PROJECT"], prod, inj, total))
    assert not bad, bad


def test_buckskin_phase_1a_first_oil_forecast():
    # June 2017 prospectus, PDF p. 186, section 6.10.6.
    _, rows = _rows("americas-2016-2026.csv")
    row = next(r for r in rows if r["PROJECT"] == "Buckskin Phase 1A")
    assert row["FIRST_OIL_YEAR"] == "2019"
    assert row["SANCTIONED_CAPEX_USD_MM"] == "697"
    assert "Q4 2019" in row["NOTES"]
    assert "Q4 2018" not in row["NOTES"]
    assert "conflicting phase narrative" not in row["NOTES"]


@pytest.fixture
def europe_projects():
    return {row["PROJECT"]: row for row in _rows("europe-2016-2026.csv")[1]}


def test_buzzard_has_one_drill_centre_manifold(europe_projects):
    # OPRED determination pp. 1 and 3. The 8 production and 4 injection slots
    # share one manifold.
    assert europe_projects["Buzzard Phase 2"]["MANIFOLDS"] == "1"


def test_yggdrasil_gross_cost_includes_onshore_power(europe_projects):
    row = europe_projects["Yggdrasil (Hugin, Munin, Fulla; ex-NOAKA)"]
    assert (row["CAPEX_LOCAL"], row["CURRENCY"]) == ("115000", "NOK")
    assert row["SCOPE_IS_OFFSHORE_ONLY"] == "False"


@pytest.mark.parametrize(
    "project, expected",
    [
        ("Njord Future (Njord A + Njord Bravo upgrade)", "brownfield_redevelopment"),
        (
            "Snohvit Future (onshore compression + electrification)",
            "compression_upgrade",
        ),
        ("Ormen Lange Phase 3 (subsea compression)", "compression_upgrade"),
    ],
)
def test_europe_upgrade_investment_scope(europe_projects, project, expected):
    assert europe_projects[project]["DEVELOPMENT_TYPE"] == expected
