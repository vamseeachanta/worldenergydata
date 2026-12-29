"""Small offline FactPages exports with deliberately misleading field names."""

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import yaml

from scripts.field_development.build_norway import held_out_errors, parse_cpi, report
from worldenergydata.sodir.field_development import build_tables

FOLDER = Path(__file__).resolve().parents[3] / "data/modules/field_development/norway"


@pytest.fixture
def inputs():
    investment = pd.DataFrame(
        {
            "prfNpdidInformationCarrier": [7] * 9 + [8],
            "prfInformationCarrier": ["Alpha"] * 10,
            "prfYear": [*range(2017, 2025), 2100, 2023],
            "prfInvestmentsMillNOK": [0, 10, 20, -2, 4, 3, 1, 0, 0, 0],
        }
    )
    reserves = pd.DataFrame(
        {
            "fldNpdidField": [7, 7, 8],
            "fldName": ["Old name", "Old name", "Alpha"],
            "fldVersion": [2025, 2024, 2024],
            "fldDateOffResEstDisplay": ["31.12.2025", "31.12.2024", "31.12.2024"],
            "fldRecoverableOE": [2, 11, 23],
        }
    )
    facilities = pd.DataFrame(
        {
            "fclNpdidFacility": [1, 2, 3, 4, 5],
            "fclBelongsToS": [7, 7, 7, 7, None],
            "fclBelongsToKind": ["FIELD", "FIELD", "FIELD", "TUF", "FIELD"],
            "fclWaterDepth": [100, 150, 0, 500, 300],
            "fclKind": ["FPSO", "MULTI WELL TEMPLATE", "LANDFALL", "SPAR", "SPAR"],
            "fclFunctions": ["PROCESSING", "OIL PRODUCER", None, None, None],
        }
    )
    production = pd.DataFrame(
        {
            "prfNpdidInformationCarrier": [7, 7, 7],
            "prfYear": [2020, 2018, 2019],
            "prfPrdOeNetMillSm3": [10, 0, 4],
        }
    )
    cpi = {year: 100 for year in range(2017, 2026)}
    cpi.update({2018: 50, 2019: 80})
    return dict(
        investment=investment,
        reserves=reserves,
        facilities=facilities,
        production=production,
        cpi=cpi,
        read_on=date(2026, 12, 29),
    )


def test_join_by_number_keeps_one_row_and_current_reserves_only(inputs):
    fields, _ = build_tables(**inputs)
    assert fields.field_id.tolist() == [7, 8]
    a, b = fields.itertuples(index=False)
    assert a.water_depth_m == 125
    assert a.host_kind == "fpso"
    assert a.first_production_year == 2019
    assert a.first_spend_year == 2018
    assert a.reserves_as_of == "2025-12-31"
    assert a.recoverable_mmboe_hindsight == pytest.approx(12.5796)
    assert pd.isna(b.recoverable_mmboe_hindsight)
    assert pd.isna(b.water_depth_m) and pd.isna(b.host_kind)
    assert pd.isna(b.first_spend_year) and pd.isna(b.first_production_year)
    assert pd.isna(b.through_plus3_real_mnok)
    assert b.to_date_nominal_mnok == 0


def test_units_signed_spend_inclusive_window_and_trailing_zeros(inputs):
    fields, annual = build_tables(**inputs)
    a = fields.iloc[0]
    assert a.through_plus3_nominal_mnok == 35
    assert a.through_plus3_real_mnok == 50
    assert a.to_date_nominal_mnok == 36
    assert a.to_date_real_mnok == 51
    assert a.last_investment_year == 2023
    assert a.money_year == 2025
    assert annual.read_on.unique().tolist() == ["2026-12-29"]
    assert annual.loc[annual.year == 2018, "real_mnok"].item() == 20
    assert annual.loc[annual.year == 2100, "nominal_mnok"].item() == 0
    assert annual.loc[annual.year >= 2024, "real_mnok"].isna().all()


def test_gaps_and_short_windows_are_not_full_costs(inputs):
    full = inputs["investment"]
    inputs["investment"] = full.query("prfYear != 2020")
    fields, _ = build_tables(**inputs)
    assert pd.isna(fields.iloc[0].through_plus3_nominal_mnok)
    assert fields.iloc[0].gap_years == 1
    inputs["investment"] = full
    inputs["production"]["prfYear"] += 2
    fields, _ = build_tables(**inputs)
    assert pd.isna(fields.iloc[0].through_plus3_real_mnok)


def test_no_linked_facilities_preserves_production(inputs):
    inputs["facilities"]["fclBelongsToKind"] = "TUF"
    fields, _ = build_tables(**inputs)
    assert fields.water_depth_m.isna().all()
    assert fields.host_kind.isna().all()
    assert fields.iloc[0].first_production_year == 2019


def test_host_priority_mixed_and_unresolved_subsea(inputs):
    facilities = inputs["facilities"]
    facilities.loc[1, "fclKind"] = "JACKET 4 LEGS"
    fields, _ = build_tables(**inputs)
    assert fields.iloc[0].host_kind == "fpso"
    facilities.loc[1, "fclFunctions"] = "PROCESSING"
    fields, _ = build_tables(**inputs)
    assert fields.iloc[0].host_kind == "mixed_surface"
    facilities.loc[[0, 1], "fclKind"] = "MULTI WELL TEMPLATE"
    fields, _ = build_tables(**inputs)
    assert fields.iloc[0].host_kind == "subsea_only"


def test_one_field_number_cannot_have_two_investment_names(inputs):
    inputs["investment"].loc[1, "prfInformationCarrier"] = "Beta"
    with pytest.raises(ValueError, match="duplicate"):
        build_tables(**inputs)


def test_missing_price_or_amount_never_becomes_zero(inputs):
    inputs["cpi"].pop(2019)
    fields, annual = build_tables(**inputs)
    assert pd.isna(fields.iloc[0].through_plus3_real_mnok)
    assert fields.iloc[0].through_plus3_nominal_mnok == 35
    assert annual.loc[annual.year == 2019, "real_mnok"].isna().all()
    assert pd.isna(fields.iloc[0].to_date_real_mnok)
    inputs["investment"].loc[1, "prfInvestmentsMillNOK"] = None
    fields, _ = build_tables(**inputs)
    assert pd.isna(fields.iloc[0].to_date_nominal_mnok)


@pytest.mark.parametrize(
    "table", ["investment", "reserves", "facilities", "production"]
)
def test_duplicate_source_key_is_rejected(inputs, table):
    original = inputs[table]
    inputs[table] = pd.concat([original, original.iloc[:1]], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        build_tables(**inputs)


def test_index_uses_ssb_positions_and_keeps_missing_values():
    payload = {
        "dimension": {
            "Tid": {"category": {"index": {"2025": 1, "2024": 0, "2023": 2}}},
            "ContentsCode": {"category": {"index": {"KpiAar": 0}}},
        },
        "value": [97.1, 100, None],
    }
    assert parse_cpi(payload) == {2024: 97.1, 2025: 100}


def test_holdout_excludes_target_from_both_fits():
    fields = pd.DataFrame(
        {
            "field_id": range(1, 6),
            "water_depth_m": [10, 20, 10, 20, 20],
            "recoverable_mmboe_hindsight": [1, 1, 2, 2, 4],
            "through_plus3_real_mnok": [1, 2, 2, 4, 80],
        }
    )
    errors = held_out_errors(fields)
    # Four training costs equal volume times depth / 10. The last is tenfold.
    assert errors.loc[5, "regression"] == pytest.approx(0.9)
    assert errors.loc[5, "per_boe"] == pytest.approx(0.925)


def test_snapshot_counts_and_field_year_keys():
    fields = pd.read_csv(FOLDER / "fields.csv")
    annual = pd.read_csv(FOLDER / "investment_yearly.csv")
    schema = yaml.safe_load((FOLDER.parent / "schema.yaml").read_text())
    for dataset in schema["datasets"]:
        rows = {"fields.csv": fields, "investment_yearly.csv": annual}[dataset["name"]]
        assert list(rows) == [c["name"] for c in dataset["columns"]]
        for column in dataset["columns"]:
            values = rows[column["name"]]
            if not column["nullable"]:
                assert values.notna().all()
            if "enum" in column:
                assert values.dropna().isin(column["enum"]).all()
    assert len(fields) == fields.field_id.nunique() == 142
    assert pd.api.types.is_integer_dtype(fields.field_id)
    assert len(annual) == 3650
    assert not annual.duplicated(["field_id", "year"]).any()
    assert set(annual.field_id) == set(fields.field_id)
    matched = fields.query("recoverable_mmboe_hindsight > 0 and water_depth_m > 0")
    assert len(matched) == 129
    assert matched.first_production_year.count() == 122
    assert (matched.through_plus3_real_mnok > 0).sum() == 105
    # First ALBUSKJELL rows in FactPages investment and reserves, SSB 14711.
    assert (
        fields.set_index("field_id").loc[43437, "recoverable_million_sm3_oe_hindsight"]
        == 24.77
    )
    first = annual.set_index(["field_id", "year"]).loc[43437, 1974]
    assert (first.nominal_mnok, first.cpi, first.real_mnok) == (116, 12.5, 928)


def test_snapshot_reports_complete_and_partial_results_separately(capsys):
    report(FOLDER)
    _, full, partial = capsys.readouterr().out.splitlines()
    assert "105 complete" in full and "45.4%" in full and "63.5%" in full
    assert "121 including incomplete" in partial
    assert "46.4%" in partial and "60.1%" in partial
