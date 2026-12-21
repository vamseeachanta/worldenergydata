"""PRO-142 rule 3: Texas atlas shares and volumes do not read missing as zero.

Hand calculations (synthetic PDQ rows, one lease, one operator):
    Zero production: oil 0, gas 0, condensate 0 bbl in 2023-01, so cumulative BOE = 0.
        Top-operator share = 0 / 0: undefined. Main printed 0.0 (reads "no share").
    Blank oil: 2023-01 oil 100 bbl, 2023-02 oil cell blank, gas 0, condensate 0.
        Main read the blank as 0 and printed cumulative oil 100 bbl. The cumulative oil
        (and the BOE that needs it) is not evaluated.
"""

import math

import pandas as pd

from worldenergydata.texas_rrc.production_atlas import (
    build_production_atlas,
    build_production_atlas_from_chunks,
)


def _row(cycle, oil, gas="0", cond="0"):
    return {
        "DISTRICT_NAME": "08",
        "OG_FIELD_NO": "1001",
        "OG_FIELD_NAME": "SPRABERRY",
        "OG_LEASE_NO": "2001",
        "OG_LEASE_NAME": "MIDLAND UNIT",
        "OG_OPER_NO": "300001",
        "OG_OPER_NAME": "ALPHA ENERGY",
        "OG_CYCLE": cycle,
        "OG_OIL_PROD": oil,
        "OG_GAS_PROD": gas,
        "OG_COND_PROD": cond,
        "OG_WATER_PROD": "0",
        "OG_WELL_CNT": "1",
    }


def _lease(atlas):
    return atlas[atlas["aggregation_level"] == "lease"].iloc[0]


def test_zero_production_share_is_undefined():
    frame = pd.DataFrame([_row("202301", "0")])
    for atlas in (
        build_production_atlas(frame),
        build_production_atlas_from_chunks([frame]),
    ):
        assert math.isnan(_lease(atlas)["top_operator_share"])


def test_blank_oil_cell_leaves_cumulative_oil_not_evaluated():
    frame = pd.DataFrame([_row("202301", "100"), _row("202302", "")])
    for atlas in (
        build_production_atlas(frame),
        build_production_atlas_from_chunks([frame]),
    ):
        lease = _lease(atlas)
        assert math.isnan(lease["cumulative_oil_bbl"])
        assert math.isnan(lease["cumulative_boe"])
