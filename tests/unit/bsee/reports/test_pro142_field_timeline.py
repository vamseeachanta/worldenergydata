"""PRO-142 rule 3: an unparseable OGOR-A volume is not a zero volume.

Hand calculation (synthetic rows, field MC807, year 2023):
    202301: oil 1,000,000 bbl, gas 5,000 Mcf, water 200 bbl (well API_A)
    202302: oil blank,        gas 6,000 Mcf, water 250 bbl (well API_B)
    Gas 2023 = (5,000 + 6,000) / 1e6 = 0.011 BCF (both rows report gas).
    Oil 2023: main read the blank as 0 and printed 1.0 MMBBL; one of the two rows has
    no oil volume, so the oil total is not evaluated and row 202302 is named.
"""

import math

import pytest

from tests.unit.bsee.reports.test_field_deepdive import _row, _write_corrupted_bin
from worldenergydata.bsee.reports.field_deepdive import build_field_timeline


def test_blank_oil_volume_leaves_the_year_not_evaluated(tmp_path):
    _write_corrupted_bin(
        tmp_path / "ogora2023delimit.bin",
        [
            _row(202301, 1_000_000.0, 5_000.0, 200.0, "API_A", "MC807"),
            _row(202302, "", 6_000.0, 250.0, "API_B", "MC807"),
        ],
    )
    tl = build_field_timeline(
        "MC807", data_dir=tmp_path, start_year=2023, end_year=2023
    )
    row = tl.iloc[0]
    assert math.isnan(row["OIL_MMBBL"])
    assert row["GAS_BCF"] == pytest.approx(0.011)
    assert tl.attrs["not_evaluated"] == {
        2023: "OIL_MMBBL not evaluated: 1 of 2 rows without a volume (202302)"
    }
