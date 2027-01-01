"""Schema, unit, source and derivation tests for the Megaprojects reference-class tables."""

from __future__ import annotations

import csv
import datetime
import re
import runpy
import shutil
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.cost import megaprojects as mp

ROOT = Path(__file__).resolve().parents[3]
CURATED = ROOT / "data" / "modules" / "cost" / "curated"
SPECS = mp.SPECS


def read(name: str) -> tuple[list[str], list[dict[str, str]]]:
    with (CURATED / name).open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


# --- committed tables -------------------------------------------------------


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.name)
def test_header_matches_schema(spec):
    header, _ = read(spec.csv)
    assert tuple(header) == spec.columns
    header, _ = read(spec.sources_csv)
    assert tuple(header) == (spec.key,) + mp.SOURCE_COLUMNS


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.name)
def test_committed_table_validates(spec):
    rows = mp.load_table(spec, ROOT)
    assert rows


def test_row_counts_in_scope():
    assert len(mp.load_lng_export_terminals(ROOT)) >= 66
    assert len(mp.load_data_center_campuses(ROOT)) >= 47
    assert len(mp.load_energy_industry_projects(ROOT)) >= 60


def test_cost_coverage_after_the_gap_search():
    """Before the Dec 2026 search: 44 LNG costs (16 latest), 50 campus costs, 4 IT flags."""
    lng = mp.load_lng_export_terminals(ROOT)
    campuses = mp.load_data_center_campuses(ROOT)
    # 56 after the search, less the four Venture Global phases whose only figure
    # was a financing package (Dec 2026 financing review).
    assert sum(bool(r["ANNOUNCED_COST_MM"] or r["LATEST_COST_MM"]) for r in lng) >= 52
    assert sum(bool(r["LATEST_COST_MM"]) for r in lng) >= 26
    assert sum(bool(r["ANNOUNCED_CAPEX_MM"]) for r in campuses) >= 58
    assert sum(r["CAPEX_INCLUDES_IT"] == "true" for r in campuses) >= 4
    assert sum(r["CAPEX_INCLUDES_IT"] == "false" for r in campuses) >= 2


def test_energy_industry_breadth():
    rows = mp.load_energy_industry_projects(ROOT)
    kinds = {r["KIND"] for r in rows}
    assert len(kinds) >= 6, kinds
    assert len({r["COUNTRY"] for r in rows}) >= 20


def _countries(values):
    """Countries named by COUNTRY values; a cross-border pair names two."""
    return {c for v in values for c in v.split(" and ")}


def test_energy_industry_country_counts_in_docs():
    """Check country and comparable start counts in the README and Table 1."""
    rows = mp.load_energy_industry_projects(ROOT)
    total = len(_countries(r["COUNTRY"] for r in rows))
    readme = (ROOT / "data" / "modules" / "cost" / "README.md").read_text(
        encoding="utf-8"
    )
    table = "megaprojects_energy_industry_projects.csv"
    line = next(x for x in readme.splitlines() if table in x)
    assert re.search(rf"\b{total} countries\b", line), (total, line)
    doc = (CURATED / "MEGAPROJECTS_ENERGY_INDUSTRY_PROJECTS.md").read_text(
        encoding="utf-8"
    )
    for kind in {r["KIND"] for r in rows}:
        row = next(x for x in doc.splitlines() if x.startswith(f"| {kind} |"))
        cells = row.split("|")
        projects = [r for r in rows if r["KIND"] == kind]
        countries = _countries(r["COUNTRY"] for r in projects)
        assert int(cells[3]) == len(countries), kind
        starts = sum(
            bool(r["STARTUP_PLANNED"] and r["STARTUP_ACTUAL"]) for r in projects
        )
        assert int(cells[7]) == starts, kind


def test_energy_comparable_schedule_counts():
    rows = mp.load_energy_industry_projects(ROOT)
    precision = [r["SLIP_PRECISION"] for r in rows if r["SCHEDULE_SLIP_MONTHS"]]
    months, years = precision.count("month"), precision.count("year")
    assert (len(precision), months, years) == (37, 10, 27)
    doc = (CURATED / "MEGAPROJECTS_ENERGY_INDUSTRY_PROJECTS.md").read_text(
        encoding="utf-8"
    )
    assert (
        f"{len(precision)} comparable schedules, {months} have month precision "
        f"and {years} have year precision"
    ) in doc


def test_lng_coverage_in_readme():
    rows = mp.load_lng_export_terminals(ROOT)
    readme = (CURATED.parent / "README.md").read_text(encoding="utf-8")
    line = next(x for x in readme.splitlines() if mp.LNG.csv in x)
    assert f"{len(rows)} LNG" in line
    costs = sum(bool(r["COST_PER_TPA"]) for r in rows)
    slips = sum(bool(r["SCHEDULE_SLIP_MONTHS"]) for r in rows)
    assert f"{costs} unit costs" in line
    assert f"{slips} schedule comparisons" in line


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.name)
def test_every_row_has_a_source_and_every_source_a_row(spec):
    _, rows = read(spec.csv)
    _, sources = read(spec.sources_csv)
    ids = {r[spec.key] for r in rows}
    cited = {s[spec.key] for s in sources}
    assert ids <= cited, f"rows without a source: {sorted(ids - cited)}"
    assert cited <= ids, f"sources without a row: {sorted(cited - ids)}"
    assert all(s["URL"].startswith(("https://", "http://")) for s in sources)


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.name)
def test_cost_figures_are_cited(spec):
    """Every reported cost or budget outcome needs a source naming that column."""
    _, rows = read(spec.csv)
    _, sources = read(spec.sources_csv)
    supported: dict[str, set[str]] = {}
    for s in sources:
        supported.setdefault(s[spec.key], set()).update(s["SUPPORTS"].split(";"))
    cost_columns = {
        mp.LNG.name: ("ANNOUNCED_COST_MM", "LATEST_COST_MM", "REPORTED_ON_BUDGET"),
        mp.DATA_CENTERS.name: ("ANNOUNCED_CAPEX_MM",),
    }.get(
        spec.name,
        (
            "ANNOUNCED_COST_MM",
            "ANNOUNCED_COST_MONEY_YEAR",
            "LATEST_COST_MM",
            "LATEST_COST_MONEY_YEAR",
            "SIZE",
            "APPROVAL_DATE",
        ),
    )
    for row in rows:
        for column in cost_columns:
            if row[column]:
                assert column in supported[row[spec.key]], (row[spec.key], column)


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.name)
def test_derived_columns_recomputed(spec):
    _, rows = read(spec.csv)
    derive = mp.DERIVE[spec.name]
    for row in rows:
        for column, value in derive(row).items():
            assert row[column] == value, (row[spec.key], column)


def test_lng_units():
    for row in mp.load_lng_export_terminals(ROOT):
        if row["CAPACITY_MTPA"]:
            assert 0 < float(row["CAPACITY_MTPA"]) <= 40
        if row["COST_PER_TPA"] and row["COST_PER_TPA_CURRENCY"] == "USD":
            # USD per tonne per annum: real projects sit between a few hundred and a few thousand.
            assert 100 <= float(row["COST_PER_TPA"]) <= 10000, row["LNG_PROJECT_ID"]
        if row["SCHEDULE_SLIP_MONTHS"]:
            assert -36 <= int(row["SCHEDULE_SLIP_MONTHS"]) <= 180, row["LNG_PROJECT_ID"]


@pytest.mark.parametrize(
    "project, announced, year, latest, latest_year, growth, basis",
    [
        ("png_lng", "15000", "2010", "19000", "2012", "26.7", "latest_vs_announced"),
        ("gorgon_lng", "37000", "2009", "54000", "2016", "45.9", "latest_vs_announced"),
        (
            "freeport_lng_t1_3",
            "12500",
            "2015",
            "13500",
            "2020",
            "8.0",
            "latest_vs_announced",
        ),
        ("yamal_lng", "26900", "2013", "", "", "0.0", "reported_on_budget"),
        (
            "pluto_t2_scarborough",
            "12000",
            "2021",
            "12500",
            "2024",
            "4.2",
            "provisional",
        ),
    ],
)
def test_lng_cost_revisions(
    project, announced, year, latest, latest_year, growth, basis
):
    row = next(
        r for r in mp.load_lng_export_terminals(ROOT) if r[mp.LNG.key] == project
    )
    assert row["ANNOUNCED_COST_CURRENCY"] == "USD"
    assert (row["ANNOUNCED_COST_MM"], row["ANNOUNCED_COST_MONEY_YEAR"]) == (
        announced,
        year,
    )
    assert row["LATEST_COST_CURRENCY"] == ("USD" if latest else "")
    assert (row["LATEST_COST_MM"], row["LATEST_COST_MONEY_YEAR"]) == (
        latest,
        latest_year,
    )
    assert (row["COST_GROWTH_PCT"], row["COST_GROWTH_BASIS"]) == (growth, basis)
    if project == "gorgon_lng":
        assert "AUD 43 billion" in row["NOTES"] and "conversion" in row["NOTES"]


def test_unfinished_lng_projects_are_provisional_even_without_a_cost_update():
    for row in mp.load_lng_export_terminals(ROOT):
        if row["STATUS"] != "operating":
            assert row["COST_GROWTH_BASIS"] == "provisional", row[mp.LNG.key]


def test_data_center_units():
    for row in mp.load_data_center_campuses(ROOT):
        if row["PLANNED_CAPACITY_MW"]:
            assert 1 <= float(row["PLANNED_CAPACITY_MW"]) <= 20000
        if row["COST_PER_MW_MM"] and row["CAPEX_CURRENCY"] == "USD":
            # Millions of USD per MW: shell-only builds near 5, all-in with chips can exceed 40.
            assert 0.5 <= float(row["COST_PER_MW_MM"]) <= 100, row["CAMPUS_ID"]


# --- derivation rules -------------------------------------------------------


@pytest.mark.parametrize(
    "planned, actual, expected",
    [
        ("2015-11", "2016-02", (3, "month")),
        ("2014", "2016-03", (24, "year")),
        ("2020-06", "2019-12", (-6, "month")),
        ("2020", "", (None, "")),
        ("", "2020-01", (None, "")),
    ],
)
def test_slip_months(planned, actual, expected):
    assert mp.slip_months(planned, actual) == expected


def lng_row(**overrides):
    row = {c: "" for c in mp.LNG.input_columns}
    row.update(
        LNG_PROJECT_ID="demo",
        LNG_PROJECT="Demo LNG",
        COUNTRY="Nowhere",
        OPERATOR="Demo Co",
        CAPACITY_MTPA="10",
        TRAINS="2",
        DEVELOPMENT_TYPE="greenfield",
        FID_DATE="2015-06",
        FID_YEAR="2015",
        CONCEPT="onshore",
        STARTUP_PLANNED="2019-01",
        STARTUP_ACTUAL="2020-07",
        ANNOUNCED_COST_MM="10000",
        ANNOUNCED_COST_CURRENCY="USD",
        ANNOUNCED_COST_MONEY_YEAR="2015",
        ANNOUNCED_COST_IS_ESTIMATE="false",
        COST_SCOPE="Plant",
        COST_SCOPE_CLASS="liquefaction_plant",
        FINANCING_COSTS="not_stated",
        STATUS="operating",
    )
    row.update(overrides)
    row.update(mp.derive_lng(row))
    return row


def test_lng_cost_per_tpa_prefers_latest_cost():
    row = lng_row(
        LATEST_COST_MM="15000",
        LATEST_COST_CURRENCY="USD",
        LATEST_COST_MONEY_YEAR="2020",
        LATEST_COST_IS_ESTIMATE="false",
    )
    assert row["COST_PER_TPA"] == "1500"
    assert row["COST_PER_TPA_BASIS"] == "latest"
    assert row["COST_GROWTH_PCT"] == "50.0"
    assert row["SCHEDULE_SLIP_MONTHS"] == "18"


def test_lng_no_growth_across_currencies():
    row = lng_row(
        LATEST_COST_MM="20000",
        LATEST_COST_CURRENCY="AUD",
        LATEST_COST_MONEY_YEAR="2020",
        LATEST_COST_IS_ESTIMATE="false",
    )
    assert row["COST_GROWTH_PCT"] == ""
    assert row["COST_PER_TPA_CURRENCY"] == "AUD"


def test_reported_on_budget_does_not_create_a_final_cost():
    row = lng_row(REPORTED_ON_BUDGET="true")
    assert row["COST_GROWTH_PCT"] == "0.0"
    assert row["COST_PER_TPA_BASIS"] == "announced"
    assert lng_row()["COST_GROWTH_PCT"] == ""


def test_lng_blank_cost_gives_blank_derivations():
    row = lng_row(
        ANNOUNCED_COST_MM="",
        ANNOUNCED_COST_CURRENCY="",
        ANNOUNCED_COST_MONEY_YEAR="",
        ANNOUNCED_COST_IS_ESTIMATE="",
    )
    assert (
        row["COST_PER_TPA"]
        == row["COST_PER_TPA_CURRENCY"]
        == row["COST_PER_TPA_BASIS"]
        == ""
    )


def test_data_center_cost_per_mw():
    row = {"ANNOUNCED_CAPEX_MM": "10000", "PLANNED_CAPACITY_MW": "400"}
    assert mp.derive_data_center(row) == {"IT_MW": "", "COST_PER_MW_MM": "25.00"}
    row = {"ANNOUNCED_CAPEX_MM": "10000", "PLANNED_CAPACITY_MW": ""}
    assert mp.derive_data_center(row) == {"IT_MW": "", "COST_PER_MW_MM": ""}


# --- validator rejects bad rows --------------------------------------------


def source(**overrides):
    src = {
        "LNG_PROJECT_ID": "demo",
        "URL": "https://example.org/demo",
        "PUBLISHER": "Example",
        "PUBLISHED_DATE": "2015-06-01",
        "ACCESSED_DATE": "2026-12-15",
        "SUPPORTS": "ANNOUNCED_COST_MM",
        "QUOTE": "",
        "ACCESS_RESULT": "opened",
    }
    src.update(overrides)
    return src


def test_validator_accepts_good_row():
    mp.validate(mp.LNG, [lng_row()], [source()])


@pytest.mark.parametrize(
    "row, sources, message",
    [
        (lng_row(), [], "no source"),
        (lng_row(), [source(URL="example.org")], "URL must be http"),
        (lng_row(), [source(SUPPORTS="NOT_A_COLUMN")], "SUPPORTS"),
        (lng_row(CAPACITY_MTPA="0"), [source()], "CAPACITY_MTPA"),
        (lng_row(DEVELOPMENT_TYPE="mixed"), [source()], "DEVELOPMENT_TYPE"),
        (lng_row(ANNOUNCED_COST_CURRENCY="usd"), [source()], "ISO code"),
        (lng_row(REPORTED_ON_BUDGET="yes"), [source()], "REPORTED_ON_BUDGET"),
        (
            lng_row(REPORTED_ON_BUDGET="true", STATUS="partially_operating"),
            [source()],
            "REPORTED_ON_BUDGET",
        ),
        (lng_row(NOTES="cost \u2014 high"), [source()], "em or en dash"),
        ({**lng_row(), "COST_PER_TPA": "1"}, [source()], "recomputed"),
        (lng_row(STARTUP_ACTUAL="2014"), [source()], "before FID"),
    ],
)
def test_validator_rejects(row, sources, message):
    with pytest.raises(ValueError, match=message):
        mp.validate(mp.LNG, [row], sources)


def test_write_recomputes_derived_columns(tmp_path):
    curated = tmp_path / "data" / "modules" / "cost" / "curated"
    curated.mkdir(parents=True)
    for spec in SPECS:
        shutil.copy(CURATED / spec.sources_csv, curated / spec.sources_csv)
        _header, rows = read(spec.csv)
        for row in rows:
            for column in spec.derived_columns:
                row[column] = ""
        mp._write(curated / spec.csv, spec.columns, rows)
    assert mp.main(["--root", str(tmp_path), "--write"]) == 0
    for spec in SPECS:
        assert (curated / spec.csv).read_bytes() == (CURATED / spec.csv).read_bytes()


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.name)
def test_tables_stay_out_of_the_field_crosswalk(spec):
    """The field crosswalk reserves PROJECT and PROJECT_ID for offshore projects."""
    for name in (spec.csv, spec.sources_csv):
        header, _ = read(name)
        assert not {"PROJECT", "PROJECT_ID"} & set(header), name


@pytest.mark.parametrize(
    "fields, match",
    [
        ({"CONCEPT": "greenfield"}, "CONCEPT"),
        ({"FID_DATE": "2015-02-29"}, "FID_DATE"),
        ({"FID_DATE": "2014"}, "FID_YEAR"),
        ({"TARGET_FID_DATE": "2028"}, "pre_fid"),
        (
            {"STATUS": "pre_fid", "FID_DATE": "", "FID_YEAR": "", "STARTUP_ACTUAL": ""},
            "TARGET_FID_DATE",
        ),
        ({"STARTUP_EXPECTED": "2014"}, "before FID"),
        ({"ANNOUNCED_COST_MONEY_YEAR": ""}, "MONEY_YEAR"),
        ({"ANNOUNCED_COST_MM": "nan"}, "positive"),
        ({"FIGURE_1_LATEST": "true"}, "without FIGURE"),
    ],
)
def test_invalid_lng_inputs(fields, match):
    with pytest.raises(ValueError, match=match):
        mp.validate(mp.LNG, [lng_row(**fields)], [source()])


@pytest.mark.parametrize(
    "scope",
    [
        "Project financing package for Phase 1, used as a proxy for cost",
        "Total Phase 1 project financing, including EPC and owner costs",
        "Phase 2 financing package",
        "Base project financing",
        "Phase 2 financing including remaining construction",
        "Term loan for Train 7",
        "Construction financing-package",
        "Construction financing  package",
        "Project-finance   package",
    ],
)
def test_lng_cost_scope_cannot_be_a_loan_or_financing_package(scope):
    row = lng_row(COST_SCOPE=scope, FINANCING_COSTS="included")
    with pytest.raises(ValueError, match="loan or financing package"):
        mp.validate(mp.LNG, [row], [source()])


@pytest.mark.parametrize(
    "scope", ["2019 project finance package", "Construction financing"]
)
def test_calcasieu_financing_cannot_create_cost_growth(scope):
    rows = mp.load_lng_export_terminals(ROOT)
    row = next(r for r in rows if r[mp.LNG.key] == "calcasieu_pass")
    row.update(
        ANNOUNCED_COST_MM="5800",
        ANNOUNCED_COST_CURRENCY="USD",
        ANNOUNCED_COST_MONEY_YEAR="2019",
        ANNOUNCED_COST_IS_ESTIMATE="false",
        COST_SCOPE=scope,
    )
    row.update(mp.derive_lng(row))
    assert row["COST_GROWTH_PCT"] == "72.4"  # (10,000 / 5,800 - 1) * 100
    with pytest.raises(ValueError, match="calcasieu_pass: COST_SCOPE"):
        mp.validate(mp.LNG, rows, mp.load_sources(mp.LNG, ROOT))


def test_lng_notes_distinguish_funding_and_new_capacity():
    rows = {r[mp.LNG.key]: r for r in mp.load_lng_export_terminals(ROOT)}
    rio = rows["rio_grande_lng_p1"]
    assert "debt and equity" in rio["NOTES"]
    assert "is a loan" not in rio["NOTES"]
    assert (rio["ANNOUNCED_COST_MM"], rio["COST_PER_TPA"]) == ("18000", "1023")
    papua = rows["papua_lng"]
    assert "left blank" not in papua["NOTES"]
    assert (papua["CAPACITY_MTPA"], papua["COST_PER_TPA"]) == ("4", "3500")


def test_lng_total_may_include_financing_when_the_field_says_so():
    scope = "FID estimate including financing and reserves"
    mp.validate(
        mp.LNG, [lng_row(COST_SCOPE=scope, FINANCING_COSTS="included")], [source()]
    )
    with pytest.raises(ValueError, match="FINANCING_COSTS"):
        mp.validate(mp.LNG, [lng_row(COST_SCOPE=scope)], [source()])


@pytest.mark.parametrize(
    "fields",
    [
        {"FINANCING_COSTS": ""},
        {"FINANCING_COSTS": "some"},
        {
            "ANNOUNCED_COST_MM": "",
            "ANNOUNCED_COST_CURRENCY": "",
            "ANNOUNCED_COST_MONEY_YEAR": "",
            "ANNOUNCED_COST_IS_ESTIMATE": "",
            "COST_SCOPE": "",
        },
    ],
)
def test_lng_financing_field_goes_with_a_cost(fields):
    with pytest.raises(ValueError, match="FINANCING_COSTS"):
        mp.validate(mp.LNG, [lng_row(**fields)], [source()])


def test_financing_packages_are_not_recorded_as_lng_costs():
    """Dec 2026 review: a loan is not a cost; totals with financing say so in a field."""
    rows = {r["LNG_PROJECT_ID"]: r for r in mp.load_lng_export_terminals(ROOT)}
    for rid in ("plaquemines_p1", "plaquemines_p2", "cp2_lng_p1", "cp2_lng_p2"):
        assert (
            not rows[rid]["ANNOUNCED_COST_MM"] and not rows[rid]["LATEST_COST_MM"]
        ), rid
        assert "financing" in rows[rid]["NOTES"], rid
    assert rows["rio_grande_lng_p1"]["ANNOUNCED_COST_MM"] == "18000"
    assert rows["commonwealth_lng"]["ANNOUNCED_COST_MM"] == "13000"
    for rid in (
        "rio_grande_lng_p1",
        "cameron_lng_t1_3",
        "rio_grande_t4",
        "rio_grande_t5",
        "corpus_christi_stage1",
    ):
        assert rows[rid]["FINANCING_COSTS"] == "included", rid


def test_it_load_requires_explicit_basis():
    for basis in ("facility", "unspecified", "IT"):
        row = {
            "ANNOUNCED_CAPEX_MM": "",
            "PLANNED_CAPACITY_MW": "400",
            "CAPACITY_BASIS": basis,
        }
        assert mp.derive_data_center(row)["IT_MW"] == ("400" if basis == "IT" else "")


def test_figure_rejects_incomplete_ranges_and_unconverted_costs():
    row = lng_row(FIGURE_1_ORDER="1", FIGURE_1_BASIS="Plant", FIGURE_1_LATEST="false")
    with pytest.raises(ValueError, match="CAPACITY"):
        mp.figure_1_point(dict(row, FIGURE_1_CAPACITY_MIN_MTPA="5"))
    with pytest.raises(ValueError, match="FID"):
        mp.figure_1_point(dict(row, ANNOUNCED_COST_CURRENCY="CAD"))


def test_website_exports(tmp_path):
    export = runpy.run_path(str(ROOT / "scripts/cost/export_megaprojects.py"))["export"]
    export(tmp_path)
    first = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    export(tmp_path)
    assert first == {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    def records(name):
        with (tmp_path / f"{name}.csv").open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    points = records("lng_figure_1")
    # 19 less Calcasieu Pass, whose 2019 point was a financing amount (round 2).
    assert len(points) == 18
    assert [r["FID_YEAR"] for r in points] == sorted(r["FID_YEAR"] for r in points)
    by_id = {r[mp.LNG.key]: r for r in points}
    # Independent chart checks for funding, scope, currency and capacity differences.
    assert by_id["lng_canada_p1"]["FID_MIN_USD_PER_TPA"] == "1000"
    assert by_id["lng_canada_p1"]["FID_MAX_USD_PER_TPA"] == "1286"
    assert by_id["nfe_qatar"]["FID_MIN_USD_PER_TPA"] == "871"
    assert by_id["nfe_qatar"]["FID_MAX_USD_PER_TPA"] == "898"
    assert by_id["ichthys_lng"]["LATEST_MAX_USD_PER_TPA"] == "5357"
    assert by_id["golden_pass_lng"]["LATEST_MIN_USD_PER_TPA"] == "725"
    # Owner capital cost, not the 18.4 bn financing package: 18,000 / 17.6.
    assert by_id["rio_grande_lng_p1"]["FID_MIN_USD_PER_TPA"] == "1023"
    assert not {"plaquemines_p1", "plaquemines_p2", "cp2_lng_p1"} & set(by_id)
    assert not by_id["glng"]["LATEST_MIN_USD_PER_TPA"]
    pipeline = records("lng_sanctioned")
    targets = records("lng_pre_fid")
    assert all(r["FID_DATE"] and not r["STARTUP_ACTUAL"] for r in pipeline)
    assert all(r["TARGET_FID_DATE"] and not r["FID_DATE"] for r in targets)
    assert {r[mp.LNG.key] for r in pipeline if r["FID_YEAR"] == "2026"} >= {
        "cp2_lng_p2",
        "commonwealth_lng",
        "delfin_flng_1",
        "sabine_pass_expansion_p1",
        "papua_lng",
        "lng_canada_p2",
        "argentina_lng",
        "krakawi_flng",
    }
    assert {r[mp.LNG.key] for r in targets} >= {"abadi_lng", "rovuma_lng"}
    sites = records("data_center_campuses")
    assert len(sites) == sum(
        row["RECORD_TYPE"] == "campus" for row in mp.load_data_center_campuses(ROOT)
    )
    assert all(r["RECORD_TYPE"] == "campus" for r in sites)
    assert len(records("source_review")) == sum(
        s["ACCESS_RESULT"] == "unavailable"
        for spec in (mp.LNG, mp.DATA_CENTERS)
        for s in mp.load_sources(spec, ROOT)
    )
    assert {r[mp.LNG.key] for r in pipeline} == {
        r[mp.LNG.key]
        for r in mp.load_lng_export_terminals(ROOT)
        if r["STATUS"] in ("under_construction", "sanctioned", "suspended")
        and r["FID_DATE"]
    }


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.name)
def test_new_metrics_have_field_level_sources(spec):
    supported = {}
    for src in mp.load_sources(spec, ROOT):
        supported.setdefault(src[spec.key], set()).update(src["SUPPORTS"].split(";"))
    for row in mp.load_table(spec, ROOT):
        fields = {
            "TARGET_FID_DATE",
            "STARTUP_EXPECTED",
            "FID_DATE",
            "PLANNED_CAPACITY_MW",
            "TRAINS",
            "CAPACITY_MTPA",
            "STARTUP_ACTUAL",
            "STARTUP_PLANNED",
        }
        fields.update(c for c in row if c.startswith("FIGURE_1_") and "_M" in c)
        for name in fields:
            if row.get(name):
                assert name in supported[row[spec.key]], (row[spec.key], name)


# --- data center stage, location and verification fields --------------------


def dc_row(**overrides):
    row = {c: "" for c in mp.DATA_CENTERS.input_columns}
    row.update(
        CAMPUS_ID="demo_dc",
        CAMPUS="Demo campus",
        RECORD_TYPE="campus",
        COUNTRY="USA",
        PLANNED_CAPACITY_MW="1000",
        CAPACITY_BASIS="IT",
        STATUS="pre_fid",
        STATUS_AS_OF="2026-12",
        STAGE_EVIDENCE="County rezoning approved; no lease or financing",
        LATITUDE="32.45",
        LONGITUDE="-99.73",
        LOCATION_PRECISION="town",
        COORD_SOURCE="US Census Bureau Gazetteer",
        VERIFIED="true",
    )
    row.update(overrides)
    row.update(mp.derive_data_center(row))
    return row


def dc_source(**overrides):
    src = {
        "CAMPUS_ID": "demo_dc",
        "URL": "https://example.org/dc",
        "PUBLISHER": "Example",
        "PUBLISHED_DATE": "2026-11-01",
        "ACCESSED_DATE": "2026-12-15",
        "SUPPORTS": "PLANNED_CAPACITY_MW;STATUS",
        "QUOTE": "",
        "ACCESS_RESULT": "opened",
    }
    src.update(overrides)
    return src


def test_data_center_validator_accepts_good_row():
    mp.validate(mp.DATA_CENTERS, [dc_row()], [dc_source()])
    mp.validate(mp.DATA_CENTERS, [dc_row(STATUS="sanctioned")], [dc_source()])


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"STATUS": "announced"}, "bad STATUS"),
        ({"STAGE_EVIDENCE": ""}, "STAGE_EVIDENCE required"),
        ({"VERIFIED": ""}, "VERIFIED must be"),
        ({"LONGITUDE": ""}, "go together"),
        ({"LATITUDE": "95"}, "out of range"),
        ({"LOCATION_PRECISION": "street"}, "LOCATION_PRECISION"),
        ({"COORD_SOURCE": ""}, "COORD_SOURCE required"),
        ({"RECORD_TYPE": "programme"}, "no single location"),
        (
            {"LATITUDE": "", "LONGITUDE": ""},
            "coordinate fields without coordinates",
        ),
        ({"CAPEX_INCLUDES_IT": "true"}, "CAPEX_INCLUDES_IT"),
        (
            {
                "ANNOUNCED_CAPEX_MM": "10000",
                "CAPEX_CURRENCY": "USD",
                "CAPEX_MONEY_YEAR": "2026",
                "CAPEX_IS_ESTIMATE": "false",
                "CAPEX_INCLUDES_IT": "maybe",
            },
            "CAPEX_INCLUDES_IT",
        ),
    ],
)
def test_data_center_validator_rejects(overrides, message):
    with pytest.raises(ValueError, match=message):
        mp.validate(mp.DATA_CENTERS, [dc_row(**overrides)], [dc_source()])


def test_committed_campuses_have_stage_evidence_and_a_verified_flag():
    rows = mp.load_data_center_campuses(ROOT)
    assert {r["STATUS"] for r in rows} >= {
        "pre_fid",
        "sanctioned",
        "under_construction",
    }
    assert all(r["STAGE_EVIDENCE"] and r["VERIFIED"] in {"true", "false"} for r in rows)
    located = [r for r in rows if r["LATITUDE"]]
    assert all(r["RECORD_TYPE"] == "campus" for r in located)
    assert len(located) >= 0.8 * sum(r["RECORD_TYPE"] == "campus" for r in rows)


def test_map_and_stage_exports(tmp_path):
    export = runpy.run_path(str(ROOT / "scripts/cost/export_megaprojects.py"))
    export["export"](tmp_path)
    with (tmp_path / "data_center_map.csv").open(newline="", encoding="utf-8") as f:
        points = list(csv.DictReader(f))
    with (tmp_path / "data_center_stages.csv").open(newline="", encoding="utf-8") as f:
        stages = list(csv.DictReader(f))
    sites = [
        r for r in mp.load_data_center_campuses(ROOT) if r["RECORD_TYPE"] == "campus"
    ]
    assert len(points) == sum(bool(r["LATITUDE"]) for r in sites)
    mws = [float(p["PLANNED_CAPACITY_MW"] or 0) for p in points]
    assert mws == sorted(mws, reverse=True)
    assert [s["STATUS"] for s in stages] == list(export["STAGE_ORDER"])
    assert sum(int(s["CAMPUSES"]) for s in stages) == len(sites)
    for s in stages:
        rows = [r for r in sites if r["STATUS"] == s["STATUS"]]
        total = sum(
            float(r["PLANNED_CAPACITY_MW"]) for r in rows if r["PLANNED_CAPACITY_MW"]
        )
        assert float(s["PLANNED_CAPACITY_MW"]) == pytest.approx(round(total))


def test_stage_summary_counts_blank_capacity():
    summary = runpy.run_path(str(ROOT / "scripts/cost/export_megaprojects.py"))[
        "stage_summary"
    ]
    out = summary(
        [
            {"STATUS": "pre_fid", "PLANNED_CAPACITY_MW": "1000"},
            {"STATUS": "pre_fid", "PLANNED_CAPACITY_MW": ""},
            {"STATUS": "operating", "PLANNED_CAPACITY_MW": "250"},
        ]
    )
    by = {r["STATUS"]: r for r in out}
    assert by["pre_fid"] == {
        "STATUS": "pre_fid",
        "CAMPUSES": 2,
        "WITH_CAPACITY": 1,
        "PLANNED_CAPACITY_MW": "1000",
    }
    assert by["operating"]["PLANNED_CAPACITY_MW"] == "250"
    assert by["cancelled"]["CAMPUSES"] == 0


# --- other large energy and industry projects ------------------------------


def ei_row(**overrides):
    row = {c: "" for c in mp.ENERGY_INDUSTRY.input_columns}
    row.update(
        MEGAPROJECT_ID="demo_ei",
        MEGAPROJECT="Demo nuclear plant",
        KIND="nuclear_power",
        COUNTRY="Nowhere",
        OWNER="Demo Power",
        SIZE="1600",
        SIZE_UNIT="MW",
        APPROVAL_DATE="2010-03",
        APPROVAL_YEAR="2010",
        APPROVAL_EVENT="Final investment decision",
        STARTUP_PLANNED="2015",
        STARTUP_ACTUAL="2019-06",
        ANNOUNCED_COST_MM="8000",
        ANNOUNCED_COST_CURRENCY="EUR",
        ANNOUNCED_COST_MONEY_YEAR="2010",
        ANNOUNCED_COST_IS_ESTIMATE="true",
        LATEST_COST_MM="12000",
        LATEST_COST_CURRENCY="EUR",
        LATEST_COST_MONEY_YEAR="2020",
        LATEST_COST_IS_ESTIMATE="false",
        LATEST_COST_DATE="2021-02",
        LATEST_COST_IS_FINAL="true",
        COST_SCOPE="Overnight construction cost, whole plant",
        COST_SCOPE_CLASS="construction_only",
        FINANCING_COSTS="excluded",
        STATUS="operating",
    )
    row.update(overrides)
    row.update(mp.derive_energy_industry(row))
    return row


def ei_source(**overrides):
    src = {
        "MEGAPROJECT_ID": "demo_ei",
        "URL": "https://example.org/ei",
        "PUBLISHER": "Example",
        "PUBLISHED_DATE": "2021-02-01",
        "ACCESSED_DATE": "2026-12-29",
        "SUPPORTS": "ANNOUNCED_COST_MM;LATEST_COST_MM",
        "QUOTE": "",
        "ACCESS_RESULT": "opened",
    }
    src.update(overrides)
    return src


def test_energy_industry_derivations():
    row = ei_row()
    assert row["COST_PER_UNIT"] == "7500000"  # EUR 12,000 m / 1,600 MW
    assert row["COST_PER_UNIT_BASIS"] == "latest"
    assert (row["COST_GROWTH_PCT"], row["COST_GROWTH_BASIS"]) == (
        "50.0",
        "final_vs_approval",
    )
    assert (row["SCHEDULE_SLIP_MONTHS"], row["SLIP_PRECISION"]) == ("48", "year")
    unfinished = ei_row(
        STATUS="under_construction",
        STARTUP_ACTUAL="",
        STARTUP_EXPECTED="2030",
        LATEST_COST_IS_FINAL="false",
    )
    assert unfinished["COST_GROWTH_BASIS"] == "provisional"
    other = ei_row(LATEST_COST_CURRENCY="USD")
    assert other["COST_GROWTH_PCT"] == "" and other["COST_PER_UNIT_CURRENCY"] == "USD"


def test_energy_industry_validator_accepts_good_row():
    mp.validate(mp.ENERGY_INDUSTRY, [ei_row()], [ei_source()])


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"KIND": "solar"}, "bad KIND"),
        ({"SIZE_UNIT": "GW"}, "bad SIZE_UNIT"),
        ({"SIZE": ""}, "SIZE required"),
        ({"SIZE": "-5"}, "SIZE must be positive"),
        ({"APPROVAL_YEAR": "2011"}, "disagrees with APPROVAL_YEAR"),
        ({"APPROVAL_DATE": "1998", "APPROVAL_YEAR": "1998"}, "APPROVAL_YEAR must"),
        ({"STARTUP_ACTUAL": "", "STARTUP_EXPECTED": ""}, "start year is required"),
        ({"STARTUP_ACTUAL": "2009"}, "before approval"),
        (
            {
                "LATEST_COST_MM": "",
                "LATEST_COST_CURRENCY": "",
                "LATEST_COST_MONEY_YEAR": "",
                "LATEST_COST_IS_ESTIMATE": "",
            },
            "LATEST_COST_MM required",
        ),
        ({"ANNOUNCED_COST_MONEY_YEAR": ""}, "MONEY_YEAR"),
        ({"LATEST_COST_MONEY_YEAR": "1999"}, "reporting year since 2000"),
        ({"LATEST_COST_DATE": "2009"}, "LATEST_COST_DATE before approval"),
        ({"STATUS": "under_construction"}, "final cost requires an operating"),
        ({"STATUS": "pre_fid"}, "bad STATUS"),
        ({"COST_SCOPE_CLASS": "unknown"}, "COST_SCOPE_CLASS"),
        ({"FINANCING_COSTS": ""}, "FINANCING_COSTS required"),
        ({"COST_SCOPE": "Our 30% share of the plant cost"}, "partner share or a loan"),
        ({"COST_SCOPE": "Government loan guarantee"}, "partner share or a loan"),
        ({"COST_PER_UNIT": "1"}, "recomputed"),
    ],
)
def test_energy_industry_validator_rejects(overrides, message):
    row = ei_row()
    row.update(overrides)
    if "COST_PER_UNIT" not in overrides:
        row.update(mp.derive_energy_industry(row))
    with pytest.raises(ValueError, match=message):
        mp.validate(mp.ENERGY_INDUSTRY, [row], [ei_source()])


@pytest.mark.parametrize(
    "scope",
    [
        "Construction financing",
        "2019 construction financing",
        "Construction financing at FID",
        "Debt and equity financing",
        "Financing",
        "Construction financing, including financing costs",
    ],
)
@pytest.mark.parametrize(
    "spec, factory, evidence",
    [(mp.LNG, lng_row, source), (mp.ENERGY_INDUSTRY, ei_row, ei_source)],
)
def test_standalone_financing_is_not_project_cost(spec, factory, evidence, scope):
    row = factory(COST_SCOPE=scope, FINANCING_COSTS="included")
    with pytest.raises(ValueError, match="COST_SCOPE"):
        mp.validate(spec, [row], [evidence()])


def test_shetland_contribution_cannot_replace_whole_link_cost():
    spec = mp.ENERGY_INDUSTRY
    rows = mp.load_energy_industry_projects(ROOT)
    sources = mp.load_sources(spec, ROOT)
    row = next(r for r in rows if r[spec.key] == "shetland_hvdc_link")
    mp.validate(spec, rows, sources)
    assert (row["COST_PER_UNIT"], row["COST_GROWTH_PCT"]) == ("990617", "-7.4")

    # Ofgem, Appendix 2. Capacity support is 17.4% of GBP 594.37 million.
    row.update(
        LATEST_COST_MM="103.42",
        COST_SCOPE="SHEPD contribution (17.4% of the final value of the mainland link)",
    )
    row.update(mp.derive_energy_industry(row))
    assert (row["COST_PER_UNIT"], row["COST_GROWTH_PCT"]) == ("172367", "-83.9")
    with pytest.raises(ValueError, match="shetland_hvdc_link: COST_SCOPE"):
        mp.validate(spec, rows, sources)


def test_energy_industry_scope_allows_excluding_financing():
    row = ei_row(COST_SCOPE="Whole plant, excluding financing costs")
    mp.validate(mp.ENERGY_INDUSTRY, [row], [ei_source()])


def test_energy_industry_every_figure_has_a_field_level_source():
    supported: dict[str, set[str]] = {}
    for src in mp.load_sources(mp.ENERGY_INDUSTRY, ROOT):
        supported.setdefault(src["MEGAPROJECT_ID"], set()).update(
            src["SUPPORTS"].split(";")
        )
    fields = (
        "SIZE",
        "APPROVAL_DATE",
        "STARTUP_PLANNED",
        "STARTUP_ACTUAL",
        "STARTUP_EXPECTED",
        "ANNOUNCED_COST_MM",
        "LATEST_COST_MM",
    )
    for row in mp.load_energy_industry_projects(ROOT):
        for name in fields:
            if row[name]:
                assert name in supported[row["MEGAPROJECT_ID"]], (
                    row["MEGAPROJECT_ID"],
                    name,
                )


# --- second reader, round 2 (30 Dec 2026) -----------------------------------


@pytest.mark.parametrize(
    "scope",
    [
        "Phase 2 financing package",
        "Sponsor 30% share",
        "Project financing for the plant",
        "Partner's 30 percent interest",
        "Partner’s interest",
        "Partners' interest",
        "Sponsors’ portion",
        "Partners' 30% of the cost",
        "Project finance package",
        "Sponsor’s 30% of the cost",
        "Partner's portion only",
        "Shareholder contribution",
        "Loans for the project",
        "Equity interest of the owner",
        "Stake of the state utility",
        "Project cost net of the partner stake",
        "Total cost net of the 50% share of the partner",
        "Total cost without the partner's stake",
        "Cost excluding a partner share",
        "30% equity",
        "Operator 30% of cost",
        "Partner 17.4% of total project cost",
        "Operator 17.4% of the total project cost",
        "17.4 per cent of the final link value",
        "SHEPD contribution",
        "17.4 percent contribution",
    ],
)
def test_energy_industry_scope_refuses_shares_and_financing(scope):
    errors = mp._row_errors(mp.ENERGY_INDUSTRY, ei_row(COST_SCOPE=scope))
    assert any("partner share or a loan" in e for e in errors), (scope, errors)


@pytest.mark.parametrize(
    "project, plan, actual, slip, precision, evidence",
    [
        ("western_hvdc_link", "2015", "2019-11", "48", "year", "WHVDC"),
        ("olmeca_dos_bocas_refinery", "", "2024-08", "", "", "eventemi_1397041"),
        ("site_c", "2024", "2025-08", "12", "year", "site-c-full-operation"),
        ("fecamp_offshore_wind", "2023", "2024-05", "12", "year", "2024_Q2"),
        ("he_dreiht", "", "2025-11", "", "", "erste-windkraftanlage"),
        ("tarbela_4th_extension", "2017-05", "2018-10", "17", "month", "agp.gov.pk"),
    ],
)
def test_energy_schedule_uses_matching_milestones(
    project, plan, actual, slip, precision, evidence
):
    spec = mp.ENERGY_INDUSTRY
    row = next(r for r in mp.load_table(spec, ROOT) if r[spec.key] == project)
    assert (row["STARTUP_PLANNED"], row["STARTUP_ACTUAL"]) == (plan, actual)
    assert (row["SCHEDULE_SLIP_MONTHS"], row["SLIP_PRECISION"]) == (slip, precision)
    sources = [s for s in mp.load_sources(spec, ROOT) if s[spec.key] == project]
    assert any(
        evidence in s["URL"] and "STARTUP_ACTUAL" in s["SUPPORTS"].split(";")
        for s in sources
    )
    assert any("STARTUP_PLANNED" in s["SUPPORTS"].split(";") for s in sources) == bool(
        plan
    )


@pytest.mark.parametrize(
    "scope, flag",
    [
        ("Cost excluding the federal loan guarantee", "excluded"),
        ("Whole plant, excluding financing costs", "excluded"),
        ("100% of total project cost including financing costs", "included"),
        ("100.0 percent of project cost including financing and reserves", "included"),
        ("Whole plant, excluding the project finance package", "excluded"),
        ("Capital cost including interest during construction", "included"),
        ("Shared facilities and both trains", "excluded"),
    ],
)
def test_energy_industry_scope_allows_exclusions_and_plain_scope(scope, flag):
    row = ei_row(COST_SCOPE=scope, FINANCING_COSTS=flag)
    assert mp._row_errors(mp.ENERGY_INDUSTRY, row) == []


@pytest.mark.parametrize(
    "overrides, message",
    [
        (
            {
                "APPROVAL_DATE": "2012-12-17",
                "APPROVAL_YEAR": "2012",
                "LATEST_COST_DATE": "2012-12-16",
            },
            "LATEST_COST_DATE before approval",
        ),
        ({"LATEST_COST_DATE": "2010-02"}, "LATEST_COST_DATE before approval"),
        ({"STARTUP_ACTUAL": "2999-01"}, "STARTUP_ACTUAL is in the future"),
        ({"STARTUP_ACTUAL": "2999"}, "STARTUP_ACTUAL is in the future"),
        ({"LATEST_COST_DATE": "2999-01-01"}, "LATEST_COST_DATE is in the future"),
    ],
)
def test_energy_industry_refuses_impossible_chronology(overrides, message):
    row = ei_row(**overrides)
    assert any(message in e for e in mp._row_errors(mp.ENERGY_INDUSTRY, row))


def test_energy_industry_same_month_cost_date_and_past_start_pass():
    row = ei_row(APPROVAL_DATE="2010-03-15", LATEST_COST_DATE="2010-03")
    assert mp._row_errors(mp.ENERGY_INDUSTRY, row) == []


def test_lng_refuses_a_future_actual_start():
    row = lng_row(STARTUP_ACTUAL="2999-01", STATUS="operating")
    row.update(mp.derive_lng(row))
    assert any("is in the future" in e for e in mp._row_errors(mp.LNG, row))


def test_capex_for_another_capacity_gives_no_cost_per_mw():
    row = {"ANNOUNCED_CAPEX_MM": "3000", "PLANNED_CAPACITY_MW": "200"}
    assert mp.derive_data_center(row)["COST_PER_MW_MM"] == "15.00"
    for flag, expected in (("false", ""), ("true", "15.00"), ("", "15.00")):
        row["CAPEX_COVERS_CAPACITY"] = flag
        assert mp.derive_data_center(row)["COST_PER_MW_MM"] == expected, flag


@pytest.mark.parametrize(
    "overrides",
    [
        {"CAPEX_COVERS_CAPACITY": "no"},
        {"CAPEX_COVERS_CAPACITY": "True"},
        {
            "CAPEX_COVERS_CAPACITY": "false",
            "PLANNED_CAPACITY_MW": "",
            "CAPACITY_BASIS": "",
        },
    ],
)
def test_capex_covers_capacity_domain(overrides):
    row = dc_row(
        ANNOUNCED_CAPEX_MM="1000",
        CAPEX_CURRENCY="USD",
        CAPEX_MONEY_YEAR="2025",
        CAPEX_IS_ESTIMATE="true",
    )
    row.update(overrides)
    errors = mp._row_errors(mp.DATA_CENTERS, row)
    assert any("CAPEX_COVERS_CAPACITY" in e for e in errors), errors
    with pytest.raises(ValueError, match="CAPEX_COVERS_CAPACITY"):
        mp.derive_data_center(row)


@pytest.mark.parametrize(
    "campus, rate",
    [
        ("delta_forge_1", "12.00"),
        ("delta_forge_2", "15.65"),
        ("nebius_schuylkill_pa", "10.83"),
        ("project_sail_coweta_ga", "18.89"),
    ],
)
def test_campus_rates_disclose_assumed_capacity_matches(campus, rate):
    rows = {r["CAMPUS_ID"]: r for r in mp.load_data_center_campuses(ROOT)}
    row = rows[campus]
    assert row["COST_PER_MW_MM"] == rate
    assert row["CAPEX_COVERS_CAPACITY"] == ""
    assert "assumed" in row["CAPEX_SCOPE"].lower()


@pytest.mark.parametrize(
    "project",
    [
        "coastal_virginia_offshore_wind",
        "keeyask",
        "hinkley_point_c",
        "talara_refinery_modernisation",
        "shetland_hvdc_link",
    ],
)
def test_financing_treatment_requires_evidence_for_both_costs(project):
    rows = {r["MEGAPROJECT_ID"]: r for r in mp.load_energy_industry_projects(ROOT)}
    assert rows[project]["FINANCING_COSTS"] == "not_stated"


def test_tomakomai_server_cost_has_field_level_evidence():
    rows = {r["CAMPUS_ID"]: r for r in mp.load_data_center_campuses(ROOT)}
    site = rows["softbank_tomakomai"]
    assert site["CAPEX_INCLUDES_IT"] == "true"
    assert site["PLANNED_CAPACITY_MW"] == "300"
    assert "FY2026" in site["CAPEX_SCOPE"]
    assert any(
        s["CAMPUS_ID"] == site["CAMPUS_ID"]
        and "CAPEX_INCLUDES_IT" in s["SUPPORTS"].split(";")
        and "サーバー" in s["QUOTE"]
        and s["ACCESS_RESULT"] == "opened"
        for s in mp.load_sources(mp.DATA_CENTERS, ROOT)
    )


def test_cheyenne_partner_exit_did_not_pause_the_project():
    rows = {r["CAMPUS_ID"]: r for r in mp.load_data_center_campuses(ROOT)}
    site = rows["crusoe_tallgrass_cheyenne"]
    assert "separate" not in site["CAPEX_SCOPE"]
    assert site["STATUS"] == "pre_fid"
    assert any(
        s["CAMPUS_ID"] == site["CAMPUS_ID"]
        and s["PUBLISHER"] == "Cowboy State Daily"
        and "NOTES" in s["SUPPORTS"].split(";")
        and s["ACCESS_RESULT"] == "opened"
        for s in mp.load_sources(mp.DATA_CENTERS, ROOT)
    )


def test_round_2_rows():
    """Values re-derived by hand from the cited sources (30 Dec 2026)."""
    dc = {r["CAMPUS_ID"]: r for r in mp.load_data_center_campuses(ROOT)}
    for rid in ("polaris_forge_2", "crusoe_tallgrass_cheyenne", "softbank_tomakomai"):
        assert dc[rid]["CAPEX_COVERS_CAPACITY"] == "false", rid
        assert dc[rid]["ANNOUNCED_CAPEX_MM"] and not dc[rid]["COST_PER_MW_MM"], rid
    assert dc["polaris_forge_2"]["IT_MW"] == "200"
    ei = {r["MEGAPROJECT_ID"]: r for r in mp.load_energy_industry_projects(ROOT)}
    cvow = ei["coastal_virginia_offshore_wind"]
    assert (cvow["STATUS"], cvow["STARTUP_ACTUAL"]) == (
        "partially_operating",
        "2026-03",
    )
    # Q3 Form 10-Q, Note 10. 11,700e6 / 2,600 MW and (11,700 / 9,800 - 1) * 100.
    assert cvow["LATEST_COST_MM"] == "11700"
    assert (cvow["COST_PER_UNIT"], cvow["COST_GROWTH_PCT"]) == ("4500000", "19.4")
    assert any(
        source["MEGAPROJECT_ID"] == cvow["MEGAPROJECT_ID"]
        and source["URL"].endswith("/000119312526440697/d-20260930.htm")
        and {"LATEST_COST_MM", "FINANCING_COSTS"} <= set(source["SUPPORTS"].split(";"))
        for source in mp.load_sources(mp.ENERGY_INDUSTRY, ROOT)
    )
    assert cvow["SCHEDULE_SLIP_MONTHS"] == ""  # planned date is completion
    # 2017-07 -> 2020-09 = 38; 2016 -> 2016 = 0; 2023 -> 2025 = 24 (year)
    assert ei["muskrat_falls"]["SCHEDULE_SLIP_MONTHS"] == "38"
    assert ei["cf_donaldsonville_port_neal_expansion"]["SCHEDULE_SLIP_MONTHS"] == "0"
    assert ei["neart_na_gaoithe"]["SCHEDULE_SLIP_MONTHS"] == "24"
    assert ei["celtic_interconnector"]["STARTUP_EXPECTED"] == "2028"
    lng = {r["LNG_PROJECT_ID"]: r for r in mp.load_lng_export_terminals(ROOT)}
    assert lng["peru_lng"]["COST_GROWTH_PCT"] == ""
    assert "pipeline" in lng["peru_lng"]["COST_SCOPE"]
    cal = lng["calcasieu_pass"]
    assert (cal["ANNOUNCED_COST_MM"], cal["LATEST_COST_MM"]) == ("", "10000")
    assert cal["COST_PER_TPA_BASIS"] == "latest" and not cal["FIGURE_1_ORDER"]
    cc3 = mp.figure_1_point(lng["corpus_christi_stage3"])
    assert cc3["FID_MIN_USD_PER_TPA"] == "548"  # 5,484 / 10
    orders = sorted(
        int(r["FIGURE_1_ORDER"]) for r in lng.values() if r["FIGURE_1_ORDER"]
    )
    assert orders == list(range(1, 19))


# Accepted input domain of the changed row functions: a mapping of column name
# to ``str`` as the CSV reader gives it. Any other value type is refused by an
# exception, and malformed text by an error or ValueError.
NOT_TEXT = [
    None,
    True,
    np.bool_(True),
    float("nan"),
    np.int32(5),
    np.timedelta64(5, "D"),
    1 + 2j,
    datetime.datetime(2020, 1, 1),
    datetime.timedelta(days=1),
    np.ma.masked,
]


@pytest.mark.parametrize("value", NOT_TEXT + [np.datetime64("2026-01-01")], ids=repr)
def test_lng_financing_requires_text_inputs(value):
    row = lng_row()
    rid = row[mp.LNG.key]
    with pytest.raises(TypeError):
        mp._lng_financing_errors(value, rid, row)
    with pytest.raises(TypeError):
        mp._lng_financing_errors([], value, row)
    with pytest.raises(TypeError):
        mp._lng_financing_errors([], rid, value)
    for column in (
        mp.LNG.key,
        "COST_SCOPE",
        "FINANCING_COSTS",
        "ANNOUNCED_COST_MM",
        "LATEST_COST_MM",
    ):
        with pytest.raises(TypeError):
            mp._lng_financing_errors([], rid, {**row, column: value})


@pytest.mark.parametrize("scope", ["NaN", "None", "???", "123", "n/a"])
def test_lng_refuses_invalid_scope_text(scope):
    with pytest.raises(ValueError, match="COST_SCOPE"):
        mp.validate(mp.LNG, [lng_row(COST_SCOPE=scope)], [source()])


def test_lng_financing_checks_identity_and_amounts():
    row = lng_row()
    with pytest.raises(ValueError, match="project ID"):
        mp._lng_financing_errors([], "other", row)
    errors = []
    mp._lng_financing_errors(errors, "demo", dict(row, LATEST_COST_MM="nan"))
    assert any("LATEST_COST_MM" in error for error in errors)


@pytest.mark.parametrize(
    "spec, factory", [(mp.LNG, lng_row), (mp.ENERGY_INDUSTRY, ei_row)]
)
def test_row_errors_reports_blank_project_id(spec, factory):
    row = factory(**{spec.key: ""})
    assert any(spec.key in error for error in mp._row_errors(spec, row))


def test_lng_missing_scope_column():
    rows = mp.load_lng_export_terminals(ROOT)
    for row in rows:
        del row["COST_SCOPE"]
    with pytest.raises(ValueError, match="COST_SCOPE"):
        mp.validate(mp.LNG, rows, mp.load_sources(mp.LNG, ROOT))


@pytest.mark.parametrize("value", NOT_TEXT, ids=repr)
@pytest.mark.parametrize(
    "column", ["SIZE", "LATEST_COST_DATE", "STARTUP_ACTUAL", "COST_SCOPE"]
)
def test_energy_industry_refuses_non_text(column, value):
    row = ei_row()
    row[column] = value
    with pytest.raises((AttributeError, TypeError)):
        mp._row_errors(mp.ENERGY_INDUSTRY, row)


@pytest.mark.parametrize("value", NOT_TEXT, ids=repr)
def test_data_center_flag_refuses_non_text(value):
    row = dc_row()
    row["CAPEX_COVERS_CAPACITY"] = value
    with pytest.raises((AttributeError, TypeError)):
        mp._row_errors(mp.DATA_CENTERS, row)


@pytest.mark.parametrize("value", NOT_TEXT, ids=repr)
def test_campus_derivation_requires_text_for_each_input(value):
    row = dict(
        CAPEX_COVERS_CAPACITY="true",
        ANNOUNCED_CAPEX_MM="3000",
        PLANNED_CAPACITY_MW="200",
        CAPACITY_BASIS="IT",
    )
    for column in row:
        with pytest.raises(TypeError, match=column):
            mp.derive_data_center({**row, column: value})


@pytest.mark.parametrize(
    "column, text",
    [
        ("CAPEX_COVERS_CAPACITY", "nan"),
        ("CAPACITY_BASIS", "unknown"),
        ("ANNOUNCED_CAPEX_MM", "nan"),
        ("ANNOUNCED_CAPEX_MM", "1_000"),
        ("ANNOUNCED_CAPEX_MM", "0"),
        ("PLANNED_CAPACITY_MW", "inf"),
        ("PLANNED_CAPACITY_MW", "2j"),
        ("PLANNED_CAPACITY_MW", "0"),
        ("PLANNED_CAPACITY_MW", "20001"),
    ],
)
def test_campus_derivation_refuses_malformed_text(column, text):
    row = dc_row(ANNOUNCED_CAPEX_MM="1000")
    row[column] = text
    with pytest.raises(ValueError, match=column):
        mp.derive_data_center(row)


def test_missing_scope_column_is_identified():
    row = ei_row()
    del row["COST_SCOPE"]
    assert any("COST_SCOPE" in e for e in mp._row_errors(mp.ENERGY_INDUSTRY, row))


@pytest.mark.parametrize("value", NOT_TEXT, ids=repr)
def test_energy_scope_check_requires_csv_inputs(value):
    row = ei_row()
    rid = row["MEGAPROJECT_ID"]
    with pytest.raises(TypeError):
        mp._energy_industry_errors([], value, row)
    with pytest.raises(TypeError):
        mp._energy_industry_errors(value, rid, row)
    with pytest.raises(TypeError):
        mp._energy_industry_errors([], rid, dict(row, COST_SCOPE=value))


@pytest.mark.parametrize("scope", ["NaN", "None", "???", "123", "n/a"])
def test_energy_industry_refuses_invalid_scope_text(scope):
    row = ei_row(COST_SCOPE=scope)
    assert any("COST_SCOPE" in e for e in mp._row_errors(mp.ENERGY_INDUSTRY, row))


@pytest.mark.parametrize(
    "column, text",
    [
        ("SIZE", "nan"),
        ("SIZE", "inf"),
        ("SIZE", "True"),
        ("SIZE", "1+2j"),
        ("LATEST_COST_DATE", "nan"),
        ("LATEST_COST_DATE", "2021-13"),
        ("STARTUP_ACTUAL", "None"),
        ("STARTUP_ACTUAL", "2020-00"),
        ("LATEST_COST_MM", "nan"),
        ("LATEST_COST_MM", "abc"),
    ],
)
def test_energy_industry_refuses_malformed_text(column, text):
    row = ei_row()
    row[column] = text
    try:
        row.update(mp.derive_energy_industry(row))
    except ValueError:
        return
    try:
        assert mp._row_errors(mp.ENERGY_INDUSTRY, row)
    except ValueError:
        pass


@pytest.mark.parametrize(
    "scope",
    [
        "Cost excluding financing for sponsor 30% share",
        "Sponsor 30%interest excluding financing costs",
        "Construction financing-package",
        "Financing   package excluding fees",
    ],
)
def test_energy_scope_cannot_hide_financing_or_shares(scope):
    with pytest.raises(ValueError, match="COST_SCOPE"):
        mp.validate(mp.ENERGY_INDUSTRY, [ei_row(COST_SCOPE=scope)], [ei_source()])


@pytest.mark.parametrize("value", NOT_TEXT + [np.datetime64("2026-01-01")], ids=repr)
def test_validate_requires_csv_text_for_project_and_source(value):
    for field in ("SIZE", "COST_SCOPE", "LATEST_COST_DATE", "STARTUP_ACTUAL"):
        row = ei_row()
        row[field] = value
        with pytest.raises(ValueError, match=field):
            mp.validate(mp.ENERGY_INDUSTRY, [row], [ei_source()])
    with pytest.raises(ValueError, match="QUOTE"):
        mp.validate(mp.ENERGY_INDUSTRY, [ei_row()], [ei_source(QUOTE=value)])


def test_validate_missing_size_column():
    rows = [ei_row(), ei_row(MEGAPROJECT_ID="second")]
    for row in rows:
        del row["SIZE"]
    with pytest.raises(ValueError, match="SIZE"):
        mp.validate(
            mp.ENERGY_INDUSTRY, rows, [ei_source(), ei_source(MEGAPROJECT_ID="second")]
        )


@pytest.mark.parametrize(
    "column, value",
    [
        ("SIZE", "1_600"),
        ("LATEST_COST_MM", "12_000"),
        ("STARTUP_ACTUAL", "2019-０６"),
        ("ANNOUNCED_COST_MONEY_YEAR", "02010"),
    ],
)
def test_validate_refuses_malformed_numeric_text(column, value):
    row = ei_row()
    row[column] = value
    with pytest.raises(ValueError, match=column):
        mp.validate(mp.ENERGY_INDUSTRY, [row], [ei_source()])


# --- second reader, round 5 (30 Dec 2026) -----------------------------------


def _table(spec, project):
    rows = mp.load_table(spec, ROOT)
    sources = mp.load_sources(spec, ROOT)
    row = next(r for r in rows if r[spec.key] == project)
    mp.validate(spec, rows, sources)
    return rows, sources, row


@pytest.mark.parametrize(
    "amount, scope, growth",
    [
        # Sempra Q1 2023 results, page 5: USD 13 bn capex, 6.8 bn debt, 6.2 bn equity.
        ("6800", "non-recourse project-level debt", "91.2"),
        ("6200", "project-level equity", "109.7"),
    ],
)
def test_lng_refuses_standalone_debt_or_equity_as_cost(amount, scope, growth):
    rows, sources, row = _table(mp.LNG, "port_arthur_lng_p1")
    row.update(ANNOUNCED_COST_MM=amount, COST_SCOPE=scope)
    row.update(mp.derive_lng(row))
    assert row["COST_GROWTH_PCT"] == growth
    with pytest.raises(ValueError, match="port_arthur_lng_p1: COST_SCOPE"):
        mp.validate(mp.LNG, rows, sources)


@pytest.mark.parametrize("scope", ["Non-recourse debt", "Project-level equity"])
def test_energy_refuses_standalone_debt_or_equity_as_cost(scope):
    rows, sources, row = _table(mp.ENERGY_INDUSTRY, "neom_green_hydrogen")
    # NEOM: USD 6.1 bn financing within USD 8.4 bn investment.
    row.update(ANNOUNCED_COST_MM="6100", COST_SCOPE=scope)
    row.update(mp.derive_energy_industry(row))
    assert row["COST_GROWTH_PCT"] == "48.3"  # (9046 / 6100 - 1) x 100
    with pytest.raises(ValueError, match="neom_green_hydrogen: COST_SCOPE"):
        mp.validate(mp.ENERGY_INDUSTRY, rows, sources)


@pytest.mark.parametrize(
    "scope",
    [
        "SHEPD portion of project cost (17.4%)",
        "SHEPD 17.4% portion",
        "SHEPD 17.4 pct of total project cost",
        "17.4 pct. of project cost",
        "17.4PCT of total project cost",
        "Owner portion",
        "17,4% of the link",
        ".5% of total cost",
        "Phase cost, 99.9 per cent",
    ],
)
def test_energy_refuses_fractional_portion_as_whole_project(scope):
    rows, sources, row = _table(mp.ENERGY_INDUSTRY, "shetland_hvdc_link")
    row["COST_SCOPE"] = "100 pct. of total project cost"
    mp.validate(mp.ENERGY_INDUSTRY, rows, sources)
    row.update(LATEST_COST_MM="103.42", COST_SCOPE=scope)
    row.update(mp.derive_energy_industry(row))
    assert (row["COST_PER_UNIT"], row["COST_GROWTH_PCT"]) == ("172367", "-83.9")
    with pytest.raises(ValueError, match="shetland_hvdc_link: COST_SCOPE"):
        mp.validate(mp.ENERGY_INDUSTRY, rows, sources)


@pytest.mark.parametrize(
    "spec, row_factory, scope",
    [
        (mp.ENERGY_INDUSTRY, "ei", "Whole plant including debt service reserve"),
        (mp.ENERGY_INDUSTRY, "ei", "100.0% of the project cost"),
        (mp.LNG, "lng", "Total project cost including financing costs"),
    ],
)
def test_whole_project_totals_with_financing_terms_still_pass(spec, row_factory, scope):
    if row_factory == "ei":
        assert mp._row_errors(spec, ei_row(COST_SCOPE=scope)) == []
    else:
        row = lng_row(COST_SCOPE=scope, FINANCING_COSTS="included")
        row.update(mp.derive_lng(row))
        assert not [e for e in mp._row_errors(spec, row) if "COST_SCOPE" in e]


@pytest.mark.parametrize(
    "project, field, value, evidence",
    [
        # NHPC Q2 FY27 call, 5 Nov 2026, p3: last unit by June 2027.
        ("subansiri_lower", "STARTUP_EXPECTED", "2027-06", "17945705960.pdf"),
        # Equinor, 14 Nov 2022: first turbine produced power on 13 November.
        ("hywind_tampen", "STARTUP_ACTUAL", "2022-11", "first-power-from-hywind"),
    ],
)
def test_energy_milestones_use_latest_specific_source(project, field, value, evidence):
    spec = mp.ENERGY_INDUSTRY
    row = next(r for r in mp.load_table(spec, ROOT) if r[spec.key] == project)
    assert row[field] == value
    sources = [s for s in mp.load_sources(spec, ROOT) if s[spec.key] == project]
    backing = [s["URL"] for s in sources if field in s["SUPPORTS"].split(";")]
    assert backing and all(evidence in url for url in backing), backing
    assert "Q3 2022" not in row["NOTES"] and "December 2026" not in row["NOTES"]


@pytest.mark.parametrize(
    "spec, project",
    [(mp.ENERGY_INDUSTRY, "bujagali_hydropower"), (mp.LNG, "port_arthur_lng_p1")],
)
@pytest.mark.parametrize("scope", ["Debt service reserve only", "Debt service reserve"])
def test_reserve_alone_is_not_project_cost(spec, project, scope):
    rows, sources, row = _table(spec, project)
    row["COST_SCOPE"] = "Total project cost including debt service reserve"
    mp.validate(spec, rows, sources)
    row.update(LATEST_COST_MM="46.003", COST_SCOPE=scope)
    row.update(mp.DERIVE[spec.name](row))
    with pytest.raises(ValueError, match=f"{project}: COST_SCOPE"):
        mp.validate(spec, rows, sources)


def test_darlington_cost_reflects_reported_underrun():
    _, sources, row = _table(mp.ENERGY_INDUSTRY, "darlington_refurbishment")
    assert row["LATEST_COST_MM"] == "12650"  # CAD 12,800 million less 150 million
    assert row["LATEST_COST_IS_ESTIMATE"] == "true"
    assert row["LATEST_COST_IS_FINAL"] == "false"
    assert row["COST_PER_UNIT"] == "3614286"
    assert row["COST_GROWTH_PCT"] == "-1.2"
    assert any(
        "opg.com" in s["URL"]
        and s["PUBLISHED_DATE"] == row["LATEST_COST_DATE"]
        and "LATEST_COST_MM" in s["SUPPORTS"]
        for s in sources
        if s["MEGAPROJECT_ID"] == row["MEGAPROJECT_ID"]
    )


def test_punatsangchhu_generation_cost_includes_interest():
    _, sources, row = _table(mp.ENERGY_INDUSTRY, "punatsangchhu_ii")
    # BTN millions of hard cost (90,475.85) plus construction interest (43,500.75).
    assert row["LATEST_COST_MM"] == "133976.60"
    assert row["LATEST_COST_CURRENCY"] == row["COST_PER_UNIT_CURRENCY"] == "BTN"
    assert row["LATEST_COST_IS_FINAL"] == "true"
    assert row["LATEST_COST_MONEY_YEAR"] == "2026"
    assert row["COST_PER_UNIT"] == "131349608"
    assert row["ANNOUNCED_COST_CURRENCY"] == "INR"
    assert row["COST_GROWTH_PCT"] == row["COST_GROWTH_BASIS"] == ""
    assert "March 2015" in row["NOTES"]
    assert "transmission" in row["COST_SCOPE"]
    assert "interest during construction" in row["COST_SCOPE"]
    assert any(
        "PHPA-II-Domestic-Tariff-Proposal.pdf" in s["URL"]
        and "LATEST_COST_MM" in s["SUPPORTS"]
        for s in sources
        if s["MEGAPROJECT_ID"] == row["MEGAPROJECT_ID"]
    )


@pytest.mark.parametrize(
    "spec, project, field, amount",
    [
        (mp.ENERGY_INDUSTRY, "punatsangchhu_ii", "LATEST_COST_MM", "43500.75"),
        (mp.LNG, "rio_grande_lng_p1", "ANNOUNCED_COST_MM", "3100"),
        (mp.LNG, "rio_grande_lng_p1", "LATEST_COST_MM", "3100"),
    ],
)
@pytest.mark.parametrize(
    "scope",
    [
        "Interest during construction only",
        "Project financing costs only",
        "Interest during construction and other financing costs",
        "Construction-interest",
        "Capitalised interest",
        "IDC only",
        "Total financing costs",
        "Fees including financing costs",
        "Total project cost excluding financing costs; construction interest only",
    ],
)
def test_financing_component_cannot_replace_project_total(
    spec, project, field, amount, scope
):
    rows, sources, row = _table(spec, project)
    row.update({field: amount}, COST_SCOPE=scope, FINANCING_COSTS="included")
    row.update(mp.DERIVE[spec.name](row))
    with pytest.raises(ValueError, match=f"{project}: COST_SCOPE"):
        mp.validate(spec, rows, sources)


@pytest.mark.parametrize(
    "spec, project",
    [(mp.ENERGY_INDUSTRY, "punatsangchhu_ii"), (mp.LNG, "rio_grande_lng_p1")],
)
def test_explicit_total_can_include_or_exclude_construction_interest(spec, project):
    rows, sources, row = _table(spec, project)
    row.update(
        COST_SCOPE="Total project cost including interest during construction "
        "and other financing costs",
        FINANCING_COSTS="included",
    )
    mp.validate(spec, rows, sources)
    row.update(
        COST_SCOPE="Project total excluding financing costs", FINANCING_COSTS="excluded"
    )
    mp.validate(spec, rows, sources)


@pytest.mark.parametrize(
    "project, amount, published, year, estimate, final, rate, growth, basis, evidence",
    [
        (
            "keeyask",
            "8200",
            "2024-10-18",
            "2024",
            "true",
            "false",
            "11798561",
            "26.2",
            "provisional",
            "d832818dex991.htm",
        ),
        (
            "western_alberta_transmission_line",
            "1667.8",
            "2018-10-15",
            "2015",
            "false",
            "true",
            "1667800",
            "11.2",
            "final_vs_approval",
            "P-00528.pdf",
        ),
    ],
)
def test_canadian_costs_use_revised_forecast_or_final_account(
    project, amount, published, year, estimate, final, rate, growth, basis, evidence
):
    _, sources, row = _table(mp.ENERGY_INDUSTRY, project)
    assert row["LATEST_COST_MM"] == amount
    assert row["LATEST_COST_DATE"] == published
    assert row["LATEST_COST_MONEY_YEAR"] == year
    assert row["LATEST_COST_IS_ESTIMATE"] == estimate
    assert row["LATEST_COST_IS_FINAL"] == final
    assert row["COST_PER_UNIT"] == rate
    assert (row["COST_GROWTH_PCT"], row["COST_GROWTH_BASIS"]) == (growth, basis)
    supporting = [
        s
        for s in sources
        if s["MEGAPROJECT_ID"] == project
        and "LATEST_COST_MM" in s["SUPPORTS"].split(";")
    ]
    assert any(
        evidence in s["URL"] and s["PUBLISHED_DATE"] == published for s in supporting
    )
    assert all(
        s["PUBLISHED_DATE"] >= year and s["ACCESS_RESULT"] == "opened"
        for s in supporting
    )


@pytest.mark.parametrize(
    "project, amount, component",
    [
        ("maritime_link", "208.8", "AFUDC"),
        (
            "maritime_link",
            "208.8",
            "Allowance for Funds Used During Construction (AFUDC)",
        ),
        ("maritime_link", "208.8", "Allowance for funds used during construction"),
        ("boundary_dam_3_ccs", "240", "Federal grant"),
    ],
)
def test_energy_funding_component_is_not_a_project_total(project, amount, component):
    spec = mp.ENERGY_INDUSTRY
    rows, sources, row = _table(spec, project)
    original_flag = row["FINANCING_COSTS"]
    for verb in ("including", "excluding"):
        row.update(
            COST_SCOPE=f"Total project cost {verb} {component}",
            FINANCING_COSTS="not_stated",
        )
        mp.validate(spec, rows, sources)

    row.update(LATEST_COST_MM=amount, FINANCING_COSTS=original_flag)
    row.update(mp.derive_energy_industry(row))
    for scope in (
        component,
        f"{component} only",
        f"Project cost excluding AFUDC; {component} only",
    ):
        row["COST_SCOPE"] = scope
        with pytest.raises(ValueError, match=f"{project}: COST_SCOPE"):
            mp.validate(spec, rows, sources)


@pytest.mark.parametrize(
    "component",
    [
        "AFUDC",
        "a federal grant",
        "grants",
        "the allowance for funds used during construction (AFUDC)",
        "AFUDC and federal grants",
        "the federal grant and AFUDC",
    ],
)
def test_lng_funding_component_needs_a_total(component):
    for verb, flag in (("including", "included"), ("excluding", "excluded")):
        row = lng_row(
            COST_SCOPE=f"Capital cost {verb} {component}", FINANCING_COSTS=flag
        )
        mp.validate(mp.LNG, [row], [source()])
    row["COST_SCOPE"] = component
    with pytest.raises(ValueError, match="COST_SCOPE"):
        mp.validate(mp.LNG, [row], [source()])


@pytest.mark.parametrize(
    "spec, project, opposite",
    [
        (mp.LNG, "rio_grande_lng_p1", "excluded"),
        (mp.ENERGY_INDUSTRY, "muskrat_falls", "included"),
        (mp.ENERGY_INDUSTRY, "maritime_link", "included"),
        (mp.ENERGY_INDUSTRY, "point_lepreau_refurbishment", "excluded"),
    ],
)
def test_financing_flag_must_match_project_total(spec, project, opposite):
    rows, sources, row = _table(spec, project)
    row["FINANCING_COSTS"] = opposite
    with pytest.raises(ValueError, match=f"{project}: FINANCING_COSTS"):
        mp.validate(spec, rows, sources)


@pytest.mark.parametrize(
    "spec, project",
    [(mp.LNG, "rio_grande_lng_p1"), (mp.ENERGY_INDUSTRY, "muskrat_falls")],
)
def test_financing_flag_follows_the_financing_clause_only(spec, project):
    rows, sources, row = _table(spec, project)
    row.update(
        COST_SCOPE="Project total including a federal grant",
        FINANCING_COSTS="not_stated",
    )
    mp.validate(spec, rows, sources)
    row.update(
        COST_SCOPE="Project total including a federal grant. Capital cost EXCLUDES AFUDC",
        FINANCING_COSTS="excluded",
    )
    mp.validate(spec, rows, sources)
    row["FINANCING_COSTS"] = "not_stated"
    if spec is mp.ENERGY_INDUSTRY:
        mp.validate(spec, rows, sources)
    else:
        with pytest.raises(ValueError, match="FINANCING_COSTS"):
            mp.validate(spec, rows, sources)
    row["FINANCING_COSTS"] = "included"
    with pytest.raises(ValueError, match="FINANCING_COSTS"):
        mp.validate(spec, rows, sources)
