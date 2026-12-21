"""PRO-123: Brazil field summary totals state unreported months."""

import math

import numpy as np
import pandas as pd

from worldenergydata.brazil_anp.production.field_production import (
    FieldProductionAggregator,
)


def _agg(oil):
    return pd.DataFrame(
        {
            "field": ["F"] * len(oil),
            "oil_bbl": oil,
            "oil_bbl_per_day": [1.0] * len(oil),
            "water_cut": [0.1] * len(oil),
        }
    )


def test_total_counts_months_without_oil():
    summary = FieldProductionAggregator().get_field_summary(
        _agg([4.0, np.nan, 8.0]), "F"
    )
    # Main: total 12 over total_months 3 with no count of the unreported month.
    assert summary["total_oil_bbl"] == 12.0
    assert summary["oil_months_reported"] == 2
    assert summary["oil_months_missing"] == 1


def test_total_with_no_reported_month_is_nan_not_zero():
    summary = FieldProductionAggregator().get_field_summary(_agg([np.nan, np.nan]), "F")
    # Main returned total_oil_bbl 0.0.
    assert math.isnan(summary["total_oil_bbl"])
    assert summary["oil_months_reported"] == 0
