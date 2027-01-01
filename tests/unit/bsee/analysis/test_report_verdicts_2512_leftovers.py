"""#2512 leftover: the Buckskin operator-history prose printed an unsourced depth.

After PRO-142 the executive card takes its water depth from the wellbore table
(tests/unit/bsee/analysis/test_pro142_buckskin_water_depth.py). The operator-history
section still printed "ultra-deep water (~6,800 ft)", a constant with no source
(docs/audits/discounting-basis-2026-12-20.md, Buckskin note). The prose now points to
the wellbore table, which carries the reported WATER_DEPTH of each well.
"""

from worldenergydata.bsee.analysis.buckskin.report import BuckskinReport


def test_operator_history_prints_no_unsourced_water_depth():
    html = BuckskinReport._operator_history_section()
    assert "6,800" not in html
    assert "Discovery (2009)" in html
    assert "wellbore table" in html
