"""
Unit tests for FieldEcon financial calculations module.

Tests NPV, MIRR, IRR calculations against known values and validates
Excel compatibility for field development economic analysis.

Author: WorldEnergyData Team
Date: 2025-10-03
"""

import numpy as np
import pytest

from worldenergydata.fieldecon.core.financial import (
    FinancialCalculationError,
    calculate_all_metrics,
    calculate_irr,
    calculate_npv,
    calculate_payback_period,
    calculate_trimmed_npv,
    excel_like_mirr,
    validate_cashflow_stream,
)


class TestExcelLikeMIRR:
    """Test suite for Excel-compatible MIRR calculations"""

    def test_basic_mirr_calculation(self):
        """Test MIRR with simple positive cashflows"""
        cashflows = np.array([-1000, 100, 200, 300, 400, 500])
        mirr_m, mirr_a = excel_like_mirr(cashflows, 0.10)

        assert not np.isnan(mirr_m), "Monthly MIRR should not be NaN"
        assert not np.isnan(mirr_a), "Annual MIRR should not be NaN"
        assert mirr_m > 0, "MIRR should be positive for profitable project"
        assert mirr_a > mirr_m, "Annual rate should be higher than monthly"

    def test_mirr_with_zero_padding(self):
        """Test that MIRR correctly trims zero padding"""
        cf_padded = np.array([0, 0, -1000, 100, 200, 300, 0, 0])
        cf_trimmed = np.array([-1000, 100, 200, 300])

        mirr_padded = excel_like_mirr(cf_padded, 0.10)
        mirr_trimmed = excel_like_mirr(cf_trimmed, 0.10)

        # Should be identical due to trimming
        np.testing.assert_allclose(mirr_padded[0], mirr_trimmed[0], rtol=1e-6)
        np.testing.assert_allclose(mirr_padded[1], mirr_trimmed[1], rtol=1e-6)

    def test_mirr_requires_both_signs(self):
        """Test that MIRR returns NaN for all-positive or all-negative cashflows"""
        # All positive
        cf_pos = np.array([100, 200, 300, 400])
        mirr_m, mirr_a = excel_like_mirr(cf_pos, 0.10)
        assert np.isnan(mirr_m) and np.isnan(mirr_a)

        # All negative
        cf_neg = np.array([-100, -200, -300, -400])
        mirr_m, mirr_a = excel_like_mirr(cf_neg, 0.10)
        assert np.isnan(mirr_m) and np.isnan(mirr_a)

    def test_mirr_empty_cashflows(self):
        """Test MIRR with empty array raises error"""
        with pytest.raises(FinancialCalculationError):
            excel_like_mirr(np.array([]), 0.10)

    def test_mirr_invalid_discount_rate(self):
        """Test MIRR with invalid discount rate raises error"""
        cashflows = np.array([-1000, 100, 200, 300])

        with pytest.raises(FinancialCalculationError):
            excel_like_mirr(cashflows, 2.0)  # 200% is out of range

        with pytest.raises(FinancialCalculationError):
            excel_like_mirr(cashflows, -2.0)  # -200% is out of range

    def test_mirr_annualization(self):
        """Test that monthly MIRR is correctly annualized"""
        cashflows = np.array(
            [-1000, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100]
        )
        mirr_m, mirr_a = excel_like_mirr(cashflows, 0.10)

        # Annual should be (1 + monthly)^12 - 1
        expected_annual = (1 + mirr_m) ** 12 - 1
        np.testing.assert_allclose(mirr_a, expected_annual, rtol=1e-10)

    def test_mirr_annual_period_not_compounded_twice(self):
        """#2373: annual cashflows give MIRR per year directly.

        -1000 now and +1100 after one year: MIRR = 1100 / 1000 - 1 = 0.10.
        """
        mirr_p, mirr_a = excel_like_mirr(
            np.array([-1000.0, 1100.0]), 0.10, period="annual"
        )
        assert mirr_p == pytest.approx(0.10, abs=1e-12)
        assert mirr_a == pytest.approx(0.10, abs=1e-12)

    def test_mirr_monthly_matches_excel_by_hand(self):
        """Hand calculation of Excel MIRR({-1000,-500,800,900}, 0.01, 0.01).

        The annual rate 1.01**12 - 1 gives a monthly rate of exactly 0.01.
        Excel MIRR = (FV of positives at the reinvestment rate /
        -PV of negatives at the finance rate) ** (1 / (n - 1)) - 1, n = 4:
        FV = 800 * 1.01 + 900 = 1708; PV = -1000 - 500 / 1.01;
        MIRR = (1708 / (1000 + 500 / 1.01)) ** (1 / 3) - 1 = 0.044396...
        """
        expected_m = (1708.0 / (1000.0 + 500.0 / 1.01)) ** (1.0 / 3.0) - 1.0
        mirr_m, mirr_a = excel_like_mirr(
            np.array([-1000.0, -500.0, 800.0, 900.0]),
            1.01**12 - 1.0,
            period="monthly",
        )
        assert mirr_m == pytest.approx(expected_m, rel=1e-12)
        assert mirr_a == pytest.approx((1.0 + expected_m) ** 12 - 1.0, rel=1e-12)

    def test_mirr_invalid_period(self):
        with pytest.raises(FinancialCalculationError):
            excel_like_mirr(np.array([-1000.0, 1100.0]), 0.10, period="weekly")

    def test_all_metrics_annual_mirr(self):
        """#2373 reproduction: calculate_all_metrics(period='annual')."""
        metrics = calculate_all_metrics(np.array([-1000.0, 1100.0]), 0.10, "annual")
        assert metrics["mirr_annual"] == pytest.approx(0.10, abs=1e-12)
        assert metrics["mirr_monthly"] is None
        assert metrics["irr_annual"] == pytest.approx(0.10, abs=1e-12)

    def test_mirr_with_custom_reinvestment_rate(self):
        """Test MIRR with different reinvestment rate"""
        cashflows = np.array([-1000, 100, 200, 300, 400])

        # MIRR with different rates
        mirr1 = excel_like_mirr(cashflows, 0.10, 0.10)
        mirr2 = excel_like_mirr(cashflows, 0.10, 0.15)

        # Higher reinvestment rate should give higher MIRR
        assert mirr2[1] > mirr1[1], "Higher reinvestment rate should increase MIRR"


class TestNPV:
    """Test suite for NPV calculations"""

    def test_basic_npv_calculation(self):
        """Test NPV with known values"""
        cashflows = np.array([-1000, 500, 500, 500])
        npv = calculate_npv(cashflows, 0.10, period="annual")

        # Known result: NPV ≈ 243.43 at 10% discount
        assert npv > 200 and npv < 300, f"NPV should be ~243, got {npv}"

    def test_npv_zero_discount(self):
        """Test that NPV with 0% discount equals sum of cashflows"""
        cashflows = np.array([-1000, 100, 200, 300, 400])
        npv = calculate_npv(cashflows, 0.0)

        assert np.isclose(npv, cashflows.sum()), "NPV at 0% should equal sum"

    def test_npv_monthly_vs_annual(self):
        """Test NPV calculation for monthly vs annual periods"""
        cashflows_annual = np.array([-1000, 600, 600])

        npv_annual = calculate_npv(cashflows_annual, 0.10, period="annual")

        # Monthly equivalent: 12 months of 50/month per year for 2 years
        cashflows_monthly = np.array([-1000] + [50] * 24)
        npv_monthly = calculate_npv(cashflows_monthly, 0.10, period="monthly")

        # Both should be positive with these cashflows
        assert npv_annual > 0, "Annual NPV should be positive"
        assert npv_monthly > 0, "Monthly NPV should be positive"

    def test_npv_trimmed_vs_untrimmed(self):
        """Test trimmed NPV vs standard NPV"""
        cf = np.array([0, 0, -1000, 100, 200, 300, 0, 0])

        npv_standard = calculate_npv(cf, 0.10)
        npv_trimmed = calculate_trimmed_npv(cf, 0.10)

        # Trimmed should exclude leading/trailing zeros
        assert npv_standard != npv_trimmed, "Trimmed and untrimmed should differ"

    def test_npv_invalid_period(self):
        """Test NPV with invalid period raises error"""
        cashflows = np.array([-1000, 100, 200])

        with pytest.raises(FinancialCalculationError):
            calculate_npv(cashflows, 0.10, period="weekly")


class TestIRR:
    """Test suite for IRR calculations"""

    def test_basic_irr_calculation(self):
        """Test IRR with known values"""
        # Classic example: invest $1000, receive $1100 in one year
        cashflows = np.array([-1000, 1100])
        irr_p, irr_a = calculate_irr(cashflows, period="annual")

        # IRR should be 10%
        assert np.isclose(irr_a, 0.10, atol=0.001), f"IRR should be ~10%, got {irr_a}"

    def test_irr_monthly_annualization(self):
        """Test IRR monthly to annual conversion"""
        # Monthly cashflows
        cashflows = np.array([-1000] + [100] * 12)
        irr_m, irr_a = calculate_irr(cashflows, period="monthly")

        # Annual should be (1 + monthly)^12 - 1
        expected_annual = (1 + irr_m) ** 12 - 1
        np.testing.assert_allclose(irr_a, expected_annual, rtol=1e-10)

    def test_irr_no_solution(self):
        """Test IRR with cashflows that have no valid IRR"""
        # All positive (no investment)
        cashflows = np.array([100, 100, 100])

        with pytest.raises(FinancialCalculationError):
            calculate_irr(cashflows)


class TestPaybackPeriod:
    """Test suite for payback period calculations"""

    def test_basic_payback(self):
        """Test payback period calculation"""
        cashflows = np.array([-1000, 300, 300, 300, 300, 300])
        periods, years = calculate_payback_period(cashflows, period="annual")

        # Payback should be 4 years (cumulative positive after period 4)
        assert periods == 4, f"Payback should be 4 periods, got {periods}"
        assert np.isclose(years, 4.0), f"Payback should be 4 years, got {years}"

    def test_payback_monthly(self):
        """Test payback period with monthly cashflows"""
        cashflows = np.array([-1200] + [100] * 20)
        periods, years = calculate_payback_period(cashflows, period="monthly")

        # Payback at month 12 (after 12 months of $100)
        assert periods == 12, f"Payback should be 12 months, got {periods}"
        assert np.isclose(years, 1.0), f"Payback should be 1 year, got {years}"

    def test_payback_never_positive(self):
        """Test payback when cashflows never turn positive"""
        cashflows = np.array([-1000, -100, -100, -100])
        periods, years = calculate_payback_period(cashflows)

        assert years == np.inf, "Payback should be infinite if never positive"


class TestCashflowValidation:
    """Test suite for cashflow validation"""

    def test_validate_normal_cashflow(self):
        """Test validation of normal cashflow"""
        cf = np.array([-1000, 100, 200, 300, 400])
        info = validate_cashflow_stream(cf)

        assert info["has_values"] is True
        assert info["has_nonzero"] is True
        assert info["has_positive"] is True
        assert info["has_negative"] is True
        assert info["has_both_signs"] is True
        assert info["length"] == 5
        assert np.isclose(info["sum"], 0)  # Breaks even

    def test_validate_empty_cashflow(self):
        """Test validation of empty cashflow"""
        cf = np.array([])
        info = validate_cashflow_stream(cf)

        assert info["has_values"] is False
        assert info["length"] == 0

    def test_validate_all_zeros(self):
        """Test validation of all-zero cashflow"""
        cf = np.array([0, 0, 0, 0])
        info = validate_cashflow_stream(cf)

        assert info["has_nonzero"] is False
        assert info["first_nonzero_index"] is None

    def test_validate_with_padding(self):
        """Test validation identifies first/last nonzero indices"""
        cf = np.array([0, 0, -1000, 100, 200, 0, 0])
        info = validate_cashflow_stream(cf)

        assert info["first_nonzero_index"] == 2
        assert info["last_nonzero_index"] == 4


class TestCalculateAllMetrics:
    """Test suite for comprehensive metrics calculation"""

    def test_all_metrics_successful(self):
        """Test that all metrics are calculated successfully"""
        cf = np.array([-1000, 100, 200, 300, 400, 500])
        metrics = calculate_all_metrics(cf, 0.10)

        # Should have all expected keys
        assert "npv" in metrics
        assert "mirr_annual" in metrics
        assert "irr_annual" in metrics
        assert "payback_years" in metrics
        assert "validation" in metrics

        # All should be valid numbers
        assert metrics["npv"] is not None
        assert metrics["mirr_annual"] is not None
        assert metrics["irr_annual"] is not None
        assert metrics["payback_years"] is not None

    def test_all_metrics_handles_errors(self):
        """Test that errors are gracefully handled"""
        # All positive (no valid IRR/MIRR)
        cf = np.array([100, 100, 100])
        metrics = calculate_all_metrics(cf, 0.10)

        # Should have error messages or NaN/None values
        mirr_invalid = (
            "mirr_error" in metrics
            or metrics["mirr_annual"] is None
            or (
                isinstance(metrics["mirr_annual"], float)
                and np.isnan(metrics["mirr_annual"])
            )
        )
        irr_invalid = (
            "irr_error" in metrics
            or metrics["irr_annual"] is None
            or (
                isinstance(metrics["irr_annual"], float)
                and np.isnan(metrics["irr_annual"])
            )
        )
        assert mirr_invalid
        assert irr_invalid

    def test_all_metrics_custom_parameters(self):
        """Test all metrics with custom discount rate"""
        cf = np.array([-1000, 100, 200, 300, 400])

        metrics_10 = calculate_all_metrics(cf, 0.10)
        metrics_15 = calculate_all_metrics(cf, 0.15)

        # Higher discount rate should give lower NPV
        assert metrics_15["npv"] < metrics_10["npv"]


class TestRegressionAgainstFieldEcon:
    """Regression tests against known FieldEcon results"""

    def test_anchor_field_example(self):
        """Test calculation matches expected Anchor field results"""
        # Simplified Anchor field cashflow (example values)
        # Real test would use golden baseline data
        cashflows = np.array(
            [
                -1500e6,  # Initial CAPEX
                -500e6,  # Year 1 additional CAPEX
                600e6,  # Year 2 production
                1200e6,  # Year 3 peak production
                900e6,  # Year 4
                600e6,  # Year 5
            ]
        )

        npv = calculate_npv(cashflows, 0.10, period="annual")
        mirr_m, mirr_a = excel_like_mirr(cashflows, 0.10)

        # Should be profitable
        assert npv > 0, "Anchor field NPV should be positive"
        assert mirr_a > 0.10, "MIRR should exceed cost of capital"

    @pytest.mark.skip(reason="Requires golden baseline file")
    def test_against_golden_baseline(self):
        """Compare results against FieldEcon golden baseline"""
        # This test would load the golden baseline and compare
        # Skip for now until golden baseline is available
        pass


# Performance tests
class TestPerformance:
    """Performance tests for financial calculations"""

    def test_npv_performance_large_array(self):
        """Test NPV performance with large cashflow array"""
        # 30 years monthly = 360 periods
        cashflows = np.random.randn(360) * 1000
        cashflows[0] = -100000  # Initial investment

        import time

        start = time.time()
        npv = calculate_npv(cashflows, 0.10)
        elapsed = time.time() - start

        # Should complete in under 10ms
        assert elapsed < 0.01, f"NPV calculation too slow: {elapsed:.4f}s"
        assert npv is not None

    def test_all_metrics_performance(self):
        """Test performance of calculating all metrics"""
        cashflows = np.random.randn(120) * 1000
        cashflows[0] = -50000

        import time

        start = time.time()
        metrics = calculate_all_metrics(cashflows, 0.10)
        elapsed = time.time() - start

        # Should complete in under 50ms
        assert elapsed < 0.05, f"All metrics too slow: {elapsed:.4f}s"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])


class TestIrrWithAbandonment:
    """A final abandonment payment adds a second, negative rate (#2419)."""

    @staticmethod
    def _field(abandonment):
        return np.array(
            [-5e8] + [2e7 * 0.99**month for month in range(240)] + [-abandonment]
        )

    @pytest.mark.parametrize("abandonment", [1e8, 3e8, 6e8])
    def test_profitable_field_keeps_its_rate(self, abandonment):
        flows = self._field(abandonment)
        metrics = calculate_all_metrics(flows, 0.10, "monthly")
        assert metrics["npv"] > 5e8
        assert metrics["irr_annual"] == pytest.approx(0.426, abs=0.001)
        assert len(metrics["irr_other_annual"]) == 1
        assert metrics["irr_other_annual"][0] < 0
        # NPV changes sign at the monthly rate, summed here without the module.
        months = np.arange(flows.size)
        rate = metrics["irr_period"]
        assert np.sum(flows * (1 + rate - 1e-6) ** -months) > 0
        assert np.sum(flows * (1 + rate + 1e-6) ** -months) < 0

    def test_without_abandonment_there_is_one_rate(self):
        metrics = calculate_all_metrics(self._field(0.0), 0.10, "monthly")
        assert metrics["irr_other_annual"] == []

    def test_several_rates_above_zero_give_no_irr(self):
        metrics = calculate_all_metrics(
            np.array([-100.0, 230.0, -132.0]), 0.1, "annual"
        )
        assert metrics["irr_annual"] is None
        assert "0.1, 0.2" in metrics["irr_error"]
