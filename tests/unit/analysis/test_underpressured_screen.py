"""Unit tests for the under-pressured screen (#710)."""

import math

import numpy as np
import pandas as pd
import pytest

from worldenergydata.analysis.underpressured_screen.observations import (
    load_observations,
    normalize_observations,
)
from worldenergydata.analysis.underpressured_screen.screen import (
    TIER_MILD,
    TIER_NORMAL,
    TIER_SEVERE,
    apply_field_tier,
    build_screen_summary,
    classify_tiers,
    earliest_per_well,
    estimate_bhp,
    rank_fields,
    run_participation_gate,
    run_screen,
    run_validation_gate,
)

BHP_SETTINGS = {"gas_sg": 0.65, "z_avg": 0.95, "t_avg_rankine": 520.0}
TIERS = {
    "hydrostatic_normal_min": 0.433,
    "mild_underpressure_min": 0.35,
    "near_vacuum_whp_psia": 50.0,
}


def make_observations(rows):
    defaults = {
        "state": "KS",
        "pressure_kind": "WHP_shut_in",
        "era": "depleted",
        "field": "HUGOTON GAS AREA",
        "source_name": "kansas_kgs_proration",
    }
    return pd.DataFrame([{**defaults, **row} for row in rows])


def _texas_wells(**columns):
    frame = pd.DataFrame(
        {
            "api14": ["a"],
            "field_name": "Synthetic",
            "test_year": 2021,
            "pressure_kind": "BHP_measured",
            "pressure_psia": 1000,
            "reference_depth_ft": 4000,
            "usable_for_virgin_pressure_proxy": True,
            **columns,
        }
    )
    normalized = normalize_observations(
        frame,
        {
            "schema": "texas_rrc_pressure_v1",
            "name": "synthetic",
            "state": "TX",
            "era": "test",
            "require_usable_proxy": True,
        },
    )
    return earliest_per_well(
        classify_tiers(estimate_bhp(normalized, BHP_SETTINGS), TIERS)
    )


@pytest.mark.parametrize(
    "flag", ["is_earliest_observation_for_well", "usable_for_virgin_pressure_proxy"]
)
def test_nullable_numeric_flags_select_severe_pressure(flag):
    wells = _texas_wells(
        api14=["a", "a", "b"], pressure_psia=[2000, 1000, 2000], **{flag: [0, 1, None]}
    )
    selected = wells.set_index("well_key").loc["a"]
    assert selected["bhp_gradient_psi_ft"] == 0.25
    assert selected["pressure_tier"] == TIER_SEVERE


@pytest.mark.parametrize(
    "column,value",
    [
        ("pressure_psia", -99),
        ("pressure_psia", 0),
        ("pressure_psia", True),
        ("reference_depth_ft", True),
        ("api14", ""),
        ("api14", "   "),
        ("api14", None),
    ],
)
def test_invalid_measurement_or_identity_cannot_pass_participation(column, value):
    wells = _texas_wells(**{column: [value]})
    gate = run_participation_gate(wells, {"required_states": {"TX": {"min_wells": 1}}})
    assert gate["states"]["TX"]["well_count"] == 0
    assert not gate["passed"]


@pytest.mark.parametrize("year", [0, 2020.5, True, "invalid", None])
def test_invalid_year_cannot_preempt_valid_history(year):
    wells = _texas_wells(
        api14=["a", "a"], test_year=[year, 2021], pressure_psia=[1000, 2000]
    )
    assert wells["test_year"].tolist() == [2021]
    assert wells["bhp_gradient_psi_ft"].tolist() == [0.5]


@pytest.mark.parametrize(
    "column,value",
    [
        ("test_year", 2021),
        ("test_year", np.int32(2021)),
        ("reference_depth_ft", 4000),
        ("reference_depth_ft", np.int32(4000)),
    ],
)
def test_categorical_year_or_depth_is_screened(column, value):
    """One-value Parquet partitions read back as categorical columns.

    1,000 psia / 4,000 ft = 0.25 psi/ft, below the 0.35 mild limit: severe.
    """
    wells = _texas_wells(**{column: pd.Categorical([value])})
    assert wells["test_year"].tolist() == [2021]
    assert wells["bhp_gradient_psi_ft"].tolist() == [0.25]
    assert wells["pressure_tier"].tolist() == [TIER_SEVERE]


@pytest.mark.parametrize("column", ["test_year", "reference_depth_ft", "pressure_psia"])
@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(True),
        np.timedelta64(2021, "D"),
        np.datetime64("2021-01-01"),
        complex(2021, 0),
        np.ma.masked,
        None,
        np.nan,
        "2021",
        "malformed",
    ],
)
def test_categorical_and_object_inputs_refuse_nonreal_values(column, value):
    assert _texas_wells(**{column: pd.Series([value], dtype=object)}).empty
    if value is not np.ma.masked:  # pandas cannot hash a masked constant
        assert _texas_wells(**{column: pd.Categorical([value])}).empty


class TestEstimateBhp:
    def test_empty_loader_output_remains_empty(self):
        observations, _ = load_observations([])
        original = observations.copy(deep=True)

        estimated = estimate_bhp(observations, BHP_SETTINGS)
        screened = classify_tiers(estimated, TIERS)

        assert screened.empty
        assert {"bhp_psia_est", "bhp_gradient_psi_ft", "bhp_method"} <= set(
            screened.columns
        )
        assert earliest_per_well(screened).empty
        pd.testing.assert_frame_equal(observations, original)

    @pytest.mark.parametrize("missing", [None, pd.NA])
    @pytest.mark.parametrize(
        "pressure_kind",
        ["BHP_measured", "WHP_shut_in", "WHP_flowing_tubing_initial_test"],
    )
    def test_all_null_pressure_is_not_evaluated(self, missing, pressure_kind):
        observations = pd.DataFrame(
            {
                "well_key": ["missing-a", "missing-b"],
                "test_year": [2024, 2024],
                "pressure_kind": pressure_kind,
                "pressure_psia": [missing, missing],
                "reference_depth_ft": [5000.0, 2800.0],
            },
            index=[17, 5],
        )
        original = observations.copy(deep=True)

        screened = classify_tiers(estimate_bhp(observations, BHP_SETTINGS), TIERS)

        pd.testing.assert_index_equal(screened.index, observations.index)
        assert screened["bhp_method"].tolist() == ["NOT_EVALUATED"] * 2
        assert screened[["bhp_psia_est", "bhp_gradient_psi_ft"]].isna().all().all()
        assert screened["pressure_tier"].tolist() == ["NOT_EVALUATED"] * 2
        assert not screened["near_vacuum"].any()
        assert earliest_per_well(screened).empty
        pd.testing.assert_frame_equal(observations, original)

    def test_object_numeric_inputs_preserve_row_alignment(self):
        """Synthetic measured BHP gives 1200 psia / 5000 ft = 0.24 psi/ft."""
        observations = pd.DataFrame(
            {
                "pressure_kind": ["BHP_measured", "BHP_measured"],
                "pressure_psia": [1200.0, None],
                "reference_depth_ft": [5000.0, 2800.0],
            },
            index=[17, 5],
            dtype=object,
        )
        original = observations.copy(deep=True)

        estimated = estimate_bhp(observations, BHP_SETTINGS)

        pd.testing.assert_index_equal(estimated.index, observations.index)
        assert estimated.loc[17, "bhp_method"] == "as_reported"
        assert estimated.loc[17, "bhp_psia_est"] == 1200.0
        assert estimated.loc[17, "bhp_gradient_psi_ft"] == 0.24
        assert estimated.loc[5, "bhp_method"] == "NOT_EVALUATED"
        assert pd.isna(estimated.loc[5, "bhp_psia_est"])
        assert pd.isna(estimated.loc[5, "bhp_gradient_psi_ft"])
        pd.testing.assert_frame_equal(observations, original)

    @pytest.mark.parametrize("column", ["reference_depth_ft", "pressure_psia"])
    @pytest.mark.parametrize("invalid", [math.inf, -math.inf, math.nan])
    @pytest.mark.parametrize(
        "pressure_kind",
        ["BHP_measured", "WHP_shut_in", "WHP_flowing_tubing_initial_test"],
    )
    def test_nonfinite_inputs_are_not_evaluated(self, column, invalid, pressure_kind):
        """Non-finite observations cannot supply a physical pressure gradient.

        Source: NumPy 2.2 manual, numpy.isfinite, definition and Notes
        (https://numpy.org/doc/2.2/reference/generated/numpy.isfinite.html).
        Both infinities and NaN are non-finite, so the expected result is
        NOT_EVALUATED, without a BHP, gradient, vacuum flag or selected well.

        Independent hand calculation for the synthetic finite control:
        reported BHP / depth = 1200 psia / 5000 ft = 0.24 psi/ft.
        There are two observations and only the control is usable, hence one
        selected well and one ranked well with a synthetic minimum of one.
        The rejected row uses a synthetic 40 psia, below the existing 50 psia
        fixture cutoff, so invalid depth must also suppress a vacuum flag.
        The existing tier settings are regression fixtures, not a validation
        of their engineering basis. No gas-column expected value is inferred.
        """
        # Synthetic inputs and counts are derived in the hand calculation above.
        control = {
            "well_key": "control",
            "test_year": 2024,
            "pressure_kind": "BHP_measured",
            "pressure_psia": 1200.0,
            "reference_depth_ft": 5000.0,
        }
        invalid_row = {
            **control,
            "well_key": "invalid",
            "pressure_kind": pressure_kind,
            "pressure_psia": 40.0,
            column: invalid,
        }
        observations = make_observations([invalid_row, control])
        original = observations.copy(deep=True)
        with np.errstate(all="raise"):
            estimated = estimate_bhp(observations, BHP_SETTINGS)
            screened = classify_tiers(estimated, TIERS)

        rejected = screened.set_index("well_key").loc["invalid"]
        assert rejected["bhp_method"] == "NOT_EVALUATED"
        assert pd.isna(rejected["bhp_psia_est"])
        assert pd.isna(rejected["bhp_gradient_psi_ft"])
        assert rejected["pressure_tier"] == "NOT_EVALUATED"
        assert not rejected["near_vacuum"]
        pd.testing.assert_frame_equal(observations, original)

        wells = earliest_per_well(screened)
        assert wells["well_key"].tolist() == ["control"]
        assert wells["bhp_gradient_psi_ft"].tolist() == [0.24]
        ranking = rank_fields(wells, {"min_wells_per_field": 1})
        assert ranking["well_count"].tolist() == [1]
        assert ranking["median_gradient_psi_ft"].tolist() == [0.24]

    def test_whp_gets_static_column_correction(self):
        obs = make_observations(
            [
                {
                    "well_key": "w1",
                    "test_year": 1997,
                    "pressure_psia": 100.0,
                    "reference_depth_ft": 2800.0,
                }
            ]
        )
        result = estimate_bhp(obs, BHP_SETTINGS)
        expected = 100.0 * math.exp(0.01875 * 0.65 * 2800.0 / (0.95 * 520.0))
        assert result["bhp_psia_est"].iloc[0] == pytest.approx(expected)
        assert result["bhp_method"].iloc[0] == "static_gas_column_avg_zt"

    def test_non_shut_in_whp_kind_passes_through_without_static_column_correction(self):
        obs = make_observations(
            [
                {
                    "well_key": "w1",
                    "test_year": 2024,
                    "pressure_psia": 100.0,
                    "reference_depth_ft": 2800.0,
                    "pressure_kind": "WHP_flowing_tubing_initial_test",
                }
            ]
        )
        result = estimate_bhp(obs, BHP_SETTINGS)
        assert result["bhp_psia_est"].iloc[0] == pytest.approx(100.0)
        assert result["bhp_method"].iloc[0] == "as_reported"

    def test_measured_bhp_passes_through(self):
        obs = make_observations(
            [
                {
                    "well_key": "w1",
                    "test_year": 1997,
                    "pressure_psia": 1200.0,
                    "reference_depth_ft": 5000.0,
                    "pressure_kind": "BHP_measured",
                }
            ]
        )
        result = estimate_bhp(obs, BHP_SETTINGS)
        assert result["bhp_psia_est"].iloc[0] == pytest.approx(1200.0)
        assert result["bhp_method"].iloc[0] == "as_reported"

    def test_no_gradient_without_depth(self):
        obs = make_observations(
            [
                {
                    "well_key": "w1",
                    "test_year": 1997,
                    "pressure_psia": 100.0,
                    "reference_depth_ft": 0.0,
                }
            ]
        )
        result = estimate_bhp(obs, BHP_SETTINGS)
        assert np.isnan(result["bhp_gradient_psi_ft"].iloc[0])


class TestClassifyTiers:
    @pytest.mark.parametrize(
        "gradient,expected",
        [
            (0.5, TIER_NORMAL),
            (0.433, TIER_NORMAL),
            (0.40, TIER_MILD),
            (0.35, TIER_MILD),
            (0.02, TIER_SEVERE),
        ],
    )
    def test_tier_boundaries(self, gradient, expected):
        frame = pd.DataFrame(
            {
                "bhp_gradient_psi_ft": [gradient],
                "pressure_kind": ["WHP_shut_in"],
                "pressure_psia": [500.0],
            }
        )
        assert classify_tiers(frame, TIERS)["pressure_tier"].iloc[0] == expected

    def test_near_vacuum_flag(self):
        frame = pd.DataFrame(
            {
                "bhp_gradient_psi_ft": [0.02, 0.02],
                "pressure_kind": ["WHP_shut_in", "BHP_measured"],
                "pressure_psia": [30.0, 30.0],
            }
        )
        result = classify_tiers(frame, TIERS)
        # only wellhead readings can assert the vacuum-operations regime
        assert bool(result["near_vacuum"].iloc[0])
        assert not bool(result["near_vacuum"].iloc[1])


class TestEarliestAndRanking:
    def _screened(self):
        obs = make_observations(
            [
                {
                    "well_key": "w1",
                    "test_year": 1999,
                    "pressure_psia": 80.0,
                    "reference_depth_ft": 2800.0,
                },
                {
                    "well_key": "w1",
                    "test_year": 1997,
                    "pressure_psia": 100.0,
                    "reference_depth_ft": 2800.0,
                },
                {
                    "well_key": "w2",
                    "test_year": 1996,
                    "pressure_psia": 90.0,
                    "reference_depth_ft": 2700.0,
                },
                {
                    "well_key": "w3",
                    "test_year": 1996,
                    "pressure_psia": 40.0,
                    "reference_depth_ft": 2750.0,
                },
                {
                    "well_key": "w4",
                    "test_year": 1998,
                    "pressure_psia": 95.0,
                    "reference_depth_ft": 2600.0,
                },
                {
                    "well_key": "w5",
                    "test_year": 1998,
                    "pressure_psia": 85.0,
                    "reference_depth_ft": 2650.0,
                },
                # a normal-pressured deep well in another field, below min_wells cutoff
                {
                    "well_key": "w6",
                    "test_year": 2000,
                    "pressure_psia": 4500.0,
                    "reference_depth_ft": 9000.0,
                    "field": "DEEP NORMAL",
                },
            ]
        )
        return classify_tiers(estimate_bhp(obs, BHP_SETTINGS), TIERS)

    def test_earliest_observation_selected(self):
        wells = earliest_per_well(self._screened())
        w1 = wells[wells["well_key"] == "w1"]
        assert int(w1["test_year"].iloc[0]) == 1997

    def test_field_ranking_and_tier(self):
        wells = earliest_per_well(self._screened())
        ranking = apply_field_tier(
            rank_fields(wells, {"min_wells_per_field": 5}), TIERS
        )
        assert list(ranking["field"]) == ["HUGOTON GAS AREA"]
        row = ranking.iloc[0]
        assert row["well_count"] == 5
        assert row["field_tier"] == TIER_SEVERE
        assert row["near_vacuum_wells"] == 1  # w3 at 40 psia

    def test_min_wells_cutoff_drops_small_fields(self):
        wells = earliest_per_well(self._screened())
        ranking = rank_fields(wells, {"min_wells_per_field": 5})
        assert "DEEP NORMAL" not in set(ranking["field"])

    def test_earliest_per_well_uses_texas_api14_well_key(self):
        obs = make_observations(
            [
                {
                    "well_key": "42127373050000",
                    "state": "TX",
                    "test_year": 2018,
                    "pressure_psia": 1000.0,
                    "reference_depth_ft": 7000.0,
                    "source_name": "texas_rrc_completion_packets",
                },
                {
                    "well_key": "42127373050000",
                    "state": "TX",
                    "test_year": 2017,
                    "pressure_psia": 900.0,
                    "reference_depth_ft": 7000.0,
                    "source_name": "texas_rrc_completion_packets",
                },
            ]
        )
        wells = earliest_per_well(
            classify_tiers(estimate_bhp(obs, BHP_SETTINGS), TIERS)
        )
        assert len(wells) == 1
        assert int(wells.loc[0, "test_year"]) == 2017

    def test_earliest_per_well_uses_source_priority_for_same_year_ties(self):
        obs = make_observations(
            [
                {
                    "well_key": "42127373050000",
                    "state": "TX",
                    "test_year": 2017,
                    "pressure_psia": 1046.7,
                    "reference_depth_ft": 15150.5,
                    "screen_observation_priority": 1,
                },
                {
                    "well_key": "42127373050000",
                    "state": "TX",
                    "test_year": 2017,
                    "pressure_psia": 1046.7,
                    "reference_depth_ft": 7394.0,
                    "screen_observation_priority": 0,
                },
            ]
        )

        wells = earliest_per_well(
            classify_tiers(estimate_bhp(obs, BHP_SETTINGS), TIERS)
        )

        assert len(wells) == 1
        assert wells.loc[0, "reference_depth_ft"] == 7394.0


class TestValidationGate:
    def _ranking(self, tier):
        return pd.DataFrame(
            {
                "field": ["HUGOTON GAS AREA", "PANOMA GAS AREA", "OTHER"],
                "well_count": [100, 50, 10],
                "field_tier": [tier, tier, TIER_NORMAL],
            }
        )

    def test_gate_passes_on_analog_recovery(self):
        gate = run_validation_gate(
            self._ranking(TIER_SEVERE),
            {
                "required_fields_in_top10": ["HUGOTON GAS AREA", "PANOMA GAS AREA"],
                "required_tier": TIER_SEVERE,
            },
        )
        assert gate["passed"]

    def test_gate_fails_on_wrong_tier(self):
        gate = run_validation_gate(
            self._ranking(TIER_NORMAL),
            {
                "required_fields_in_top10": ["HUGOTON GAS AREA", "PANOMA GAS AREA"],
                "required_tier": TIER_SEVERE,
            },
        )
        assert not gate["passed"]

    def test_gate_fails_on_missing_field(self):
        ranking = self._ranking(TIER_SEVERE)
        ranking = ranking[ranking["field"] != "PANOMA GAS AREA"]
        gate = run_validation_gate(
            ranking,
            {
                "required_fields_in_top10": ["HUGOTON GAS AREA", "PANOMA GAS AREA"],
                "required_tier": TIER_SEVERE,
            },
        )
        assert not gate["passed"]


class TestSummaryAndParticipationGate:
    def test_summary_reports_state_source_and_era_counts(self):
        wells = pd.DataFrame(
            {
                "well_key": ["ks-1", "tx-1", "ok-1", "co-1"],
                "state": ["KS", "TX", "OK", "CO"],
                "source_name": [
                    "kansas_kgs_proration",
                    "texas_rrc_completion_packets",
                    "oklahoma_occ_completions",
                    "colorado_ecmc_production",
                ],
                "era": [
                    "depleted",
                    "completion_packet_screening",
                    "completion_test_2010_present",
                    "production_report_late_life",
                ],
                "pressure_tier": [TIER_SEVERE, TIER_MILD, TIER_MILD, TIER_SEVERE],
                "near_vacuum": [False, False, False, False],
                "bhp_gradient_psi_ft": [0.03, 0.40, 0.39, 0.05],
            }
        )
        ranking = pd.DataFrame({"field": ["HUGOTON GAS AREA", "BRISCOE RANCH"]})

        summary = build_screen_summary(
            wells,
            ranking,
            {"passed": True},
            {"passed": True},
            {
                "input_row_counts": {
                    "kansas_kgs_proration": 2,
                    "texas_rrc_completion_packets": 3,
                    "oklahoma_occ_completions": 4,
                    "colorado_ecmc_production": 5,
                },
                "loaded_row_counts": {
                    "kansas_kgs_proration": 1,
                    "texas_rrc_completion_packets": 1,
                    "oklahoma_occ_completions": 1,
                    "colorado_ecmc_production": 1,
                },
                "source_warnings": {"texas_rrc_completion_packets": ["warning"]},
            },
        )

        assert summary["state_counts"] == {"KS": 1, "TX": 1, "OK": 1, "CO": 1}
        assert summary["source_counts"] == {
            "kansas_kgs_proration": 1,
            "texas_rrc_completion_packets": 1,
            "oklahoma_occ_completions": 1,
            "colorado_ecmc_production": 1,
        }
        assert summary["era_note"] == [
            "completion_packet_screening",
            "completion_test_2010_present",
            "depleted",
            "production_report_late_life",
        ]
        assert summary["source_warnings"] == {
            "texas_rrc_completion_packets": ["warning"]
        }

    def test_participation_gate_requires_state_well_count(self):
        wells = pd.DataFrame(
            {
                "well_key": ["ks-1", "tx-1"],
                "state": ["KS", "TX"],
            }
        )

        gate = run_participation_gate(
            wells,
            {"required_states": {"TX": {"min_wells": 1}}},
        )

        assert gate["passed"]
        assert gate["states"]["TX"]["well_count"] == 1

    def test_participation_gate_fails_when_state_missing(self):
        wells = pd.DataFrame({"well_key": ["ks-1"], "state": ["KS"]})

        gate = run_participation_gate(
            wells,
            {"required_states": {"TX": {"min_wells": 1}}},
        )

        assert not gate["passed"]
        assert gate["states"]["TX"]["well_count"] == 0

    def test_participation_gate_tracks_colorado_state_entry(self):
        wells = pd.DataFrame(
            {
                "well_key": ["ks-1", "co-1"],
                "state": ["KS", "CO"],
            }
        )

        gate = run_participation_gate(
            wells,
            {"required_states": {"CO": {"min_wells": 1}}},
        )

        assert gate["passed"]
        assert gate["states"]["CO"] == {
            "well_count": 1,
            "min_wells": 1,
            "passed": True,
        }

    def test_screen_outputs_are_parquet_safe_with_mixed_optional_metadata(
        self, tmp_path
    ):
        first = make_observations(
            [
                {
                    "well_key": "ks-1",
                    "test_year": 2020,
                    "pressure_psia": 100.0,
                    "reference_depth_ft": 2800.0,
                    "test_date": pd.Timestamp("2020-01-01"),
                }
            ]
        )
        second = make_observations(
            [
                {
                    "well_key": "ok-1",
                    "state": "OK",
                    "test_year": 2021,
                    "pressure_psia": 120.0,
                    "reference_depth_ft": 3200.0,
                    "test_date": "2021-01-01",
                    "source_name": "oklahoma_occ_completions",
                    "era": "completion_test_2010_present",
                }
            ]
        )
        first_path = tmp_path / "first.parquet"
        second_path = tmp_path / "second.parquet"
        first.to_parquet(first_path)
        second.to_parquet(second_path)
        config_path = tmp_path / "screen.yml"
        output_dir = tmp_path / "out"
        config_path.write_text(
            f"""
inputs:
  - name: kansas_kgs_proration
    path: {first_path}
    schema: screen_v1
    era: depleted
  - name: oklahoma_occ_completions
    path: {second_path}
    schema: screen_v1
    era: completion_test_2010_present
bhp_estimate:
  gas_sg: 0.65
  z_avg: 0.95
  t_avg_rankine: 520.0
tiers:
  hydrostatic_normal_min: 0.433
  mild_underpressure_min: 0.35
  near_vacuum_whp_psia: 50.0
field_ranking:
  min_wells_per_field: 1
validation_gate:
  required_fields_in_top10: []
  required_tier: severely_underpressured
participation_gate:
  required_states:
    KS:
      min_wells: 1
    OK:
      min_wells: 1
output:
  base_dir: {output_dir}
""",
            encoding="utf-8",
        )

        summary = run_screen(config_path)

        assert summary["state_counts"] == {"KS": 1, "OK": 1}
        assert (
            pd.read_parquet(output_dir / "well_screen_earliest.parquet").shape[0] == 2
        )


def _observation(**changes):
    return (
        dict(
            well_key="w1",
            field="A",
            test_year=2024,
            screen_observation_priority=0,
            pressure_kind="BHP_measured",
            pressure_psia=1200,
            reference_depth_ft=5000,
        )
        | changes
    )


def _selected(*rows):
    return earliest_per_well(
        classify_tiers(estimate_bhp(make_observations(rows), BHP_SETTINGS), TIERS)
    )


def _severe_gate(wells):
    ranking = rank_fields(wells, {"min_wells_per_field": 1})
    gate = {"required_fields_in_top10": ["A"], "required_tier": TIER_SEVERE}
    return run_validation_gate(apply_field_tier(ranking, TIERS), gate)


@pytest.mark.parametrize(
    "december,january",
    [
        ("2024-12-01", pd.Timestamp("2024-01-01")),
        (20241201, "2024-01-01"),
        ("2024-12-01", "Mon, 1 Jan 2024 10:00:00 -0600 (CST)"),
        ("2024-12-01", np.int64(20240101)),
    ],
)
def test_first_date_within_year_and_priority_decides_gate(december, january):
    wells = _selected(
        _observation(test_date=december),
        _observation(test_date=january, pressure_psia=2500),
    )
    assert wells.loc[0, "bhp_gradient_psi_ft"] == 0.5
    assert not _severe_gate(wells)["passed"]


def test_zone_comment_cannot_override_numeric_offset():
    # 10:00 at -0600 is 16:00 UTC, after the 15:30 UTC test.
    wells = _selected(
        _observation(test_date="Mon, 1 Jul 2024 10:00:00 -0600 (UTC)"),
        _observation(test_date="2024-07-01T15:30:00Z", pressure_psia=2500),
    )
    assert wells.loc[0, "bhp_gradient_psi_ft"] == 0.50
    assert not _severe_gate(wells)["passed"]


@pytest.mark.parametrize("missing", [None, np.nan])
def test_missing_numeric_date_cannot_flip_severe_gate(missing):
    wells = _selected(
        _observation(test_date=20241201),
        _observation(test_date=np.int32(20240101), pressure_psia=2500),
        _observation(test_date=missing, pressure_psia=2500),
    )
    assert wells.loc[0, "bhp_gradient_psi_ft"] == 0.5
    assert not _severe_gate(wells)["passed"]


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        None,
        np.nan,
        np.timedelta64(20240101, "D"),
        complex(20240101, 0),
        20240101.5,
        20240230,
        "2024",
        "12:34",
        "malformed",
    ],
    ids=repr,
)
def test_invalid_date_sorts_after_complete_date(invalid):
    wells = _selected(
        _observation(test_date=invalid),
        _observation(test_date="2024-12-01", pressure_psia=2500),
    )
    assert wells.loc[0, "bhp_gradient_psi_ft"] == 0.5


@pytest.mark.parametrize(
    "offset",
    [
        "-05:60",
        "-05:90",
        "+0560",
        "-05:060",
        "+24:00",
        "Z-06:00",
        "+00:00-06:00",
        "-05:60-06:00",
    ],
)
def test_malformed_offset_cannot_pass_severe_gate(offset):
    """Hand calculation: 1200 / 5000 = 0.24 and 2500 / 5000 = 0.50 psi/ft."""
    wells = _selected(
        _observation(test_date=f"2024-01-01T10:00:00{offset}"),
        _observation(test_date=20241201, pressure_psia=2500),
    )
    assert wells.loc[0, "bhp_gradient_psi_ft"] == 0.5
    assert not _severe_gate(wells)["passed"]


@pytest.mark.parametrize("offset", ["-05", "-0500", "-05:59", "-06:00"])
def test_valid_offset_keeps_january_first(offset):
    wells = _selected(
        _observation(test_date=f"2024-01-01T10:00:00{offset}"),
        _observation(test_date=20241201, pressure_psia=2500),
    )
    assert wells.loc[0, "bhp_gradient_psi_ft"] == 0.24


def test_all_missing_dates_keep_earliest_year():
    wells = _selected(
        _observation(test_date=None),
        _observation(test_date=np.nan, test_year=np.int32(2023), pressure_psia=2500),
    )
    assert wells["test_year"].tolist() == [2023]


def test_unmatched_observation_cannot_borrow_later_field():
    wells = _selected(
        _observation(test_year=2023, field=None), _observation(pressure_psia=2500)
    )
    assert pd.isna(wells.loc[0, "field"])
    assert not _severe_gate(wells)["fields"]["A"]["in_top10"]


def test_padded_shut_in_kind_gets_correction_and_vacuum_check():
    wells = _selected(
        _observation(pressure_kind="WHP_shut_in ", pressure_psia=2000),
        _observation(well_key="w2", pressure_kind=" WHP_shut_in", pressure_psia=30),
    )
    assert wells.loc[0, "bhp_psia_est"] == pytest.approx(2262.57, abs=0.01)
    assert wells.loc[0, "pressure_tier"] == TIER_NORMAL
    assert wells.loc[1, "near_vacuum"]


@pytest.mark.parametrize("kind", [None, "unknown"])
def test_unrecognized_pressure_kind_is_ineligible(kind):
    assert _selected(_observation(pressure_kind=kind)).empty


@pytest.mark.parametrize("pressure", [-10, 0, True, np.bool_(True), "100", "unknown"])
def test_invalid_absolute_pressure_is_ineligible(pressure):
    assert _selected(_observation(pressure_psia=pressure)).empty


@pytest.mark.parametrize(
    "key,value", [("z_avg", 0), ("gas_sg", -1), ("t_avg_rankine", np.inf)]
)
def test_invalid_gas_settings_are_rejected(key, value):
    obs = make_observations([_observation(pressure_kind="WHP_shut_in")])
    with pytest.raises(ValueError, match=key):
        estimate_bhp(obs, BHP_SETTINGS | {key: value})


def test_nonfinite_gas_estimate_is_ineligible():
    obs = make_observations([_observation(pressure_kind="WHP_shut_in")])
    estimated = estimate_bhp(obs, BHP_SETTINGS | {"z_avg": 0.0001})
    assert estimated.loc[0, "bhp_method"] == "NOT_EVALUATED"
    assert earliest_per_well(estimated).empty


@pytest.mark.parametrize("mild", [np.nan, 0, 0.433, 0.5])
def test_invalid_gradient_thresholds_rejected_at_both_levels(mild):
    tiers = TIERS | {"mild_underpressure_min": mild}
    with pytest.raises(ValueError):
        classify_tiers(
            estimate_bhp(make_observations([_observation()]), BHP_SETTINGS), tiers
        )
    with pytest.raises(ValueError):
        apply_field_tier(pd.DataFrame({"median_gradient_psi_ft": [0.4]}), tiers)


@pytest.mark.parametrize("minimum", [0.5, False, True])
def test_participation_requires_integer_minimum(minimum):
    with pytest.raises(ValueError, match="min_wells"):
        run_participation_gate(
            _selected(_observation()),
            {"required_states": {"TX": {"min_wells": minimum}}},
        )


@pytest.mark.parametrize("key", ["", "   "])
def test_blank_keys_cannot_satisfy_participation(key):
    gate = {"required_states": {"KS": {"min_wells": 1}}}
    wells = _selected(_observation(well_key=key))
    assert wells.empty
    assert not run_participation_gate(
        make_observations([_observation(well_key=key)]), gate
    )["passed"]
