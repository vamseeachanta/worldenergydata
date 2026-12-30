"""Row counts, keys and pinned sample rows of the 2016-2026 sanctioned-project register (#1897)."""

import csv
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.cost import sanctioned_register

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def sr():
    return sanctioned_register


@pytest.fixture(scope="module")
def rows(sr):
    return sr.load_register(ROOT)


def _by_project(rows, tranche, project):
    matches = [r for r in rows if r.tranche == tranche and r.project == project]
    assert len(matches) == 1, (tranche, project)
    return matches[0]


# Changing a tranche changes these numbers on purpose; update them with the data.
EXPECTED = {
    "americas": {"rows": 33, "with_capex": 8},
    "asia-pacific-caspian": {"rows": 43, "with_capex": 27},
    "europe": {"rows": 66, "with_capex": 55},
    "africa-middle-east": {"rows": 41, "with_capex": 11},
}


def test_every_tranche_file_exists(sr):
    for name in sr.TRANCHES.values():
        assert (ROOT / sr.STAGING_DIR / name).is_file(), name


def test_row_and_capex_counts_are_pinned(sr, rows):
    summary = sr.summarize(rows)
    assert set(summary) == set(EXPECTED)
    for tranche, expected in EXPECTED.items():
        assert summary[tranche]["rows"] == expected["rows"], tranche
        assert summary[tranche]["with_capex"] == expected["with_capex"], tranche


def test_project_key_is_unique_across_all_tranches(rows):
    seen = {}
    for row in rows:
        assert row.project not in seen, (
            row.project,
            row.tranche,
            seen.get(row.project),
        )
        seen[row.project] = row.tranche


def test_east_med_projects_stay_in_the_europe_tranche(rows):
    # The Europe tranche already holds these; the Africa/ME file must not repeat them.
    africa = {r.project for r in rows if r.tranche == "africa-middle-east"}
    for project in (
        "Karish North",
        "Katlan (Phase 1: Athena + Zeus)",
        "Zohr (initial production phase)",
    ):
        _by_project(rows, "europe", project)
        assert project not in africa
    assert not any(p.startswith(("Zohr", "Katlan", "Karish")) for p in africa)


def test_every_capex_row_carries_currency_money_year_scope_and_quote(rows):
    for row in rows:
        if row.has_capex:
            assert row.currency, row.project
            assert row.money_year, row.project
            assert row.capex_scope and row.quoted_text, row.project
            assert row.source_url.startswith("http"), row.project
        assert row.confidence in {"high", "medium", "low"}, row.project
        assert row.fid_year is None or 2016 <= row.fid_year <= 2026, row.project


def test_sample_africa_middle_east_row(rows):
    row = _by_project(
        rows, "africa-middle-east", "Begonia (Block 17/06 tie-back to Pazflor)"
    )
    assert (row.operator, row.country, row.fid_year) == (
        "TotalEnergies",
        "Angola",
        2022,
    )
    assert (row.capex_announced, row.currency, row.money_year) == (850.0, "USD", 2022)
    assert row.capex_usd_mm == 850.0
    assert row.confidence == "high"
    assert (
        row.source_url
        == "https://echanges.dila.gouv.fr/OPENDATA/AMF/BWR/2022/07/FCBWR143782_20220728.pdf"
    )
    q = row.quantities
    assert (q["well_count"], q["producer_wells"], q["injector_wells"]) == (5, 3, 2)
    assert (q["umbilical_km"], q["tieback_km"], q["peak_production_boepd"]) == (
        15,
        20,
        30000,
    )
    assert q["water_depth_m"] is None and q["topsides_weight_t"] is None
    assert "water_depth_m" in row.not_public()


def test_sample_middle_east_row(rows):
    row = _by_project(rows, "africa-middle-east", "Umm Shaif Gas Cap development")
    assert (row.fid_year, row.capex_announced, row.currency, row.money_year) == (
        2026,
        6200.0,
        "USD",
        2026,
    )
    assert row.capex_scope == "gross (100%), Umm Shaif Gas Cap development"
    assert row.quantities["well_count"] == 14


def test_sample_local_currency_rows_keep_the_announced_currency(rows):
    neptun = _by_project(rows, "europe", "Neptun Deep (Domino + Pelican South)")
    assert (neptun.capex_announced, neptun.currency, neptun.money_year) == (
        4000.0,
        "EUR",
        2023,
    )
    assert neptun.capex_usd_mm is None  # no conversion is made here
    sole = _by_project(rows, "asia-pacific-caspian", "Sole gas project (upstream)")
    assert (sole.capex_announced, sole.currency, sole.quantities["water_depth_m"]) == (
        355.0,
        "AUD",
        124,
    )


def test_sample_americas_row_without_currency_column(rows):
    row = _by_project(rows, "americas", "Fenix (CMA-1)")
    # The Americas file has USD only, so the loader reads the currency as USD.
    assert (row.capex_announced, row.currency, row.money_year) == (706.0, "USD", 2022)
    assert (row.quantities["water_depth_m"], row.quantities["tieback_km"]) == (70, 35)


def test_largest_lists_usd_rows_in_descending_order(sr, rows):
    top = sr.largest(rows, "africa-middle-east")
    assert len(top) == 10
    assert top[0].project == "Umm Shaif Gas Cap development"
    values = [r.capex_usd_mm for r in top]
    assert values == sorted(values, reverse=True)


# --- rule checks on synthetic files -------------------------------------------------


def _write(path, sr, overrides, extra_columns=()):
    columns = list(sr.REQUIRED_COLUMNS) + ["CAPEX_LOCAL", "CURRENCY", *extra_columns]
    record = {c: "" for c in columns}
    record.update(
        PROJECT="Example field",
        SOURCE_URL="https://example.org/release",
        ACCESSED_DATE="2024-02-29",
        PAGE_REFERENCE="p.1",
        CONFIDENCE="medium",
        FID_YEAR="2020",
    )
    record.update(overrides)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(record))
        writer.writeheader()
        writer.writerow(record)
    return path


def test_not_public_text_reads_as_blank(sr, tmp_path):
    path = _write(
        tmp_path / "t.csv",
        sr,
        {"WATER_DEPTH_M": "not public", "TIEBACK_KM": "Not Public"},
    )
    (row,) = sr.read_tranche(path, "t")
    assert (
        row.quantities["water_depth_m"] is None and row.quantities["tieback_km"] is None
    )
    assert not row.has_capex


@pytest.mark.parametrize("value", ["NaN", "Infinity"])
def test_nonfinite_capex_is_rejected(sr, tmp_path, value):
    path = _write(
        tmp_path / "t.csv",
        sr,
        {
            "SANCTIONED_CAPEX_USD_MM": value,
            "CAPEX_SCOPE": "gross",
            "CAPEX_BASIS": "announced",
            "CAPEX_STATEMENT_YEAR": "2020",
            "QUOTED_TEXT": "Project cost",
        },
    )
    with pytest.raises(sr.RegisterError, match="finite"):
        sr.read_tranche(path, "t")


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"CAPEX_LOCAL": "100", "CURRENCY": ""}, "CAPEX_LOCAL without CURRENCY"),
        (
            {
                "SANCTIONED_CAPEX_USD_MM": "100",
                "CAPEX_SCOPE": "gross",
                "CAPEX_BASIS": "x",
                "CAPEX_STATEMENT_YEAR": "2020",
            },
            "without QUOTED_TEXT",
        ),
        (
            {
                "SANCTIONED_CAPEX_USD_MM": "100",
                "QUOTED_TEXT": "q",
                "CAPEX_SCOPE": "gross",
                "CAPEX_BASIS": "x",
            },
            "without CAPEX_STATEMENT_YEAR",
        ),
        ({"FID_YEAR": "2014"}, "outside 2016-2026"),
        ({"CONFIDENCE": "certain"}, "CONFIDENCE"),
        ({"SOURCE_URL": "Operator release"}, "SOURCE_URL"),
        ({"SOURCE_URL": "https://"}, "SOURCE_URL"),
        ({"SOURCE_URL": "https:// /release"}, "SOURCE_URL"),
        ({"SOURCE_URL": "https://Operator release"}, "SOURCE_URL"),
        ({"SOURCE_URL": "http://exam\tple.org/release"}, "SOURCE_URL"),
        ({"SOURCE_URL": "https://example.org "}, "SOURCE_URL"),
        ({"ACCESSED_DATE": "2026-02-29"}, "ACCESSED_DATE"),
        ({"WATER_DEPTH_M": "about 1500"}, "line 2"),
    ],
)
def test_rule_breaks_fail_loudly(sr, tmp_path, overrides, message):
    path = _write(tmp_path / "t.csv", sr, overrides)
    with pytest.raises(sr.RegisterError, match=message):
        sr.read_tranche(path, "t")


@pytest.mark.parametrize(
    "value",
    [
        False,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.int32(2024),
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2024, 2, 29),
        np.datetime64("2024-02-29"),
        1j,
    ],
)
def test_check_row_reports_non_text_citations(sr, rows, value):
    row = replace(rows[0], source_url=value, accessed_date=value)
    errors = sr.check_row(row, {})
    assert any("SOURCE_URL" in error for error in errors)
    assert any("ACCESSED_DATE" in error for error in errors)


def test_row_checks_require_a_tranche_name_and_csv_record(sr, rows):
    with pytest.raises(ValueError, match="tranche"):
        sr._row(np.timedelta64(1, "D"), {})
    with pytest.raises(ValueError, match="tranche"):
        sr._row(" ", {})
    with pytest.raises(TypeError, match="record"):
        sr._row("americas", None)
    with pytest.raises(TypeError, match="RegisterRow"):
        sr.check_row("not a row", {})
    with pytest.raises(TypeError, match="record"):
        sr.check_row(rows[0], None)


def test_unknown_column_is_rejected(sr, tmp_path):
    path = _write(
        tmp_path / "t.csv",
        sr,
        {"ESTIMATED_CAPEX": ""},
        extra_columns=("ESTIMATED_CAPEX",),
    )
    with pytest.raises(sr.RegisterError, match="unknown columns"):
        sr.read_tranche(path, "t")


def test_unknown_tranche_name(sr):
    with pytest.raises(KeyError):
        sr.load_register(ROOT, ["antarctica"])


@pytest.mark.parametrize(
    "notes, expected",
    [
        ("second_source=https://example.org/a: agrees", True),
        ("SECOND_SOURCE_COST = https://example.org/b", True),
        ("SECOND_SOURCE=none found", False),
        ("second_source=NOT ESTABLISHED", False),
        ("PROVISIONAL_SECOND_SOURCE: no independent second source", False),
    ],
)
def test_second_source_needs_a_recorded_url(sr, tmp_path, notes, expected):
    path = _write(tmp_path / "t.csv", sr, {"NOTES": notes})
    (row,) = sr.read_tranche(path, "t")
    assert row.has_second_source is expected


def test_second_source_checks_on_the_largest_africa_middle_east_rows(sr, rows):
    top = sr.largest(rows, "africa-middle-east")
    missing = [r.project for r in top if not r.has_second_source]
    # Recorded honestly: one of the ten has no independent second source yet.
    assert missing == ["Tamar development drilling phase (Tamar 12 and Tamar 3ST)"]


def test_second_source_checks_on_the_largest_europe_rows(sr, rows):
    top = sr.largest(rows, "europe")
    assert len(top) == 10
    assert [r.project for r in top if not r.has_second_source] == []


def test_second_source_checks_on_the_largest_americas_rows(sr, rows):
    top = sr.largest(rows, "americas")
    missing = [r.project for r in top if not r.has_second_source]
    # Monument now has one. These three have no independent cost match yet.
    assert missing == [
        "Mero initial development (Mero 1-4)",
        "Shenandoah South",
        "Buckskin Phase 1A",
    ]
