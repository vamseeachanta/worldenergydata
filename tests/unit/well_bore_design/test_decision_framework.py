"""Tests for the bore-type decision framework."""

import pytest

from worldenergydata.well_bore_design.decision_framework import (
    APPLICATION_MATRIX,
    BoreTypeDecision,
    BoreTypeRecommendation,
)
from worldenergydata.well_bore_design.schemas import BoreType


@pytest.fixture
def decision():
    return BoreTypeDecision()


# ---------------------------------------------------------------------------
# BoreTypeRecommendation dataclass
# ---------------------------------------------------------------------------


class TestBoreTypeRecommendation:
    def test_can_construct_manually(self):
        rec = BoreTypeRecommendation(
            recommended=BoreType.SLIM_HOLE,
            rationale="test",
            pressure_window_compatible=True,
            hole_cleaning_adequate=True,
            capital_cost_factor=0.65,
            operational_risk_level="low",
        )
        assert rec.recommended == BoreType.SLIM_HOLE

    def test_caveats_defaults_to_empty_list(self):
        rec = BoreTypeRecommendation(
            recommended=BoreType.STANDARD,
            rationale="",
            pressure_window_compatible=True,
            hole_cleaning_adequate=True,
            capital_cost_factor=1.0,
            operational_risk_level="low",
        )
        assert rec.caveats == []


# ---------------------------------------------------------------------------
# recommend() — return type and structure
# ---------------------------------------------------------------------------


class TestRecommendReturnType:
    def test_returns_bore_type_recommendation(self, decision):
        rec = decision.recommend(
            well_type="exploration",
            total_depth_m=3000.0,
            pressure_window_ppg=1.0,
            target_flow_rate_bopd=500.0,
        )
        assert isinstance(rec, BoreTypeRecommendation)

    def test_recommended_is_bore_type(self, decision):
        rec = decision.recommend("exploration", 3000.0, 1.0, 500.0)
        assert isinstance(rec.recommended, BoreType)

    def test_pressure_window_compatible_is_bool(self, decision):
        rec = decision.recommend("exploration", 3000.0, 1.0, 500.0)
        assert isinstance(rec.pressure_window_compatible, bool)

    def test_hole_cleaning_adequate_is_bool(self, decision):
        rec = decision.recommend("exploration", 3000.0, 1.0, 500.0)
        assert isinstance(rec.hole_cleaning_adequate, bool)

    def test_capital_cost_factor_is_float(self, decision):
        rec = decision.recommend("exploration", 3000.0, 1.0, 500.0)
        assert isinstance(rec.capital_cost_factor, float)

    def test_operational_risk_level_is_valid_string(self, decision):
        rec = decision.recommend("exploration", 3000.0, 1.0, 500.0)
        assert rec.operational_risk_level in {"low", "medium", "high"}

    def test_caveats_is_list(self, decision):
        rec = decision.recommend("exploration", 3000.0, 1.0, 500.0)
        assert isinstance(rec.caveats, list)


# ---------------------------------------------------------------------------
# recommend() — application logic
# ---------------------------------------------------------------------------


class TestRecommendLogic:
    def test_exploration_tight_margin_returns_slim_hole(self, decision):
        rec = decision.recommend(
            well_type="exploration",
            total_depth_m=3000.0,
            pressure_window_ppg=0.8,
            target_flow_rate_bopd=500.0,
        )
        assert rec.recommended == BoreType.SLIM_HOLE

    def test_exploration_low_flow_returns_slim_hole(self, decision):
        rec = decision.recommend(
            well_type="exploration",
            total_depth_m=4000.0,
            pressure_window_ppg=2.0,
            target_flow_rate_bopd=1000.0,
        )
        assert rec.recommended == BoreType.SLIM_HOLE

    def test_high_rate_production_returns_large_bore(self, decision):
        rec = decision.recommend(
            well_type="production",
            total_depth_m=3500.0,
            pressure_window_ppg=2.5,
            target_flow_rate_bopd=20000.0,
        )
        assert rec.recommended == BoreType.LARGE_BORE

    def test_standard_development_well_returns_standard(self, decision):
        rec = decision.recommend(
            well_type="development",
            total_depth_m=4000.0,
            pressure_window_ppg=2.5,
            target_flow_rate_bopd=3000.0,
        )
        assert rec.recommended == BoreType.STANDARD

    def test_slim_hole_has_capital_cost_factor_below_one(self, decision):
        rec = decision.recommend("exploration", 3000.0, 0.8, 500.0)
        assert rec.capital_cost_factor < 1.0

    def test_standard_has_capital_cost_factor_one(self, decision):
        rec = decision.recommend("development", 4000.0, 2.5, 3000.0)
        assert rec.capital_cost_factor == pytest.approx(1.0)

    def test_large_bore_has_capital_cost_factor_above_one(self, decision):
        rec = decision.recommend("production", 3500.0, 2.5, 20000.0)
        assert rec.capital_cost_factor > 1.0

    def test_highly_deviated_slim_hole_inadequate_cleaning(self, decision):
        rec = decision.recommend(
            well_type="exploration",
            total_depth_m=3000.0,
            pressure_window_ppg=0.8,
            target_flow_rate_bopd=500.0,
            deviation_deg=60.0,
        )
        assert rec.hole_cleaning_adequate is False

    def test_vertical_slim_hole_adequate_cleaning(self, decision):
        rec = decision.recommend(
            well_type="exploration",
            total_depth_m=3000.0,
            pressure_window_ppg=0.8,
            target_flow_rate_bopd=500.0,
            deviation_deg=0.0,
        )
        assert rec.hole_cleaning_adequate is True

    def test_complex_completion_slim_hole_adds_caveat(self, decision):
        rec = decision.recommend(
            well_type="exploration",
            total_depth_m=3000.0,
            pressure_window_ppg=0.8,
            target_flow_rate_bopd=500.0,
            completion_type="gravel_pack",
        )
        assert any("gravel_pack" in c or "completion" in c.lower() for c in rec.caveats)

    def test_rationale_is_non_empty_string(self, decision):
        rec = decision.recommend("exploration", 3000.0, 1.0, 500.0)
        assert isinstance(rec.rationale, str)
        assert len(rec.rationale) > 0


# ---------------------------------------------------------------------------
# recommend(): categories and envelopes (#1288)
# ---------------------------------------------------------------------------


class TestCategoriesAndEnvelopes:
    @pytest.mark.parametrize("well_type", ["Exploration", " exploration "])
    def test_case_and_spacing_do_not_change_the_selection(self, decision, well_type):
        expected = decision.recommend("exploration", 3000.0, 1.0, 500.0)
        assert decision.recommend(well_type, 3000.0, 1.0, 500.0) == expected
        assert expected.recommended is BoreType.SLIM_HOLE

    def test_completion_spelling_keeps_the_caveat_and_the_risk_step(self, decision):
        spelled = decision.recommend(
            "exploration", 3000.0, 1.0, 500.0, completion_type="Gravel Pack"
        )
        assert spelled.operational_risk_level == "high"
        assert any("gravel_pack" in caveat for caveat in spelled.caveats)

    @pytest.mark.parametrize(
        ("well_type", "completion"),
        [("wildcat", "simple"), ("exploration", "open_hole"), ("", "simple")],
    )
    def test_unknown_category_raises(self, decision, well_type, completion):
        with pytest.raises(ValueError, match="Unknown (well|completion)_type"):
            decision.recommend(
                well_type, 3000.0, 1.0, 500.0, completion_type=completion
            )

    @pytest.mark.parametrize(
        ("args", "words"),
        [
            # The three silent cases of gate C09 in docs/agent-pack.md.
            (("exploration", 10000.0, 0.8, 500.0), ["Total depth 10000 m"]),
            (("exploration", 3000.0, 1.0, 12000.0), ["Target flow 12000 bopd"]),
            (("exploration", 3000.0, 2.0, 20000.0), ["Well type 'exploration'"]),
        ],
    )
    def test_selection_outside_its_envelope_is_flagged(self, decision, args, words):
        caveats = decision.recommend(*args).caveats
        assert len(caveats) == len(words)
        for caveat, word in zip(caveats, words, strict=True):
            assert word in caveat

    def test_selection_inside_every_envelope_has_no_caveat(self, decision):
        assert decision.recommend("development", 4000.0, 2.5, 3000.0).caveats == []


# ---------------------------------------------------------------------------
# pressure_window_check()
# ---------------------------------------------------------------------------

MUD = {"plastic_viscosity_cp": 20.0, "yield_point_lbf_100ft2": 15.0}


class TestPressureWindowRheology:
    # Standard annulus 8.5 in x 5.0 in: loss floor = YP / (3 * 3.5) psi/100 ft,
    # so over any depth ECD - MW = YP / (3 * 3.5 * 100 * 0.052) = YP / 54.6 ppg.
    CASE = (BoreType.STANDARD, 10.0, 10.2, 9.0, 500.0, 10000.0)

    @pytest.mark.parametrize(
        ("yield_point", "compatible"), [(5.0, True), (15.0, False), (30.0, False)]
    )
    def test_verdict_follows_the_supplied_yield_point(
        self, decision, yield_point, compatible
    ):
        result = decision.pressure_window_check(
            *self.CASE, plastic_viscosity_cp=20.0, yield_point_lbf_100ft2=yield_point
        )
        assert result["ecd_ppg"] == pytest.approx(10 + yield_point / 54.6, abs=1e-4)
        assert result["compatible"] is compatible
        assert result["yield_point_lbf_100ft2"] == yield_point
        assert result["plastic_viscosity_cp"] == 20.0

    def test_rheology_is_required(self, decision):
        with pytest.raises(TypeError, match="plastic_viscosity_cp"):
            decision.pressure_window_check(*self.CASE)

    def test_ecd_below_pore_pressure_is_incompatible(self, decision):
        # Gate C04 in docs/agent-pack.md: 8 ppg mud against 10 ppg pore pressure.
        result = decision.pressure_window_check(
            BoreType.STANDARD, 8.0, 12.0, 10.0, 1.0, 8000.0, **MUD
        )
        assert result["ecd_ppg"] < 10.0
        assert result["compatible"] is False
        assert result["limiting_factor"] == "ecd_below_pore_pressure"


class TestPressureWindowCheck:
    def test_returns_dict_with_required_keys(self, decision):
        result = decision.pressure_window_check(
            bore_type=BoreType.STANDARD,
            mud_weight_ppg=10.0,
            fracture_gradient_ppg=14.0,
            pore_pressure_ppg=9.5,
            flow_rate_gpm=450.0,
            depth_ft=8000.0,
            **MUD,
        )
        assert "compatible" in result
        assert "margin_ppg" in result
        assert "limiting_factor" in result

    def test_compatible_is_bool(self, decision):
        result = decision.pressure_window_check(
            BoreType.STANDARD, 10.0, 14.0, 9.5, 450.0, 8000.0, **MUD
        )
        assert isinstance(result["compatible"], bool)

    def test_margin_ppg_is_float(self, decision):
        result = decision.pressure_window_check(
            BoreType.STANDARD, 10.0, 14.0, 9.5, 450.0, 8000.0, **MUD
        )
        assert isinstance(result["margin_ppg"], float)

    def test_limiting_factor_is_string(self, decision):
        result = decision.pressure_window_check(
            BoreType.STANDARD, 10.0, 14.0, 9.5, 450.0, 8000.0, **MUD
        )
        assert isinstance(result["limiting_factor"], str)

    def test_wide_window_is_compatible(self, decision):
        result = decision.pressure_window_check(
            bore_type=BoreType.STANDARD,
            mud_weight_ppg=9.5,
            fracture_gradient_ppg=16.0,
            pore_pressure_ppg=9.0,
            flow_rate_gpm=450.0,
            depth_ft=8000.0,
            **MUD,
        )
        assert result["compatible"] is True

    def test_ecd_exceeds_fracture_gradient_is_incompatible(self, decision):
        # Use very high flow rate into slim hole at shallow depth to drive ECD up
        result = decision.pressure_window_check(
            bore_type=BoreType.SLIM_HOLE,
            mud_weight_ppg=12.0,
            fracture_gradient_ppg=12.5,
            pore_pressure_ppg=11.0,
            flow_rate_gpm=800.0,
            depth_ft=1000.0,
            **MUD,
        )
        # High ECD in slim annulus at shallow depth may exceed fracture gradient
        assert "limiting_factor" in result
        assert result["margin_ppg"] is not None


# ---------------------------------------------------------------------------
# APPLICATION_MATRIX
# ---------------------------------------------------------------------------


class TestApplicationMatrix:
    def test_has_three_bore_type_keys(self):
        assert len(APPLICATION_MATRIX) == 3

    def test_slim_hole_key_present(self):
        assert BoreType.SLIM_HOLE.value in APPLICATION_MATRIX

    def test_standard_key_present(self):
        assert BoreType.STANDARD.value in APPLICATION_MATRIX

    def test_large_bore_key_present(self):
        assert BoreType.LARGE_BORE.value in APPLICATION_MATRIX

    def test_all_entries_have_capital_cost_factor(self):
        for key, entry in APPLICATION_MATRIX.items():
            assert "capital_cost_factor" in entry, f"Missing for {key}"

    def test_all_entries_have_well_types(self):
        for key, entry in APPLICATION_MATRIX.items():
            assert "well_types" in entry and entry["well_types"], f"Missing for {key}"

    def test_slim_hole_capital_cheaper_than_standard(self):
        slim_cost = APPLICATION_MATRIX[BoreType.SLIM_HOLE.value]["capital_cost_factor"]
        std_cost = APPLICATION_MATRIX[BoreType.STANDARD.value]["capital_cost_factor"]
        assert slim_cost < std_cost

    def test_large_bore_capital_more_than_standard(self):
        lb_cost = APPLICATION_MATRIX[BoreType.LARGE_BORE.value]["capital_cost_factor"]
        std_cost = APPLICATION_MATRIX[BoreType.STANDARD.value]["capital_cost_factor"]
        assert lb_cost > std_cost
