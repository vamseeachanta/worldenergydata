"""Small offline FactPages exports with deliberately misleading field names."""

import io
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from scripts.field_development import build_norway
from scripts.field_development.build_norway import (
    held_out_errors,
    parse_cpi,
    refresh,
    report,
)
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


def _five_fields():
    return pd.DataFrame(
        {
            "field_id": range(1, 6),
            "water_depth_m": [10, 20, 10, 20, 20],
            "recoverable_mmboe_hindsight": [1, 1, 2, 2, 4],
            "through_plus3_real_mnok": [1, 2, 2, 4, 80],
        }
    )


def test_holdout_refuses_fits_without_enough_training_fields(inputs):
    # One eligible field leaves an empty training set. lstsq then returns
    # zeros and the old code reported a 98% error against a 1 MNOK guess.
    with pytest.raises(ValueError, match="training"):
        held_out_errors(build_tables(**inputs)[0])
    collinear = _five_fields().assign(water_depth_m=10)
    with pytest.raises(ValueError, match="collinear"):
        held_out_errors(collinear)


def test_holdout_drops_missing_values_in_nullable_columns():
    default = held_out_errors(pd.read_csv(FOLDER / "fields.csv"))
    nullable = held_out_errors(
        pd.read_csv(FOLDER / "fields.csv", dtype_backend="numpy_nullable")
    )
    assert len(nullable) == len(default) == 105
    pd.testing.assert_frame_equal(nullable, default, check_index_type=False)
    fields = _five_fields()
    fields.loc[5] = [6, 20, None, 7]
    fields = fields.astype("Int64")
    assert held_out_errors(fields).index.tolist() == [1, 2, 3, 4, 5]


def test_holdout_accepts_int32_and_skips_nan():
    fields = _five_fields().astype(np.int32)
    expected = held_out_errors(_five_fields())
    pd.testing.assert_frame_equal(
        held_out_errors(fields), expected, check_index_type=False
    )
    fields = _five_fields()
    fields.loc[5] = [6, 20, np.nan, 7]
    assert fields.recoverable_mmboe_hindsight.dtype == float
    fields["field_id"] = fields.field_id.astype(int)
    pd.testing.assert_frame_equal(held_out_errors(fields), expected)


@pytest.mark.parametrize(
    "column",
    [
        [True] * 5,
        [1j] * 5,
        pd.to_datetime(["2020"] * 5),
        pd.to_timedelta([1] * 5, unit="D"),
        [np.timedelta64(1, "D")] * 5,
        ["1", "2", "3", "4", "x"],
        [None] * 5,
        [1, 2, 3, 4, np.inf],
    ],
)
def test_holdout_refuses_values_that_are_not_real_numbers(column):
    fields = _five_fields()
    fields["water_depth_m"] = pd.Series(column, dtype=None)
    with pytest.raises(ValueError):
        held_out_errors(fields)


@pytest.mark.parametrize("target", [None, True, 3, "missing"])
def test_holdout_refuses_unknown_target(target):
    with pytest.raises(ValueError, match="target"):
        held_out_errors(_five_fields(), target)


def test_holdout_refuses_missing_or_duplicate_field_ids():
    fields = _five_fields().astype({"field_id": float})
    fields.loc[0, "field_id"] = np.nan
    with pytest.raises(ValueError, match="missing key"):
        held_out_errors(fields)
    fields.loc[0, "field_id"] = 2
    with pytest.raises(ValueError, match="duplicate"):
        held_out_errors(fields)


def _offline_sources(monkeypatch, inputs, **empty):
    exports = {
        "field_investment_yearly": inputs["investment"],
        "field_reserves": inputs["reserves"],
        "facility_fixed": inputs["facilities"],
        "field_production_yearly": inputs["production"],
    }
    for name in empty:
        exports[name] = exports[name].iloc[:0]
    cpi = sorted(inputs["cpi"].items())
    payload = {
        "dimension": {
            "Tid": {"category": {"index": {str(y): i for i, (y, _) in enumerate(cpi)}}},
            "ContentsCode": {"category": {"index": {"KpiAar": 0}}},
        },
        "value": [value for _, value in cpi],
    }
    responses = {
        build_norway.FACTPAGES.format(name): frame.to_csv(index=False).encode()
        for name, frame in exports.items()
    }
    responses[build_norway.CPI] = json.dumps(payload).encode()
    monkeypatch.setattr(
        build_norway, "urlopen", lambda url, timeout: io.BytesIO(responses[url])
    )


@pytest.mark.parametrize(
    "table",
    [
        "field_investment_yearly",
        "field_reserves",
        "facility_fixed",
        "field_production_yearly",
    ],
)
def test_refresh_keeps_snapshot_when_a_source_is_empty(
    tmp_path, monkeypatch, inputs, table
):
    for name in ("fields", "investment_yearly"):
        (tmp_path / f"{name}.csv").write_text("saved\n")
    _offline_sources(monkeypatch, inputs, **{table: True})
    with pytest.raises(ValueError, match="snapshot kept"):
        refresh(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "fields.csv",
        "investment_yearly.csv",
    ]
    for name in ("fields", "investment_yearly"):
        assert (tmp_path / f"{name}.csv").read_text() == "saved\n"


@pytest.mark.parametrize("existing", [True, False])
def test_refresh_rolls_back_if_second_replace_fails(
    tmp_path, monkeypatch, inputs, existing
):
    if existing:
        _offline_sources(monkeypatch, inputs)
        refresh(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    inputs["investment"].loc[1, "prfInvestmentsMillNOK"] = 8
    _offline_sources(monkeypatch, inputs)
    replace = build_norway.os.replace

    def locked_annual(source, destination):
        if destination == tmp_path / "investment_yearly.csv":
            # The first replacement really happened before the simulated lock.
            assert (tmp_path / "fields.csv").read_bytes() != before.get("fields.csv")
            raise PermissionError("annual table open")
        replace(source, destination)

    monkeypatch.setattr(build_norway.os, "replace", locked_annual)
    with pytest.raises(PermissionError, match="annual table open"):
        refresh(tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


MEASUREMENTS = (
    ("investment", "prfInvestmentsMillNOK"),
    ("reserves", "fldRecoverableOE"),
    ("facilities", "fclWaterDepth"),
    ("production", "prfPrdOeNetMillSm3"),
)


@pytest.mark.parametrize("table,column", MEASUREMENTS)
@pytest.mark.parametrize("value", [None, np.nan, True, np.inf, "bad", 1j])
def test_refresh_keeps_snapshot_without_valid_measurements(
    tmp_path, monkeypatch, inputs, table, column, value
):
    saved = {
        name: (FOLDER / name).read_bytes()
        for name in ("fields.csv", "investment_yearly.csv")
    }
    for name, content in saved.items():
        (tmp_path / name).write_bytes(content)
    inputs[table][column] = value
    _offline_sources(monkeypatch, inputs)
    # All-missing columns read back as floats and fail on the built tables.
    with pytest.raises(ValueError, match=f"({column}|no values).*snapshot kept"):
        refresh(tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == saved


@pytest.mark.parametrize(
    "table,column", [*MEASUREMENTS, ("reserves", "fldDateOffResEstDisplay")]
)
def test_refresh_refuses_absent_column(tmp_path, monkeypatch, inputs, table, column):
    inputs[table] = inputs[table].drop(columns=column)
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match=f"{column}.*snapshot kept"):
        refresh(tmp_path)
    assert not list(tmp_path.iterdir())


def test_refresh_keeps_snapshot_when_investment_is_all_zero(
    tmp_path, monkeypatch, inputs
):
    for name in ("fields.csv", "investment_yearly.csv"):
        (tmp_path / name).write_bytes(b"saved")
    inputs["investment"]["prfInvestmentsMillNOK"] = 0
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match="to_date_real_mnok.*snapshot kept"):
        refresh(tmp_path)
    for name in ("fields.csv", "investment_yearly.csv"):
        assert (tmp_path / name).read_bytes() == b"saved"


@pytest.mark.parametrize("value", [np.nan, np.inf, True, "bad"])
def test_refresh_refuses_invalid_cpi_before_writing(
    tmp_path, monkeypatch, inputs, value
):
    inputs["cpi"][2025] = value
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match="CPI.*snapshot kept"):
        refresh(tmp_path)
    assert not list(tmp_path.iterdir())


def test_refresh_replaces_both_tables_from_full_sources(tmp_path, monkeypatch, inputs):
    inputs["investment"].loc[1, "prfInvestmentsMillNOK"] = np.nan
    inputs["reserves"].loc[1, "fldRecoverableOE"] = np.nan
    inputs["facilities"].loc[0, "fclWaterDepth"] = np.nan
    inputs["production"].loc[0, "prfPrdOeNetMillSm3"] = np.nan
    (tmp_path / "fields.csv").write_text("saved\n")
    _offline_sources(monkeypatch, inputs)
    refresh(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "fields.csv",
        "investment_yearly.csv",
    ]
    fields = pd.read_csv(tmp_path / "fields.csv")
    assert fields.field_id.tolist() == [7, 8]
    assert fields.loc[0, "recoverable_million_sm3_oe_hindsight"] == 2
    assert fields.loc[0, "water_depth_m"] == 150
    assert fields.loc[0, "first_production_year"] == 2019
    annual = pd.read_csv(tmp_path / "investment_yearly.csv")
    assert len(annual) == 10
    assert annual.nominal_mnok.iloc[0] == 0
    assert pd.isna(annual.nominal_mnok.iloc[1])


def test_report_refuses_tables_without_comparable_fields(tmp_path):
    for name in ("fields", "investment_yearly"):
        header = pd.read_csv(FOLDER / f"{name}.csv", nrows=0)
        header.to_csv(tmp_path / f"{name}.csv", index=False)
    with pytest.raises(ValueError):
        report(tmp_path)


@pytest.mark.parametrize(
    "folder",
    [
        None,
        True,
        np.bool_(False),
        3,
        np.int32(2),
        np.nan,
        np.ma.masked,
        np.timedelta64(1, "D"),
        np.datetime64("2025-01-01"),
        1j,
        "",
        "  ",
        "bad\0path",
    ],
)
def test_refresh_and_report_refuse_non_paths(folder, monkeypatch):
    monkeypatch.setattr(build_norway, "urlopen", None)
    for function in (refresh, report):
        with pytest.raises(TypeError, match="path"):
            function(folder)


def _blank_2025_edition(inputs):
    reserves = inputs["reserves"]
    reserves.loc[reserves.fldVersion == 2025, "fldRecoverableOE"] = np.nan


def _set(table, column, value):
    def change(inputs):
        inputs[table][column] = value

    return change


@pytest.mark.parametrize(
    "change,lost",
    [
        (_set("reserves", "fldRecoverableOE", np.nan), "recoverable_mmboe_hindsight"),
        (_blank_2025_edition, "recoverable_mmboe_hindsight"),
        (_set("facilities", "fclWaterDepth", np.nan), "water_depth_m"),
        (_set("facilities", "fclWaterDepth", 0), "water_depth_m"),
        (_set("facilities", "fclKind", None), "host_kind"),
        (_set("production", "prfPrdOeNetMillSm3", None), "first_production_year"),
        (_set("production", "prfPrdOeNetMillSm3", 0), "first_production_year"),
        (_set("investment", "prfInvestmentsMillNOK", 0), "to_date_real_mnok"),
    ],
)
def test_refresh_keeps_files_when_a_derived_column_empties(
    tmp_path, monkeypatch, inputs, change, lost
):
    saved = {
        name: (FOLDER / name).read_bytes()
        for name in ("fields.csv", "investment_yearly.csv")
    }
    for name, content in saved.items():
        (tmp_path / name).write_bytes(content)
    change(inputs)
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match=f"{lost}.*snapshot kept"):
        refresh(tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == saved


def test_refresh_keeps_single_blanks_zeros_and_int32(tmp_path, monkeypatch, inputs):
    inputs["facilities"].loc[1, "fclKind"] = None
    inputs["facilities"]["fclWaterDepth"] = inputs["facilities"].fclWaterDepth.astype(
        np.int32
    )
    inputs["production"].loc[1, "prfPrdOeNetMillSm3"] = 0
    _offline_sources(monkeypatch, inputs)
    refresh(tmp_path)
    fields = pd.read_csv(tmp_path / "fields.csv")
    assert fields.host_kind.tolist()[0] == "fpso"
    assert fields.water_depth_m.tolist()[0] == 125  # median of 100 and 150


@pytest.mark.parametrize(
    "name",
    [
        None,
        np.nan,
        pd.NA,
        "",
        "  ",
        True,
        np.bool_(False),
        np.int32(3),
        1j,
        np.timedelta64(1, "D"),
        pd.Timestamp("2020-01-01"),
    ],
)
@pytest.mark.parametrize("rows", ["one field", "every row"])
def test_missing_investment_name_is_refused(inputs, name, rows):
    investment = inputs["investment"]
    which = (
        investment.prfNpdidInformationCarrier == 7
        if rows == "one field"
        else slice(None)
    )
    investment.loc[which, "prfInformationCarrier"] = name
    with pytest.raises(ValueError, match="missing key"):
        build_tables(**inputs)


def test_refresh_keeps_files_when_names_are_blank(tmp_path, monkeypatch, inputs):
    (tmp_path / "fields.csv").write_bytes(b"saved")
    inputs["investment"]["prfInformationCarrier"] = None
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match="missing key"):
        refresh(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["fields.csv"]
    assert (tmp_path / "fields.csv").read_bytes() == b"saved"


@pytest.mark.parametrize("keep", [3, 9, 10])
def test_refresh_protects_saved_field_years(tmp_path, monkeypatch, inputs, keep):
    _offline_sources(monkeypatch, inputs)
    refresh(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    # A prefix can lose whole fields. Even an equal row count can lose a year.
    truncated = inputs["investment"].iloc[:keep].copy()
    if keep == 10:
        truncated.loc[0, "prfYear"] = 2016
    inputs["investment"] = truncated
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match="field-year.*snapshot kept"):
        refresh(tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize(
    "column,value,lost",
    [
        ("fldRecoverableOE", np.int32(0), "recoverable_mmboe_hindsight"),
        ("fldRecoverableOE", 1e-9, "recoverable_mmboe_hindsight"),
        ("fldDateOffResEstDisplay", np.nan, "reserves_as_of"),
    ],
)
def test_refresh_requires_current_reserves(
    tmp_path, monkeypatch, inputs, column, value, lost
):
    reserves = inputs["reserves"]
    reserves["fldRecoverableOE"] = reserves.fldRecoverableOE.astype(float)
    # A single published zero and a missing date are valid alongside field 7.
    reserves.loc[2, ["fldVersion", "fldRecoverableOE", "fldDateOffResEstDisplay"]] = [
        2025,
        0,
        None,
    ]
    _offline_sources(monkeypatch, inputs)
    refresh(tmp_path)
    fields = pd.read_csv(tmp_path / "fields.csv").set_index("field_id")
    assert fields.loc[8, "recoverable_mmboe_hindsight"] == 0
    assert pd.isna(fields.loc[8, "reserves_as_of"])
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    # A populated earlier edition cannot rescue a lost current measure.
    reserves.loc[0, column] = value
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match=f"{lost}.*snapshot kept"):
        refresh(tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_refresh_retains_backup_if_rollback_fails(tmp_path, monkeypatch, inputs):
    _offline_sources(monkeypatch, inputs)
    refresh(tmp_path)
    fields = tmp_path / "fields.csv"
    annual = tmp_path / "investment_yearly.csv"
    old_fields, old_annual = fields.read_bytes(), annual.read_bytes()
    inputs["investment"].loc[1, "prfInvestmentsMillNOK"] = 8
    _offline_sources(monkeypatch, inputs)
    replace = build_norway.os.replace

    def locked_after_first_replace(source, destination):
        if fields.read_bytes() != old_fields:
            raise PermissionError(f"locked {destination.name}")
        replace(source, destination)

    monkeypatch.setattr(build_norway.os, "replace", locked_after_first_replace)
    with pytest.raises(OSError) as error:
        refresh(tmp_path)
    assert annual.read_bytes() == old_annual
    assert fields.read_bytes() != old_fields
    backups = list(tmp_path.rglob("previous.csv"))
    assert len(backups) == 1
    assert str(backups[0]) in str(error.value)
    replace(backups[0], fields)
    assert fields.read_bytes() == old_fields


@pytest.mark.parametrize(
    "table,attribute",
    [
        ("production", "first_production_year"),
        ("facilities", "water_depth_m"),
        ("reserves", "recoverable_mmboe_hindsight"),
    ],
)
def test_refresh_protects_established_fields(
    tmp_path, monkeypatch, inputs, table, attribute
):
    # Three linked fields. A prefix can still populate every required column.
    inputs["investment"].loc[10] = [9, "Alpha", 2023, 1]
    for field in (8, 9):
        inputs["production"].loc[field] = [field, 2020, 1]
        inputs["facilities"].loc[field] = [field, field, "FIELD", 100, "FPSO", None]
        inputs["reserves"].loc[field] = [field, "Alpha", 2025, "31.12.2025", 1]
    full = inputs[table]
    _offline_sources(monkeypatch, inputs)
    refresh(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    inputs[table] = full.iloc[:-2]
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match=f"{attribute}.*snapshot kept"):
        refresh(tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before

    # One field may legitimately lose an observation.
    inputs[table] = full.iloc[:-1]
    _offline_sources(monkeypatch, inputs)
    refresh(tmp_path)
    fields = pd.read_csv(tmp_path / "fields.csv").set_index("field_id")
    assert fields[attribute].dropna().index.tolist() == [7, 8]


@pytest.mark.parametrize("nulls", [False, True])
def test_refresh_keeps_saved_cpi_history(tmp_path, monkeypatch, inputs, nulls):
    _offline_sources(monkeypatch, inputs)
    refresh(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    for year in range(2017, 2020):
        if nulls:
            inputs["cpi"][year] = None
        else:
            del inputs["cpi"][year]
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match="CPI.*snapshot kept"):
        refresh(tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_refresh_refuses_older_reserve_edition_only_in_place(
    tmp_path, monkeypatch, inputs
):
    _offline_sources(monkeypatch, inputs)
    refresh(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    inputs["reserves"] = inputs["reserves"].query("fldVersion == 2024")
    _offline_sources(monkeypatch, inputs)
    with pytest.raises(ValueError, match="2024.*2025.*snapshot kept"):
        refresh(tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before

    historical = tmp_path / "historical"
    refresh(historical)
    assert pd.read_csv(historical / "fields.csv").reserves_version.eq(2024).all()
