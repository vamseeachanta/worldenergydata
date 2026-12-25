"""A missing well-month differs from reported zero production."""

import pandas as pd

from worldenergydata.fieldecon.data.production import ProductionProcessor


def test_pivot_preserves_gaps_and_actual_zero():
    rows = pd.DataFrame(
        {
            "API_WELL_NUMBER": ["A", "A", "B"],
            "PROD_DATE": ["2024-01-01", "2024-03-01", "2024-02-01"],
            "OIL_VOLUME": [31, 0, 29],
        }
    )
    pivot = ProductionProcessor(rows).create_pivot_table()
    assert pd.isna(pivot.loc["A", pd.Period("2024-02")])
    assert pivot.loc["A", pd.Period("2024-03")] == 0
