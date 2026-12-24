"""Independent reference cases for the drilling duration law (#1342).

Source: U.S. Government Accountability Office, GAO-20-195G, *Cost Estimating
and Assessment Guide* (March 2020), Appendix VII "Learning Curve Analysis",
pages 378-379: https://www.gao.gov/products/gao-20-195g (retrieved 2026-12-24).

The guide's unit formulation is Y = A * X**b with b = ln(slope) / ln(2), where
Y is the value of the Xth unit. Its worked example uses A = 1,000 and an
80 percent slope and prints whole-dollar results: unit 2 = 800, unit 3 = 702,
unit 4 = 640. The law is dimensionless, so the example is applied here to days.
Its cumulative average formulation (T. P. Wright, 1936) reads the same
equation as the average of the first X units instead.

These cases check the arithmetic and the aggregation reading only. They do
not calibrate the 0.85 default or the depth heuristic for drilling.
"""

import pytest

from worldenergydata.drilling import BatchDrillingEconomics, DrillCampaign, DrillingSite

# GAO-20-195G p. 378 rounds to whole dollars, so half a unit is the tolerance.
GAO_ROUNDING_TOLERANCE = 0.5
GAO_FIRST_UNIT = 1000.0
GAO_SLOPE = 0.8
GAO_UNIT_VALUES = {2: 800.0, 3: 702.0, 4: 640.0}


def _campaign(n_wells, learning_curve_factor):
    """Zero-mobilization campaign at 1 USD/day, so cost equals summed days."""
    wells = [
        DrillingSite(
            well_id=f"W{i}",
            field_name="Synthetic field",
            location_coords=(0, 0),
            water_depth_ft=0,
            planned_md_ft=8000,
            well_type="development",
        )
        for i in range(1, n_wells + 1)
    ]
    return DrillCampaign(
        campaign_id="ref",
        rig_name="ref",
        wells=wells,
        rig_day_rate_usd=1,
        mobilization_cost_usd=0,
        learning_curve_factor=learning_curve_factor,
    )


@pytest.mark.parametrize("position, expected", sorted(GAO_UNIT_VALUES.items()))
def test_gao_unit_formulation_worked_example(position, expected):
    """learning_curve_time reproduces GAO-20-195G p. 378 unit values."""
    got = BatchDrillingEconomics().learning_curve_time(
        GAO_FIRST_UNIT, position, GAO_SLOPE
    )
    assert got == pytest.approx(expected, abs=GAO_ROUNDING_TOLERANCE)


def test_campaign_total_sums_unit_values_not_cumulative_average():
    """Four wells cost the sum of unit values, not 4 x the 4th-unit average.

    Unit reading (GAO p. 378): 1000 + 800 + 702 + 640 = 3142 days, within
    four rounding steps. Cumulative-average reading (GAO p. 379): the average
    of four units is 640, so the total would be 4 * 640 = 2560 days.
    """
    total = BatchDrillingEconomics().campaign_total_cost(
        _campaign(4, GAO_SLOPE), GAO_FIRST_UNIT
    )
    unit_total = GAO_FIRST_UNIT + sum(GAO_UNIT_VALUES.values())
    assert total == pytest.approx(unit_total, abs=4 * GAO_ROUNDING_TOLERANCE)
    assert abs(total - 4 * GAO_UNIT_VALUES[4]) > 500


def test_gao_cumulative_average_example_is_not_the_implemented_reading():
    """GAO p. 379: a 90 percent cumulative average gives 180 for two units.

    With a first unit of 100, the cumulative-average reading makes the
    average of two units 90, so the pair totals 180 and unit 2 takes 80. The
    implemented unit reading gives unit 2 = 90 and a pair total of 190.
    """
    econ = BatchDrillingEconomics()
    assert econ.learning_curve_time(100.0, 2, 0.9) == pytest.approx(90.0, rel=1e-12)
    total = econ.campaign_total_cost(_campaign(2, 0.9), 100.0)
    assert total == pytest.approx(190.0, rel=1e-12)
    assert total != pytest.approx(180.0, rel=1e-6)
