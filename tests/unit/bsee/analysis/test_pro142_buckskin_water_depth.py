"""PRO-142 rule 6: the Buckskin water-depth card comes from the wellbore data.

Hand calculation (synthetic wellbores): WATER_DEPTH 6,000 ft, 7,000 ft and one blank.
    Mean over the 2 wells with a depth = (6,000 + 7,000) / 2 = 6,500 ft.
    Main always printed the constant "6,800 ft", labelled "Avg", whatever the table held.
"""

import pandas as pd

from worldenergydata.bsee.analysis.buckskin.report import BuckskinReport

INV = {"total_wells": 3}
PROD = {"cumulative_oil_mmbbl": None, "producing_well_count": 0}


def test_card_is_the_mean_of_the_wellbore_depths():
    wells = pd.DataFrame({"WATER_DEPTH": [6000.0, 7000.0, None]})
    html = BuckskinReport._executive_summary(INV, PROD, wells)
    assert "6,800" not in html
    assert "<h3>Avg Water Depth (2 of 3 wells)</h3>" in html
    assert '<div class="value">6,500<span class="unit">ft</span>' in html


def test_card_without_depth_data_reads_not_reported():
    html = BuckskinReport._executive_summary(INV, PROD, pd.DataFrame())
    assert "6,800" not in html
    assert "Avg Water Depth" in html and "not reported" in html
