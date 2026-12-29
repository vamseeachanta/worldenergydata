"""World projects table: one row per investment decision (#2954, step 1).

The table is generated from the curated register
(``sanctioned_projects.csv``) and the four regional staging lists. These tests
pin the rules the issue sets: phases stay apart, true duplicates are joined
and listed, published costs are kept and converted to USD with a public yearly
rate, no source row is lost and a blank stays blank.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from worldenergydata.cost import world_projects as wp
from worldenergydata.cost.sanctioned_register import TRANCHES, load_register

ROOT = Path(__file__).resolve().parents[3]
CURATED = ROOT / "data/modules/cost/curated"

# --- fixtures -----------------------------------------------------------------


@pytest.fixture(scope="module")
def built() -> wp.Tables:
    """One build of the real tables for every test in this module."""
    return wp.build(ROOT)


_FX_ROWS = [
    ("NOK", 2022, "9.6138", "UNITS_PER_USD"),
    ("AUD", 2017, "0.7671", "USD_PER_UNIT"),
]


def _fx() -> wp.FxRates:
    return wp.FxRates(
        {
            (cur, year): wp.FxRate(
                currency=cur,
                year=year,
                rate=rate,
                quote=quote,
                series_id="TEST",
                source_url="https://example.org/fx",
                accessed_date="2026-12-29",
            )
            for cur, year, rate, quote in _FX_ROWS
        }
    )


def _source(table: str, project: str, **kw) -> wp.Source:
    base = dict(
        table=table,
        project=project,
        operator="Op",
        region="R",
        country="Norway",
        fid_year=2022,
        source_url="https://example.org/" + project.replace(" ", "_"),
    )
    base.update(kw)
    return wp.Source(**base)


def _merge(sources, ledger=None):
    return wp.merge(sources, _fx(), ledger or {})


# --- phases kept apart -----------------------------------------------------------


def test_phases_of_one_field_stay_separate_projects():
    tables = _merge(
        [
            _source("register", "Liza Phase 1", country="Guyana", fid_year=2019),
            _source(
                "staging:americas", "Liza Phase 2", country="Guyana", fid_year=2019
            ),
            _source("staging:europe", "Troll Phase 3 (stage 1)", fid_year=2024),
            _source("staging:europe", "Troll Phase 3 (stage 2)", fid_year=2024),
            _source("staging:americas", "Mero 3", country="Brazil", fid_year=2021),
            _source("staging:americas", "Mero 4", country="Brazil", fid_year=2021),
        ]
    )
    assert len(tables.projects) == 6
    assert not [j for j in tables.joins if j["DECISION"] == "joined"]
    apart = {(j["KEPT"], j["OTHER"]) for j in tables.joins}
    assert ("register:Liza Phase 1", "staging:americas:Liza Phase 2") in apart


def test_real_phases_stay_apart(built):
    projects = {row["PROJECT"] for row in built.projects}
    others = " ; ".join(row["OTHER_NAMES"] for row in built.projects)
    for name in ("Liza Phase 1", "Liza Phase 2", "Mero 3", "Mero 4", "Baleine Phase 3"):
        assert name in projects
        assert name not in others


# --- true duplicates joined ----------------------------------------------------


def test_update_row_joins_the_register_row_and_fills_only_blanks():
    register = _source(
        "register",
        "Barossa",
        country="Australia",
        fid_year=2021,
        cost_published="3600",
        cost_currency="USD",
        cost_statement_year=2021,
        cost_scope="gross project cost at FID",
        values={"WATER_DEPTH_M": "", "WELL_COUNT": "6"},
    )
    update = _source(
        "staging:asia-pacific-caspian",
        "Barossa (cost update 2024)",
        country="Australia",
        fid_year=2021,
        cost_published="4600",
        cost_currency="USD",
        cost_statement_year=2024,
        cost_scope="gross 100%",
        values={"WATER_DEPTH_M": "250", "WELL_COUNT": "8"},
    )
    tables = _merge([register, update])
    assert len(tables.projects) == 1
    row = tables.projects[0]
    assert row["PROJECT"] == "Barossa"
    assert row["COST_PUBLISHED_MM"] == "3600"  # the register's FID cost wins
    assert row["WATER_DEPTH_M"] == "250"  # a blank is filled from the joined row
    assert row["WELL_COUNT"] == "6"  # a held value is never overwritten
    assert "WATER_DEPTH_M=staging:asia-pacific-caspian:Barossa" in row["FILLED_FROM"]
    (join,) = tables.joins
    assert join["DECISION"] == "joined"
    assert join["COST_CONFLICT"] == "yes"
    assert "4600 USD 2024" in join["OTHER_COST"]


def test_real_duplicates_joined_are_exactly_the_update_rows(built):
    joined = {(j["KEPT"], j["OTHER"]) for j in built.joins if j["DECISION"] == "joined"}
    assert joined == {
        ("register:Barossa", "staging:asia-pacific-caspian:Barossa (cost update 2024)"),
        (
            "register:Scarborough (incl. Pluto Train 2)",
            "staging:asia-pacific-caspian:Scarborough Energy Project incl. Pluto Train 2 (cost update 2024)",
        ),
        (
            "register:Mozambique LNG (Area 1)",
            "staging:africa-middle-east:Mozambique LNG (Area 1) (cost update 2025)",
        ),
        (
            "register:Bonga North",
            "staging:africa-middle-east:Bonga North (curated evidence update)",
        ),
        (
            "register:Balder X / Balder Future",
            "staging:europe:Balder Future (Balder X) - original PDO estimate [UPDATE to existing row]",
        ),
        (
            "register:Sangomar Phase 1",
            "staging:africa-middle-east:Sangomar Phase 1 (cost update 2024)",
        ),
    }


def test_unknown_decision_year_is_never_joined():
    tables = _merge(
        [
            _source("staging:europe", "Dvalin", fid_year=None),
            _source("staging:africa-middle-east", "Dvalin", fid_year=None),
        ]
    )
    assert len(tables.projects) == 2
    assert tables.joins[0]["DECISION"] == "kept_apart"
    assert "decision year" in tables.joins[0]["REASON"]


# --- currency conversion -------------------------------------------------------


def test_published_cost_is_kept_and_converted_with_the_yearly_rate():
    tables = _merge(
        [
            _source(
                "staging:europe",
                "Berling",
                cost_published="9100",
                cost_currency="NOK",
                cost_statement_year=2022,
                cost_scope="gross, full field PDO",
            ),
            _source(
                "staging:asia-pacific-caspian",
                "Sole",
                country="Australia",
                fid_year=2017,
                cost_published="355",
                cost_currency="AUD",
                cost_statement_year=2017,
                cost_scope="gross 100%",
            ),
            _source(
                "register",
                "Whale",
                country="USA",
                fid_year=2021,
                cost_published="7100",
                cost_currency="USD",
                cost_statement_year=2021,
            ),
        ]
    )
    rows = {row["PROJECT"]: row for row in tables.projects}
    nok = rows["Berling"]
    assert (nok["COST_PUBLISHED_MM"], nok["COST_CURRENCY"]) == ("9100", "NOK")
    assert nok["COST_STATEMENT_YEAR"] == "2022"
    assert float(nok["COST_USD_MM"]) == pytest.approx(9100 / 9.6138, rel=1e-9)
    assert nok["COST_USD_METHOD"] == "fx_annual_average"
    assert nok["FX_SOURCE_URL"] == "https://example.org/fx"
    assert nok["FX_ACCESSED_DATE"] == "2026-12-29"
    assert float(rows["Sole"]["COST_USD_MM"]) == pytest.approx(355 * 0.7671)
    usd = rows["Whale"]
    assert usd["COST_USD_MM"] == "7100"
    assert usd["COST_USD_METHOD"] == "published_usd"
    assert usd["FX_USD_PER_UNIT"] == ""


def test_missing_rate_leaves_usd_blank_with_a_reason():
    tables = _merge(
        [
            _source(
                "staging:europe",
                "TWIN",
                fid_year=2026,
                cost_published="4000",
                cost_currency="NOK",
                cost_statement_year=2026,
            )
        ]
    )
    row = tables.projects[0]
    assert row["COST_USD_MM"] == ""
    assert "no annual NOK rate for 2026" in row["COST_USD_NOTE"]


def test_real_fx_table_matches_publisher_direction():
    fx = wp.FxRates.from_csv(CURATED / "fx_annual_rates.csv")
    assert fx.usd_per_unit("NOK", 2022)[0] == pytest.approx(1 / 9.6138)
    assert fx.usd_per_unit("GBP", 2021)[0] == pytest.approx(1.3764)
    assert fx.usd_per_unit("USD", 2022) is None


# --- scope: gross/net and LNG plant ------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("gross 100% (Cooper 100%), upstream only", "gross"),
        ("net 50% BHP share", "net"),
        ("development budget at FID", ""),
        ("total cost $3.0bn gross, $1.1bn net to Noble", ""),
    ],
)
def test_gross_or_net_is_read_from_the_scope(text, expected):
    assert wp.gross_or_net(text) == expected


def test_lng_plant_marked_only_when_included():
    assert wp.includes_lng_plant(
        "INCLUDES onshore 2-train 13.1 mtpa liquefaction plant"
    )
    assert wp.includes_lng_plant(
        "gross 100% Scarborough + Pluto Train 2 + Train 1 mods"
    )
    assert not wp.includes_lng_plant(
        "EXCLUDES the separate US$600m Darwin LNG life-extension"
    )
    assert not wp.includes_lng_plant("upstream only; excludes the LNG plant")
    assert not wp.includes_lng_plant("gross, full field PDO")


def test_real_rows_never_mix_gross_and_net(built):
    for row in built.projects:
        assert row["COST_GROSS_NET"] in {"gross", "net", ""}
        if not row["COST_PUBLISHED_MM"]:
            assert row["COST_GROSS_NET"] == ""
            assert row["COST_INCLUDES_LNG_PLANT"] == ""


# --- no row lost, permanent ids ----------------------------------------------------


def test_no_source_row_is_lost(built):
    tables = built
    with (CURATED / "sanctioned_projects.csv").open(encoding="utf-8") as handle:
        register = [r["PROJECT"] for r in csv.DictReader(handle)]
    staging = load_register(ROOT, TRANCHES)
    keys = {f"register:{name}" for name in register} | {
        f"staging:{row.tranche}:{row.project}" for row in staging
    }
    assert len(keys) == len(register) + len(staging)
    mapped = [key for key in tables.ledger]
    assert keys <= set(mapped)  # old keys stay in the ledger so ids are never reused
    joined = sum(j["DECISION"] == "joined" for j in tables.joins)
    assert len(tables.projects) == len(keys) - joined
    ids = [row["PROJECT_ID"] for row in tables.projects]
    assert len(ids) == len(set(ids))


def test_ids_are_kept_across_rebuilds_and_new_rows_get_new_ids():
    first = _merge([_source("register", "A"), _source("register", "B")])
    ledger = dict(first.ledger)
    second = _merge(
        [_source("register", "Z"), _source("register", "B"), _source("register", "A")],
        ledger,
    )
    ids = {row["PROJECT"]: row["PROJECT_ID"] for row in second.projects}
    assert ids["A"] == ledger["register:A"]
    assert ids["B"] == ledger["register:B"]
    assert ids["Z"] not in ledger.values()


# --- blank stays blank -------------------------------------------------------------


def test_blank_stays_blank():
    tables = _merge([_source("staging:europe", "Empty", values={"WATER_DEPTH_M": ""})])
    row = tables.projects[0]
    for column in (
        "WATER_DEPTH_M",
        "COST_PUBLISHED_MM",
        "COST_CURRENCY",
        "COST_USD_MM",
        "COST_USD_MM_2026",
        "RECOVERABLE_RESOURCE_MMBOE",
    ):
        assert row[column] == "", column


def test_real_blank_sources_stay_blank(built):
    rows = {row["PROJECT"]: row for row in built.projects}
    clov = rows["CLOV Phase 2"]  # staging row: no cost, depth given as a range only
    assert clov["COST_PUBLISHED_MM"] == ""
    assert clov["COST_USD_MM"] == ""
    assert clov["WATER_DEPTH_M"] == ""


# --- current readers and the committed table ---------------------------------------------


def test_register_usd_2026_matches_the_existing_escalated_table(built):
    with (CURATED / "sanctioned_projects_2026.csv").open(encoding="utf-8") as handle:
        held = {
            r["PROJECT"]: r["CAPEX_USD_MM_2026"]
            for r in csv.DictReader(handle)
            if r["NOMINAL_COST_COLUMN"] == "SANCTIONED_CAPEX_USD_MM"
        }
    for row in built.projects:
        if row["SOURCE_TABLE"] == "register" and row["COST_SOURCE"].startswith(
            "register:"
        ):
            expected = held[row["PROJECT"]]
            if expected:
                assert float(row["COST_USD_MM_2026"]) == pytest.approx(float(expected))


def test_committed_tables_are_fresh():
    assert wp.main(["--root", str(ROOT), "--check"]) == 0


def test_document_coverage_table_matches_the_table(built):
    doc = (ROOT / "docs/modules/cost/WORLD_PROJECTS.md").read_text(encoding="utf-8")
    assert wp.coverage_markdown(built.projects) in doc
