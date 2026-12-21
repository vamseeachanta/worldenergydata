"""PRO-123: the cross-basin benchmark shows missing results as such."""

from __future__ import annotations

import math

import pandas as pd

from worldenergydata.production.unified.benchmark_report import render_benchmark_html
from worldenergydata.production.unified.cross_basin import fiscal_sensitivity
from worldenergydata.production.unified.query import ProductionQuery, ProductionResult


def _result(rows):
    return ProductionResult(
        query=ProductionQuery(regions=["gom"]),
        data=pd.DataFrame(rows),
        summary=pd.DataFrame(),
        sources_used=["test"],
        coverage_gaps=[],
    )


def _row(month, oil):
    return {
        "region": "gom",
        "field_name": "F",
        "year": 2020,
        "month": month,
        "oil_bbl": oil,
        "gas_mcf": 0.0,
        "water_bbl": 0.0,
        "condensate_bbl": 0.0,
        "source": "bsee",
    }


def test_govt_take_without_revenue_is_not_zero_percent():
    """Main reported 0.0 % government take for a field with no revenue."""
    table = fiscal_sensitivity(_result([_row(1, 0.0), _row(2, 0.0)]), 70.0)
    assert math.isnan(table["effective_govt_take_pct"].iloc[0])


def test_fiscal_table_counts_months_without_data():
    """Main summed revenue over the reported months and said nothing of the gap."""
    table = fiscal_sensitivity(
        _result([_row(1, 100.0), _row(2, float("nan")), _row(3, 100.0)]), 70.0
    )
    assert table["oil_months_missing"].iloc[0] == 1
    assert table["oil_months"].iloc[0] == 3


def test_benchmark_cells_name_missing_values():
    """Main printed a bare dash; an absent peak defaulted to 0 and printed '0'."""
    html = render_benchmark_html(
        {
            "meta": {},
            "rows": [
                {
                    "region": "gom",
                    "field_name": "F",
                    "peak_oil_bbl": float("nan"),
                    "govt_take": float("nan"),
                    "provenance": "real",
                }
            ],
        }
    )
    body = html.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert body.count("not evaluated") == 3
    assert '<td class="num">0</td>' not in body


def test_benchmark_row_states_months_without_data():
    """A field total that leaves months out says how many."""
    html = render_benchmark_html(
        {
            "meta": {},
            "rows": [
                {
                    "region": "gom",
                    "field_name": "F",
                    "peak_oil_bbl": 100.0,
                    "govt_take": 30.0,
                    "disc_posttax_cf_usd": 5.0,
                    "oil_months": 3,
                    "oil_months_missing": 1,
                    "provenance": "real",
                }
            ],
        }
    )
    assert "over 2 of 3 months; 1 without data" in html
