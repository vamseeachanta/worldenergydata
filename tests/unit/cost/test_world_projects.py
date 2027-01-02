"""World project records and programme totals (#2954, step 1).

The table is generated from the curated register
(``sanctioned_projects.csv``) and the four regional staging lists. These tests
pin the rules the issue sets: phases stay apart, true duplicates are joined
and listed, published costs are kept and converted to USD with a public yearly
rate, no source row is lost and a blank stays blank.
"""

from __future__ import annotations

import csv
import shutil
import subprocess
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.cost import world_projects as wp
from worldenergydata.cost.sanctioned_register import TRANCHES, _row, load_register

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


def test_partner_share_and_negated_basis(built):
    pluto = next(r for r in built.projects if r["PROJECT_ID"] == "WP-00154")
    assert pluto["COST_GROSS_NET"] == "net"
    assert wp.gross_or_net("", "not a calculated gross cost") == ""
    assert wp.gross_or_net("Partner share", "gross budget") == "net"
    assert wp.gross_or_net("gross 100%; partner share $20m") == "gross"
    assert wp.gross_or_net("no share specified") == ""
    assert wp.gross_or_net("partner share, not gross") == "net"


def test_balder_revised_plan_and_actual_start(built):
    row = next(r for r in built.projects if r["PROJECT_ID"] == "WP-00048")
    assert (row["PRODUCER_WELLS"], row["INJECTOR_WELLS"]) == ("14", "1")
    assert int(row["WELL_COUNT"]) == 14 + 1
    assert row["FIRST_OIL_YEAR"] == "2025"
    assert "FIRST_OIL_YEAR=staging:europe:" in row["FILLED_FROM"]
    assert "PRODUCER_WELLS=" not in row["FILLED_FROM"]
    join = next(
        j
        for j in built.joins
        if j["PROJECT_ID"] == "WP-00048" and j["DECISION"] == "joined"
    )
    for diff in (
        "WELL_COUNT=15 vs 14",
        "PRODUCER_WELLS=14 vs 13",
        "FIRST_OIL_YEAR=2024 vs 2025",
        "RECOVERABLE_RESOURCE_MMBOE=143 vs 136",
    ):
        assert diff in join["VALUE_CONFLICTS"]


def test_incompatible_well_plans_do_not_fill_blanks():
    primary = _source("register", "A", values={"WELL_COUNT": "7"})
    other = _source(
        "staging",
        "A",
        values={"WELL_COUNT": "5", "PRODUCER_WELLS": "4", "INJECTOR_WELLS": "1"},
    )
    row = _merge([primary, other]).projects[0]
    assert row["WELL_COUNT"] == "7"
    assert row["PRODUCER_WELLS"] == row["INJECTOR_WELLS"] == ""


def test_identifiers_are_names_and_explicit_phase_ranges_survive():
    for project, key in [
        ("BM-C-33 (Raia Manta/Raia Pintada)", "bm-c-33"),
        ("KG-DWN-98/2 Cluster-2", "kg-dwn-98/2 cluster-2"),
        ("B-147 field development", "b-147"),
        ("Area 1 (Amoca)", "area 1"),
        ("Block 15-1/05", "block 15-1/05"),
    ]:
        assert wp.name_key(project) == (frozenset({key}), ())
    assert wp.name_key("Mero 3")[1] == ("phase 3",)
    assert wp.name_key("A / B (Phases 1 - 3)") == (
        frozenset({"a", "b"}),
        ("phase 1-3",),
    )


@pytest.fixture
def project_root(tmp_path):
    """A first build has sources but no outputs."""
    for path in [
        wp.REGISTER_CSV,
        wp.INDICES_CSV,
        wp.STATEMENT_YEARS_CSV,
        wp.FX_CSV,
        *(wp.STAGING_DIR / name for name in TRANCHES.values()),
    ]:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, tmp_path / path)
    (tmp_path / wp.WORLD).mkdir()
    return tmp_path


@pytest.mark.parametrize("missing", ["", "not public", None])
def test_usd_fallback_keeps_dollars(project_root, missing):
    path = project_root / wp.STAGING_DIR / TRANCHES["asia-pacific-caspian"]
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    project = "B-147 field development"
    if missing is None:
        for row in rows:
            del row["CAPEX_LOCAL"]
    else:
        next(r for r in rows if r["PROJECT"] == project)["CAPEX_LOCAL"] = missing
    path.write_text(wp._csv_text(rows, list(rows[0])), encoding="utf-8")
    args = ["--root", str(project_root)]
    assert wp.main(args) == wp.main([*args, "--check"]) == 0
    with (project_root / wp.PROJECTS_CSV).open(encoding="utf-8") as handle:
        cost = next(r for r in csv.DictReader(handle) if r["PROJECT"] == project)
    assert cost["COST_CURRENCY"] == "USD"
    assert cost["COST_PUBLISHED_MM"] == cost["COST_USD_MM"] == "82"
    assert cost["COST_USD_METHOD"] == "published_usd"
    assert cost["COST_USD_MM_STATED"] == cost["FX_SERIES"] == ""
    assert float(cost["COST_USD_MM_2026"]) == pytest.approx(
        82 * float(cost["ESCALATION_FACTOR"])
    )


@pytest.mark.parametrize("damage", ["conflict", "missing", "empty", "header"])
def test_damaged_ledger_stops_before_writing(project_root, damage):
    for output in (wp.PROJECTS_CSV, wp.JOINS_CSV):
        shutil.copyfile(ROOT / output, project_root / output)
    path = project_root / wp.IDS_CSV
    if damage == "conflict":
        path.write_text(
            (ROOT / wp.IDS_CSV).read_text()
            + "WP-00258,staging:asia-pacific-caspian:Sole gas project (upstream)\n"
        )
    elif damage != "missing":
        path.write_text("PROJECT_ID,SOURCE_KEY\n" if damage == "header" else "")
    outputs = project_root / wp.WORLD
    before = {p: p.read_bytes() for p in outputs.iterdir()}
    for flags in ([], ["--check"]):
        with pytest.raises(ValueError, match="ledger"):
            wp.main(["--root", str(project_root), *flags])
        assert {p: p.read_bytes() for p in outputs.iterdir()} == before


@pytest.mark.parametrize("damage", ["truncated", "swapped", "missing_join"])
def test_ledger_must_match_published_assignments(project_root, damage):
    for output in (wp.PROJECTS_CSV, wp.JOINS_CSV):
        shutil.copyfile(ROOT / output, project_root / output)
    with (ROOT / wp.IDS_CSV).open(newline="") as handle:
        entries = list(csv.DictReader(handle))
    if damage == "truncated":
        entries = entries[:-2]
        path = project_root / wp.STAGING_DIR / TRANCHES["africa-middle-east"]
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        rows[-2:] = reversed(rows[-2:])
        path.write_text(wp._csv_text(rows, list(rows[0])))
    elif damage == "swapped":
        a, b = entries[-2:]
        a["PROJECT_ID"], b["PROJECT_ID"] = b["PROJECT_ID"], a["PROJECT_ID"]
    else:
        # The staging key of a joined pair appears only in the join report.
        entries = [
            r
            for r in entries
            if not r["SOURCE_KEY"].endswith(":Barossa (cost update 2024)")
        ]
    (project_root / wp.IDS_CSV).write_text(wp._csv_text(entries, wp.ID_COLUMNS))
    outputs = project_root / wp.WORLD
    before = {p: p.read_bytes() for p in outputs.iterdir()}
    for flags in ([], ["--check"]):
        with pytest.raises(ValueError, match="ledger"):
            wp.main(["--root", str(project_root), *flags])
        assert {p: p.read_bytes() for p in outputs.iterdir()} == before


@pytest.mark.parametrize("capacity", ["3.8", ".5"])
def test_parenthetical_capacity_keeps_the_plant_exclusion(capacity):
    text = f"EXCLUDES the LNG plant ({capacity} mtpa)"
    assert not wp.includes_lng_plant(text)
    assert wp.includes_lng_plant(text + "; includes a separate LNG train")
    assert wp.includes_lng_plant("Includes the LNG plant (3.8 mtpa)")


@pytest.mark.parametrize(
    "denial",
    [
        "Stage 1 only; net basis not disclosed by source",
        "gross basis was not disclosed",
        "net cost is not reported",
        "gross cost not publicly disclosed",
    ],
)
def test_undisclosed_cost_basis_stays_unclassified(denial):
    assert wp.gross_or_net(denial) == ""
    assert wp.gross_or_net("", denial) == ""
    assert wp.gross_or_net(denial, "gross budget") == "gross"


def test_leading_decimal_survives_staging_and_build(project_root):
    path = project_root / wp.STAGING_DIR / TRANCHES["europe"]
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    project = next(r for r in rows if r["PROJECT"].startswith("Yggdrasil"))
    project["UMBILICAL_KM"] = ".5"
    path.write_text(wp._csv_text(rows, list(rows[0])))
    loaded = load_register(project_root, ["europe"])
    assert len(loaded) == len(rows)
    row = next(r for r in loaded if r.project == project["PROJECT"])
    assert row.quantities["umbilical_km"] == 0.5
    projects = wp.build(project_root).projects
    result = next(r for r in projects if r["PROJECT"] == row.project)
    assert result["UMBILICAL_KM"] == "0.5"
    for malformed in (".", ".e3", ".5,000", "1,23.5", ".5.0", "NaN", ".5e9999"):
        with pytest.raises(ValueError):
            _row("europe", {"UMBILICAL_KM": malformed})


def test_scope_exclusion_survives_decimal_capacity():
    text = "EXCLUDES onshore 2-train 13.1 mtpa liquefaction plant at Afungi"
    assert not wp.includes_lng_plant(text)
    assert wp.includes_lng_plant(text + ". Includes a separate LNG train")


def test_net_basis_denial_is_not_evidence_of_net_cost():
    assert wp.gross_or_net("Stage 1 only; net basis not stated by source") == ""
    assert wp.gross_or_net("", "net basis is not stated") == ""
    assert wp.gross_or_net("net not stated", "gross") == "gross"


@pytest.mark.parametrize("cell", ["1,2", "1_0"])
def test_malformed_local_cost_cannot_override_usd(cell):
    with pytest.raises(ValueError, match="finite"):
        _row("americas", {"CAPEX_LOCAL": cell, "SANCTIONED_CAPEX_USD_MM": "82"})


def test_csv_scope_and_ledger_input_domains():
    for bad in (
        True,
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        None,
        np.int32(3),
        timedelta(days=1),
        datetime(2025, 1, 1),
        np.timedelta64(2, "D"),
        np.datetime64("2025"),
        3j,
        np.complex64(1),
        "bad\x00text",
    ):
        with pytest.raises((TypeError, ValueError)):
            _row("americas", {"CAPEX_LOCAL": bad})
        with pytest.raises((TypeError, ValueError)):
            _row(bad, {})
        with pytest.raises((TypeError, ValueError)):
            wp.includes_lng_plant(bad)
        with pytest.raises((TypeError, ValueError)):
            wp.gross_or_net(bad)
        with pytest.raises((TypeError, ValueError)):
            wp.gross_or_net("", bad)
        with pytest.raises((TypeError, ValueError)):
            wp.read_ledger(bad)
        with pytest.raises((TypeError, ValueError)):
            wp.build(bad)


def test_split_rejected_before_output_with_real_ledger(project_root):
    tmp_path = project_root
    shutil.copyfile(ROOT / wp.IDS_CSV, tmp_path / wp.IDS_CSV)
    path = tmp_path / wp.STAGING_DIR / TRANCHES["asia-pacific-caspian"]
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    next(r for r in rows if r["PROJECT"] == "Barossa (cost update 2024)")[
        "FID_YEAR"
    ] = ""
    path.write_text(wp._csv_text(rows, list(rows[0])), encoding="utf-8")
    for flags in ([], ["--check"]):
        with pytest.raises(ValueError, match="WP-00055.*Barossa"):
            wp.main(["--root", str(tmp_path), *flags])
        assert not (tmp_path / wp.PROJECTS_CSV).exists()


def test_invalid_rates_fail_on_load(tmp_path):
    original = (ROOT / wp.FX_CSV).read_text()
    path = tmp_path / "fx.csv"
    for bad in ("NaN", "-inf", "inf", "0", "-1", "1e-320", "1_0", "oops"):
        path.write_text(original.replace("NOK,2022,9.6138,", f"NOK,2022,{bad},"))
        with pytest.raises(ValueError):
            wp.FxRates.from_csv(path)


def test_real_csv_quantity_validation_and_missing_column(tmp_path):
    for tranche, project in [("americas", "Mero 3"), ("register", "Shenzi")]:
        path = (
            wp.REGISTER_CSV
            if tranche == "register"
            else wp.STAGING_DIR / TRANCHES[tranche]
        )
        dest = tmp_path / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        with (ROOT / path).open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        if tranche == "register":
            shutil.copyfile(ROOT / wp.INDICES_CSV, tmp_path / wp.INDICES_CSV)
            for row in rows:
                row.pop("WATER_DEPTH_M")
            dest.write_text(wp._csv_text(rows, list(rows[0])))
            with pytest.raises(ValueError, match="WATER_DEPTH_M"):
                wp.register_sources(tmp_path)
            for row in rows:
                row["WATER_DEPTH_M"] = ""
        next(r for r in rows if r["PROJECT"] == project)["WATER_DEPTH_M"] = "NaN"
        dest.write_text(wp._csv_text(rows, list(rows[0])))
        with pytest.raises(ValueError, match="finite"):
            if tranche == "register":
                wp.register_sources(tmp_path)
            else:
                load_register(tmp_path, [tranche])


def test_invalid_numeric_inputs_and_coverage():
    rate = _fx().rates["NOK", 2022]
    assert wp._fmt(np.int32(3)) == "3"
    assert _fx().usd_per_unit("NOK", np.int32(2022))[0] == pytest.approx(1 / 9.6138)
    for bad in [
        True,
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=2),
        datetime(2025, 1, 1),
        np.timedelta64(2, "D"),
        np.datetime64("2025"),
        1 + 2j,
        np.complex64(3),
        "malformed",
        "1,2",
        "1_0",
    ]:
        with pytest.raises((TypeError, ValueError)):
            _ = replace(rate, rate=bad).usd_per_unit
        with pytest.raises((TypeError, ValueError)):
            _ = replace(rate, year=bad).usd_per_unit
        with pytest.raises((TypeError, ValueError)):
            _fx().usd_per_unit(bad, 2022)
        with pytest.raises((TypeError, ValueError)):
            _fx().usd_per_unit("NOK", bad)
        if bad is not None:
            with pytest.raises((TypeError, ValueError)):
                _merge([_source("register", "A", fid_year=bad)])
        with pytest.raises((TypeError, ValueError)):
            wp._fmt(bad)
        with pytest.raises((TypeError, ValueError)):
            wp._num_text(bad)
        with pytest.raises((TypeError, ValueError)):
            wp.name_key(bad if not isinstance(bad, str) else " ")
        with pytest.raises((TypeError, ValueError)):
            wp.gross_or_net("gross", bad if not isinstance(bad, str) else "\x00")
    for bad in ("NaN", "inf", "1,2", "invalid"):
        with pytest.raises(ValueError):
            wp._cost_fields(
                _source("register", "A", cost_published=bad, cost_currency="USD"),
                _fx(),
                None,
            )
        with pytest.raises(ValueError):
            _merge([_source("register", "A", values={"WATER_DEPTH_M": bad})])
        with pytest.raises(ValueError):
            wp.coverage_markdown([{"COUNTRY": "A", "WATER_DEPTH_M": bad}])
    assert "| A | 1 | 0 | 0 | 0 | 0 |" in wp.coverage_markdown([{"COUNTRY": "A"}])


def test_programme_totals_are_distinct_from_phase_records(built):
    by_id = {r["PROJECT_ID"]: r for r in built.projects}
    assert (
        by_id["WP-00249"]["RECORD_SCOPE"] == "project"
    )  # includes a drilling programme
    for pid in ("WP-00036", "WP-00062", "WP-00113", "WP-00205"):
        assert by_id[pid]["RECORD_SCOPE"] == "programme"
    for pid in ("WP-00104", "WP-00105", "WP-00232"):
        assert by_id[pid]["RECORD_SCOPE"] == "phase"


def test_malformed_staging_text_cannot_become_a_different_number(tmp_path):
    path = wp.STAGING_DIR / TRANCHES["americas"]
    (tmp_path / path).parent.mkdir(parents=True)
    for name in TRANCHES.values():
        shutil.copyfile(ROOT / wp.STAGING_DIR / name, tmp_path / wp.STAGING_DIR / name)
    (tmp_path / path).write_text(
        (ROOT / path)
        .read_text()
        .replace("Brazil,2200,2020,2024", 'Brazil,"2,2",2020,2024')
    )
    with pytest.raises(ValueError, match="2,2"):
        wp._staging_actuals(tmp_path)


def test_supported_python_syntax(tmp_path):
    for version in ("3.11", "3.10", "3"):
        executable = shutil.which(f"python{version}")
        if executable:
            subprocess.run(
                [
                    executable,
                    "-I",
                    "-X",
                    f"pycache_prefix={tmp_path}",
                    "-m",
                    "py_compile",
                    wp.__file__,
                ],
                check=True,
            )


def test_range_qualification_and_unknown_statement_year(built):
    barossa = next(
        j
        for j in built.joins
        if j["PROJECT_ID"] == "WP-00055" and j["DECISION"] == "joined"
    )
    assert "upper end" in barossa["REASON"]
    assert "4.5-4.6bn" in barossa["REASON"]
    source = _source("register", "A", cost_published="12", cost_currency="NOK")
    row = _merge([source]).projects[0]
    assert row["COST_USD_MM"] == ""
    assert "unknown year" in row["COST_USD_NOTE"]


# --- round 5: negative scope wording and signed or trailing-point decimals ----------


def _edit_source(root, path, project, **cells):
    """Rewrite one CSV row in a copied source table."""
    with (root / path).open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    row = next(r for r in rows if r["PROJECT"] == project)
    row.update(cells)
    (root / path).write_text(wp._csv_text(rows, list(rows[0])), encoding="utf-8")


@pytest.mark.parametrize(
    "path, project, cells, field, expected",
    [
        (
            wp.REGISTER_CSV,
            "Ichthys LNG",
            {
                "CAPEX_BASIS": "gross project cost not net to the operator; includes the LNG plant"
            },
            "COST_GROSS_NET",
            "gross",
        ),
        (
            wp.STAGING_DIR / TRANCHES["asia-pacific-caspian"],
            "Pluto offshore water handling project",
            {"CAPEX_SCOPE": "net cost not gross"},
            "COST_GROSS_NET",
            "net",
        ),
        (
            wp.STAGING_DIR / TRANCHES["asia-pacific-caspian"],
            "Tangguh Expansion (Train 3 + two offshore platforms)",
            {
                "CAPEX_SCOPE": "gross, upstream only, no LNG plant (3.8 mtpa)",
                "CAPEX_BASIS": "gross upstream only",
            },
            "COST_INCLUDES_LNG_PLANT",
            "False",
        ),
        (
            wp.REGISTER_CSV,
            "Coral South FLNG",
            {"CAPEX_BASIS": "gross upstream only; excludes the FLNG unit"},
            "COST_INCLUDES_LNG_PLANT",
            "False",
        ),
        (
            wp.REGISTER_CSV,
            "Mozambique LNG (Area 1)",
            {
                "CAPEX_BASIS": "total post-FID investment per operator statement "
                "(Jul 2020); does not include onshore 2-train 13.1 mtpa "
                "liquefaction plant at Afungi"
            },
            "COST_INCLUDES_LNG_PLANT",
            "False",
        ),
        (
            wp.STAGING_DIR / TRANCHES["asia-pacific-caspian"],
            "Tangguh Expansion (Train 3 + two offshore platforms)",
            {
                "CAPEX_SCOPE": "gross, upstream only, excl. LNG plant (3.8 mtpa)",
                "CAPEX_BASIS": "gross upstream only",
            },
            "COST_INCLUDES_LNG_PLANT",
            "False",
        ),
        (
            wp.STAGING_DIR / TRANCHES["asia-pacific-caspian"],
            "Pluto offshore water handling project",
            {"CAPEX_SCOPE": "Woodside share; gross cost not public"},
            "COST_GROSS_NET",
            "net",
        ),
        (
            wp.STAGING_DIR / TRANCHES["europe"],
            "Leviathan Expansion (Phase 1B Stage 1)",
            {"CAPEX_SCOPE": "Stage 1 only; net basis not established"},
            "COST_GROSS_NET",
            "",
        ),
    ],
)
def test_negative_scope_wording_is_not_evidence(
    project_root, path, project, cells, field, expected
):
    _edit_source(project_root, path, project, **cells)
    rows = wp.build(project_root).projects
    row = next(r for r in rows if r["COST_SOURCE"].endswith(":" + project))
    assert row[field] == expected


@pytest.mark.parametrize(
    "text",
    [
        "does not include the LNG plant",
        "gross, upstream only, excl. LNG plant (3.8 mtpa)",
        "Excl. LNG train 3",
        "no liquefaction",
        "no LNG plant (3.8 mtpa)",
        "Coral South FLNG | upstream only; excludes FLNG",
        "upstream without the LNG plant",
        "LNG plant isn't included",
    ],
)
def test_negated_plant_wording_is_not_a_plant(text):
    assert not wp.includes_lng_plant(text)
    assert wp.includes_lng_plant(text + "; includes the LNG plant")


@pytest.mark.parametrize(
    "scope, expected",
    [
        ("Woodside share; gross cost not public", "net"),
        ("Woodside share; gross cost unavailable", "net"),
        ("Stage 1 only; net basis not established", ""),
        ("net basis unknown, gross 100%", "gross"),
        ("net cost of 2.5bn not disclosed", ""),
        ("gross cost not net", "gross"),
        ("net cost not gross", "net"),
        ("gross project cost not net to the operator", "gross"),
    ],
)
def test_denied_basis_is_not_a_basis(scope, expected):
    assert wp.gross_or_net(scope) == expected


@pytest.mark.parametrize("cell, km", [("+0.5", 0.5), ("1.", 1.0), (".5", 0.5)])
def test_signed_and_trailing_point_decimals_load(project_root, cell, km):
    path = wp.STAGING_DIR / TRANCHES["europe"]
    with (project_root / path).open(encoding="utf-8-sig", newline="") as handle:
        rows = csv.DictReader(handle)
        project = next(r["PROJECT"] for r in rows if r["PROJECT"].startswith("Ygg"))
    _edit_source(project_root, path, project, UMBILICAL_KM=cell)
    loaded = load_register(project_root, ["europe"])
    assert len(loaded) == 66
    row = next(r for r in loaded if r.project == project)
    assert row.quantities["umbilical_km"] == km
    built = next(r for r in wp.build(project_root).projects if r["PROJECT"] == project)
    assert float(built["UMBILICAL_KM"]) == km


@pytest.mark.parametrize(
    "cell", ["+", "+.", "-0.5", "++1", "1..", "+-1", "+ 1", "+1,23.", "+inf", "+1e999"]
)
def test_malformed_signed_decimals_still_fail(cell):
    with pytest.raises(ValueError):
        _row("europe", {"UMBILICAL_KM": cell})


# --- round 6: a negative governs only the words it negates ------------------------

_ICHTHYS = (
    "gross project cost at FID, stated in USD; FULL INTEGRATED project incl. "
    "the onshore Darwin LNG plant, CPF and FPSO"
)


@pytest.mark.parametrize(
    "project, basis, field, expected",
    [
        (
            "Mozambique LNG (Area 1)",
            "total post-FID investment per operator statement (Jul 2020); INCLUDES "
            "onshore 2-train 13.1 mtpa liquefaction plant at Afungi, excl. shipping",
            "COST_INCLUDES_LNG_PLANT",
            "True",
        ),
        (
            "Ichthys LNG",
            _ICHTHYS + " (not the export pipeline)",
            "COST_INCLUDES_LNG_PLANT",
            "True",
        ),
        (
            "Ichthys LNG",
            _ICHTHYS.replace("at FID,", "at FID not including financing,"),
            "COST_GROSS_NET",
            "gross",
        ),
    ],
)
def test_negative_about_another_noun_keeps_the_evidence(
    project_root, project, basis, field, expected
):
    _edit_source(project_root, wp.REGISTER_CSV, project, CAPEX_BASIS=basis)
    rows = wp.build(project_root).projects
    row = next(r for r in rows if r["COST_SOURCE"].endswith(":" + project))
    assert row[field] == expected


@pytest.mark.parametrize(
    "text",
    [
        "upstream and LNG plant, excl. pipeline",
        "gross cost incl. 2 LNG trains, excl. financing",
        "includes the LNG plant, not the export pipeline",
        "INCLUDES the 13 mtpa LNG plant (not the upstream)",
        "LNG plant and upstream, no FX applied",
        "LNG Train No. 3",
    ],
)
def test_plant_stays_included_beside_another_exclusion(text):
    assert wp.includes_lng_plant(text)


@pytest.mark.parametrize(
    "text", ["excl. drilling, LNG plant", "excl. drilling, pipeline, LNG plant"]
)
def test_exclusion_list_covers_every_comma_part(text):
    assert not wp.includes_lng_plant(text)
    assert wp.includes_lng_plant(text + ", includes the LNG plant")


@pytest.mark.parametrize(
    "scope",
    [
        "gross cost not including the leased FPSO",
        "gross cost with no FX applied",
        "gross cost for the non-operated partners",
        "not net but gross",
    ],
)
def test_negative_about_another_noun_keeps_the_basis(scope):
    assert wp.gross_or_net(scope) == "gross"


@pytest.mark.parametrize(
    "scope", ["gross cost not public", "not a gross cost", "gross = net", "no share"]
)
def test_negated_basis_word_is_dropped(scope):
    assert wp.gross_or_net(scope) == ""


@pytest.mark.parametrize(
    "scope, expected",
    [
        ("Woodside share; 100% gross cost not public", "net"),
        ("Woodside share; gross (100%) cost not public", "net"),
        ("net 50% BHP share not 100% gross", "net"),
        ("net 50% BHP share not 100 per cent gross", "net"),
        ("net share 100% gross cost not public", "net"),
        ("gross (100 %) investment not disclosed", ""),
        ("operator owns 100% of the field", ""),
    ],
)
def test_percentage_does_not_establish_a_cost_basis(scope, expected):
    assert wp.gross_or_net(scope) == expected
    assert wp.gross_or_net("", scope) == expected


@pytest.mark.parametrize(
    "scope, expected",
    [
        ("LNG plant (3.8 mtpa) not included", False),
        ("LNG plant (3.8 mtpa) excluded", False),
        ("LNG plant (3.8 mtpa, Train 3) is excluded", False),
        ("LNG plant (3.8 mtpa; Train 3) excluded", False),
        ("LNG plant (not included)", False),
        ("LNG plant (3.8 mtpa) but not included", False),
        ("LNG plant (not upstream)", True),
        ("includes the LNG plant but not the export pipeline", True),
        ("excludes the pipeline but includes the LNG plant", True),
    ],
)
def test_plant_expression_includes_its_qualifiers(scope, expected):
    assert wp.includes_lng_plant(scope) is expected


@pytest.mark.parametrize(
    "classifier, args",
    [
        (wp.gross_or_net, ("gross\ud800",)),
        (wp.gross_or_net, ("net", "\ud800")),
        (wp.includes_lng_plant, ("LNG plant\ud800",)),
    ],
)
def test_scope_requires_well_formed_unicode(classifier, args):
    with pytest.raises(ValueError):
        classifier(*args)


@pytest.mark.parametrize(
    "project, cells, field, expected",
    [
        (
            "Pluto offshore water handling project",
            {"CAPEX_SCOPE": "Woodside share; 100% gross cost not public"},
            "COST_GROSS_NET",
            "net",
        ),
        (
            "West Barracouta",
            {"CAPEX_SCOPE": "net 50% BHP share not 100% gross"},
            "COST_GROSS_NET",
            "net",
        ),
        (
            "Tangguh Expansion (Train 3 + two offshore platforms)",
            {
                "CAPEX_SCOPE": "gross, upstream only; LNG plant (3.8 mtpa) not included",
                "CAPEX_BASIS": "gross upstream only",
            },
            "COST_INCLUDES_LNG_PLANT",
            "False",
        ),
        (
            "Ichthys LNG",
            {
                "CAPEX_BASIS": "gross project cost at FID; includes the LNG plant "
                "but not the export pipeline"
            },
            "COST_INCLUDES_LNG_PLANT",
            "True",
        ),
    ],
)
def test_qualified_cost_scope_in_published_csv(
    project_root, project, cells, field, expected
):
    path = (
        wp.REGISTER_CSV
        if project == "Ichthys LNG"
        else wp.STAGING_DIR / TRANCHES["asia-pacific-caspian"]
    )
    _edit_source(project_root, path, project, **cells)
    args = ["--root", str(project_root)]
    assert wp.main(args) == wp.main([*args, "--check"]) == 0
    with (project_root / wp.PROJECTS_CSV).open(encoding="utf-8") as handle:
        row = next(r for r in csv.DictReader(handle) if r["PROJECT"] == project)
    assert row[field] == expected
