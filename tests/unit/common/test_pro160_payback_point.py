"""PRO-160: one payback rule for the SODIR and dashboard calculators.

Hand reasoning (no source data): the payback is the first position at which the
cumulative cash flow, having been below zero, is back at zero or above.
    [-100, 60, 40, 10]: cumulative -100, -40, 0, 10 -> reached at position 2.
    [50, 10]: cumulative never below zero -> not applicable.
    [-100, 30, 30]: cumulative -100, -70, -40 -> not reached.
    [-100, 150, -80]: cumulative -100, 50, -30 -> reached at 1, below zero again at 2.
"""

from worldenergydata.common.finance import payback_point


def test_payback_point_cases():
    assert payback_point([-100.0, 60.0, 40.0, 10.0]) == ("reached", 2, None)
    assert payback_point([50.0, 10.0]) == ("not_applicable", None, None)
    assert payback_point([-100.0, 30.0, 30.0]) == ("not_reached", None, None)
    assert payback_point([-100.0, 150.0, -80.0]) == ("reached", 1, 2)
