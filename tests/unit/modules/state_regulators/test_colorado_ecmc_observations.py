"""Tests for Colorado ECMC curated pressure observations (#745)."""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.modules.state_regulators.colorado_ecmc.parsers import (
    build_pressure_observations,
    build_quality_stats,
    read_production_csv,
)

SETTINGS = {
    "atmospheric_psi": 14.7,
    "test_type": "ECMC Form 7 monthly production report",
    "gradient_method": "production_wellhead_pressure_over_wells_tvd_screening_only",
    "pressure_priority": ["GasPressureTubing", "GasPressureCasing"],
    "min_test_year": 1999,
    "max_test_year": 2026,
}


def test_build_pressure_observations_maps_gas_pressures_and_adds_atmosphere():
    production = _production_rows(
        [
            {
                "api12": "051233249800",
                "api10": "0512332498",
                "facility_id": "420193",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
                "well_name": "WATTENBERG TEST",
                "formation_code": "J SAND",
                "gas_pressure_tubing_psig": 85,
                "gas_pressure_casing_psig": 120,
            }
        ]
    )
    wells = _wells()

    observations = build_pressure_observations(production, wells, SETTINGS)

    assert list(observations["pressure_kind"]) == [
        "WHP_flowing_tubing",
        "WHP_casing",
    ]
    assert list(observations["pressure_psig_reported"]) == [85, 120]
    assert list(observations["pressure_psia"]) == [
        pytest.approx(99.7),
        pytest.approx(134.7),
    ]
    assert set(observations["state"]) == {"CO"}
    assert set(observations["field"]) == {"WATTENBERG"}
    assert set(observations["reference_depth_ft"]) == {7994}
    assert set(observations["reference_depth_source"]) == {"Max_TVD"}


def test_water_pressure_columns_are_counted_but_excluded_from_curated_screen_rows():
    production = _production_rows(
        [
            {
                "api12": "051233249800",
                "api10": "0512332498",
                "facility_id": "420193",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
                "water_pressure_tubing_psig": 55,
                "water_pressure_casing_psig": 65,
            }
        ]
    )
    wells = _wells()

    observations = build_pressure_observations(production, wells, SETTINGS)
    quality = build_quality_stats(production, wells, observations, SETTINGS)

    assert observations.empty
    assert quality["water_pressure_candidate_count"] == 2
    assert quality["gas_pressure_candidate_count"] == 0
    assert quality["curated_count"] == 0
    assert quality["source_warnings"] == []


def test_quality_warns_when_configured_sources_have_no_positive_pressure_values():
    production = _production_rows(
        [
            {
                "api12": "051233249800",
                "api10": "0512332498",
                "facility_id": "420193",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
            }
        ]
    )
    wells = _wells()

    observations = build_pressure_observations(production, wells, SETTINGS)
    quality = build_quality_stats(production, wells, observations, SETTINGS)

    assert observations.empty
    assert quality["source_warnings"] == [
        "no_positive_pressure_values:GasPressureTubing,GasPressureCasing,"
        "WaterPressureTubing,WaterPressureCasing"
    ]


def test_reference_depth_prefers_tvd_then_md_and_requires_positive_depth():
    production = _production_rows(
        [
            {
                "api12": "051233249800",
                "api10": "0512332498",
                "facility_id": "420193",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
                "gas_pressure_tubing_psig": 85,
            },
            {
                "api12": "051233249801",
                "api10": "0512332498",
                "facility_id": "420194",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
                "gas_pressure_tubing_psig": 90,
            },
            {
                "api12": "051233249802",
                "api10": "0512332498",
                "facility_id": "420195",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
                "gas_pressure_tubing_psig": 95,
            },
        ]
    )
    wells = pd.DataFrame(
        [
            _well("051233249800", "420193", max_tvd_ft=7994, max_md_ft=8150),
            _well("051233249801", "420194", max_tvd_ft=None, max_md_ft=9100),
            _well("051233249802", "420195", max_tvd_ft=None, max_md_ft=None),
        ]
    )

    observations = build_pressure_observations(production, wells, SETTINGS)
    quality = build_quality_stats(production, wells, observations, SETTINGS)

    assert list(observations["well_key"]) == ["051233249800", "051233249801"]
    assert list(observations["reference_depth_ft"]) == [7994, 9100]
    assert list(observations["reference_depth_source"]) == ["Max_TVD", "Max_MD"]
    assert quality["filtered_missing_depth_count"] == 1


def test_facility_id_fallback_join_fills_wells_metadata_when_api_misses():
    production = _production_rows(
        [
            {
                "api12": "059990000000",
                "api10": "0599900000",
                "facility_id": "420193",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
                "gas_pressure_tubing_psig": 85,
            }
        ]
    )
    wells = _wells()

    observations = build_pressure_observations(production, wells, SETTINGS)

    assert len(observations) == 1
    assert observations.loc[0, "field"] == "WATTENBERG"
    assert observations.loc[0, "reference_depth_ft"] == 7994
    assert observations.loc[0, "reference_depth_source"] == "Max_TVD"


def test_earliest_flags_use_report_date_then_pressure_priority():
    production = _production_rows(
        [
            {
                "api12": "051233249800",
                "api10": "0512332498",
                "facility_id": "420193",
                "report_year": 2025,
                "report_month": 2,
                "test_date": "2025-02-28",
                "gas_pressure_tubing_psig": 80,
            },
            {
                "api12": "051233249800",
                "api10": "0512332498",
                "facility_id": "420193",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
                "gas_pressure_tubing_psig": 85,
                "gas_pressure_casing_psig": 120,
            },
        ]
    )
    wells = _wells()

    observations = build_pressure_observations(production, wells, SETTINGS)

    assert list(observations["pressure_kind"]) == [
        "WHP_flowing_tubing",
        "WHP_casing",
        "WHP_flowing_tubing",
    ]
    assert list(observations["is_earliest_observation"]) == [True, False, False]
    assert list(observations["screen_observation_priority"]) == [0, 1, 1]


def test_duplicate_annual_and_monthly_pressure_rows_are_dropped():
    production = _production_rows(
        [
            {
                "source_name": "production_2025",
                "doc_num": 42,
                "api12": "051233249800",
                "api10": "0512332498",
                "facility_id": "420193",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
                "gas_pressure_tubing_psig": 85,
            },
            {
                "source_name": "production_monthly",
                "doc_num": 42,
                "api12": "051233249800",
                "api10": "0512332498",
                "facility_id": "420193",
                "report_year": 2025,
                "report_month": 1,
                "test_date": "2025-01-31",
                "gas_pressure_tubing_psig": 85,
            },
        ]
    )
    wells = _wells()

    observations = build_pressure_observations(production, wells, SETTINGS)
    quality = build_quality_stats(production, wells, observations, SETTINGS)

    assert len(observations) == 1
    assert quality["dropped_duplicate_pressure_observation_count"] == 1


def _production_rows(rows):
    defaults = {
        "source_name": "production_2025",
        "doc_num": 1,
        "api12": "051233249800",
        "api10": "0512332498",
        "facility_id": "420193",
        "report_year": 2025,
        "report_month": 1,
        "test_date": pd.Timestamp("2025-01-31"),
        "well_name": "WATTENBERG TEST",
        "formation_code": "J SAND",
        "gas_pressure_tubing_psig": None,
        "gas_pressure_casing_psig": None,
        "water_pressure_tubing_psig": None,
        "water_pressure_casing_psig": None,
        "gas_mcf": None,
        "days_produced": None,
    }
    return pd.DataFrame([{**defaults, **row} for row in rows])


def _well(api12, facility_id, max_tvd_ft=7994, max_md_ft=8150):
    return {
        "api12": api12,
        "api10": api12[:10],
        "facility_id": facility_id,
        "field": "WATTENBERG",
        "max_tvd_ft": max_tvd_ft,
        "max_md_ft": max_md_ft,
        "latitude": 40.123,
        "longitude": -104.456,
    }


def _wells():
    return pd.DataFrame([_well("051233249800", "420193")])


def test_depth_match_uses_both_identifiers_in_either_order():
    production = _production_rows([{"gas_pressure_tubing_psig": 85}])
    wells = pd.DataFrame(
        [
            _well("051233249800", "420194", 4000),
            _well("051233249800", "420193", 8000),
        ]
    )
    for order in (wells, wells.iloc[::-1]):
        rows = build_pressure_observations(production, order, SETTINGS)
        assert rows["gradient_psi_ft"].item() == pytest.approx(99.7 / 8000)


@pytest.mark.parametrize(
    "other_api,other_facility",
    [
        ("051233249800", "420193"),
        ("051233249800", "420194"),
        ("051233249801", "420193"),
    ],
)
def test_ambiguous_well_does_not_supply_a_depth(other_api, other_facility):
    production = _production_rows([{"gas_pressure_tubing_psig": 85}])
    wells = pd.DataFrame(
        [
            _well(other_api, other_facility, 4000),
            _well(other_api, other_facility, 8000),
        ]
    )
    assert build_pressure_observations(production, wells, SETTINGS).empty


@pytest.mark.parametrize("tvd,md", [(8000, 0), (8000, 7999), (8080, 8000)])
def test_tvd_survives_zero_or_rounded_measured_depth(tvd, md):
    production = _production_rows([{"gas_pressure_tubing_psig": 85}])
    wells = _wells().assign(max_tvd_ft=tvd, max_md_ft=md)
    rows = build_pressure_observations(production, wells, SETTINGS)

    assert rows["reference_depth_source"].item() == "Max_TVD"
    assert rows["gradient_psi_ft"].item() == pytest.approx(99.7 / tvd)
    quality = build_quality_stats(production, wells, rows, SETTINGS)
    assert quality["filtered_missing_depth_count"] == 0


@pytest.mark.parametrize(
    "tvd,md",
    [
        (8081, 8000),
        (12000, 8000),
        (float("inf"), 8000),
        (None, float("inf")),
        (8000, float("inf")),
    ],
)
def test_invalid_depth_pair_produces_no_gradient(tvd, md):
    production = _production_rows([{"gas_pressure_tubing_psig": 85}])
    wells = _wells().assign(max_tvd_ft=tvd, max_md_ft=md)
    assert build_pressure_observations(production, wells, SETTINGS).empty


@pytest.mark.parametrize("value", [-20, 0, True, float("nan"), float("inf"), "14.7"])
def test_invalid_atmospheric_pressure_is_rejected(value):
    production = _production_rows([{"gas_pressure_tubing_psig": 85}])
    with pytest.raises(ValueError, match="atmospheric_psi"):
        build_pressure_observations(
            production, _wells(), dict(SETTINGS, atmospheric_psi=value)
        )


@pytest.mark.parametrize(
    "month,pressure",
    [
        (1, "True"),
        (1, "inf"),
        (0, 85),
        (13, 85),
        ("", 85),
        ("x", 85),
        (1.5, 85),
        ("True", 85),
    ],
)
def test_invalid_csv_pressure_or_month_is_never_ranked(tmp_path, month, pressure):
    path = tmp_path / "production.csv"
    path.write_text(
        "DocNum,ReportMonth,ReportYear,FacilityId,ApiCountyCode,ApiSequenceNumber,"
        "ApiSidetrack,GasPressureTubing,GasPressureCasing,WaterPressureTubing,WaterPressureCasing\n"
        f"1,{month},2025,420193,123,32498,0,{pressure},,,\n"
    )
    production = read_production_csv(path, {})
    assert build_pressure_observations(production, _wells(), SETTINGS).empty


def test_distinct_formations_keep_their_production():
    production = _production_rows(
        [
            {"gas_pressure_tubing_psig": 85, "formation_code": "NBRR", "gas_mcf": 120},
            {"gas_pressure_tubing_psig": 85, "formation_code": "JSND", "gas_mcf": 60},
        ]
    )
    rows = build_pressure_observations(production, _wells(), SETTINGS)
    assert rows.set_index("formation_code")["gas_mcf"].to_dict() == {
        "NBRR": 120,
        "JSND": 60,
    }


def test_conflicting_single_identifier_matches_are_ambiguous():
    production = _production_rows([{"gas_pressure_tubing_psig": 85}])
    wells = pd.DataFrame(
        [
            _well("051233249800", "420194", 4000),
            _well("051233249801", "420193", 8000),
        ]
    )
    assert build_pressure_observations(production, wells, SETTINGS).empty


@pytest.mark.parametrize(
    "missing,expected", [("max_tvd_ft", 8150), ("max_md_ft", 7994)]
)
def test_nullable_missing_depth_keeps_the_available_depth(missing, expected):
    production = _production_rows([{"gas_pressure_tubing_psig": 85}])
    wells = _wells().astype({"max_tvd_ft": "Float64", "max_md_ft": "Float64"})
    wells.loc[0, missing] = pd.NA
    rows = build_pressure_observations(production, wells, SETTINGS)
    assert rows["reference_depth_ft"].item() == expected


def test_missing_facility_uses_only_a_unique_api():
    production = _production_rows([{"gas_pressure_tubing_psig": 85}]).assign(
        facility_id=np.nan
    )
    for frame in (production, production.drop(columns="facility_id")):
        rows = build_pressure_observations(frame, _wells(), SETTINGS)
        assert rows["reference_depth_ft"].item() == 7994
        wells = pd.concat(
            [_wells(), _wells().assign(facility_id=None, max_tvd_ft=4000)]
        )
        assert build_pressure_observations(frame, wells, SETTINGS).empty


@pytest.mark.parametrize("facility", [420193, np.int32(420193), 420193.0])
def test_numeric_facility_resolves_a_shared_api(facility):
    production = _production_rows([{"gas_pressure_tubing_psig": np.int32(85)}]).assign(
        facility_id=facility, report_month=np.int32(1), report_year=np.int32(2025)
    )
    wells = pd.concat(
        [_wells(), _wells().assign(facility_id="420194", max_tvd_ft=4000)]
    )
    rows = build_pressure_observations(production, wells, SETTINGS)
    assert rows["reference_depth_ft"].item() == 7994
    assert rows["gradient_psi_ft"].item() == pytest.approx(99.7 / 7994)


@pytest.mark.parametrize("side", ["production", "wells"])
def test_invalid_facility_cannot_select_a_well_or_trigger_fallback(side):
    invalid = [
        np.datetime64("2025"),
        True,
        np.bool_(True),
        np.ma.masked,
        np.timedelta64(2025, "ns"),
        2025 + 0j,
        "2025x",
        ".0",
        2025.5,
    ]
    # A year-resolution datetime looks exactly like the other side's facility
    # when converted to text. Give each pair a unique API to exercise fallback.
    production = _production_rows(
        [
            {
                "api12": f"0512332498{i:02}",
                "facility_id": str(2025 + i),
                "gas_pressure_tubing_psig": 85,
            }
            for i in range(len(invalid))
        ]
    )
    wells = pd.DataFrame(
        [_well(row.api12, row.facility_id) for row in production.itertuples()]
    )
    target = production if side == "production" else wells
    target["facility_id"] = pd.Series(invalid, dtype=object)
    assert build_pressure_observations(production, wells, SETTINGS).empty


@pytest.mark.parametrize(
    "value", ["12:34:56", 0, "2025-01", "2025-02-01", "2024-01-31", "2025-01-32"]
)
def test_only_complete_dates_in_the_report_period_are_ranked(value):
    production = _production_rows(
        [{"gas_pressure_tubing_psig": 85, "test_date": value}]
    )
    assert build_pressure_observations(production, _wells(), SETTINGS).empty


def test_invalid_measurements_cannot_become_observations():
    bad = [
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "ns"),
        np.datetime64("2025-01-01"),
        np.datetime64("2025"),
        1 + 2j,
        "not a number",
    ]
    production = _production_rows([{"gas_pressure_tubing_psig": 85}] * len(bad))
    for column in ("report_month", "report_year", "gas_pressure_tubing_psig"):
        frame = production.assign(**{column: pd.Series(bad, dtype=object)})
        assert build_pressure_observations(frame, _wells(), SETTINGS).empty
    for value in bad:
        with pytest.raises(ValueError, match="atmospheric_psi"):
            build_pressure_observations(
                production, _wells(), dict(SETTINGS, atmospheric_psi=value)
            )


def test_non_numeric_depths_are_not_used_as_feet():
    production = _production_rows([{"gas_pressure_tubing_psig": 85}])
    for value in (
        True,
        np.bool_(True),
        np.timedelta64(1, "ns"),
        np.datetime64("2025-01-01"),
        np.datetime64("2025"),
        np.ma.masked,
        12 + 3j,
        "bad",
    ):
        wells = _wells().assign(max_tvd_ft=value, max_md_ft=None)
        assert build_pressure_observations(production, wells, SETTINGS).empty


def test_mixed_calendar_dates_preserve_only_the_dated_rows():
    production = _production_rows(
        [
            {"test_date": value, "gas_pressure_tubing_psig": 85}
            for value in ("2025-01-02", "12:34:56", "2025-01-03T04:05:06")
        ]
    )
    rows = build_pressure_observations(production, _wells(), SETTINGS)
    assert rows["test_date"].tolist() == [
        pd.Timestamp("2025-01-02"),
        pd.Timestamp("2025-01-03 04:05:06"),
    ]
    assert rows["is_earliest_observation"].tolist() == [True, False]
