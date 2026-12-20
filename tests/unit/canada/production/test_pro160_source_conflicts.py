"""PRO-160: a month where the C-NLOER PDF and HTML disagree is reported, not dropped silently.

Synthetic values (no regulator volumes). The PDF gives December 2001 as 999 bbl
oil, 3 MMscf gas (3,000 Mcf) and 777 bbl water. The HTML statistics give that
month as 120 m3 oil, 12 10^3 m3 gas and 55 m3 water, converted by the loader.
The PDF values are kept (the precedence is unchanged), and each of the three
volumes is listed with both values. Main kept the PDF row and said nothing.
"""

import logging

from worldenergydata.canada.production.cnloer_loader import (
    CnloerProductionLoader,
    parse_cnloer_production_html,
    source_conflicts,
)
from tests.unit.canada.production.test_cnloer_html import PDF_TEXT, synthetic_html


def test_disagreeing_month_is_reported_with_both_values(caplog):
    loader = CnloerProductionLoader(
        field_name="Hibernia", raw_text=PDF_TEXT, raw_html=synthetic_html()
    )
    with caplog.at_level(logging.WARNING):
        frame = loader.load()
    html = parse_cnloer_production_html(synthetic_html(), field_name="Hibernia")
    december = html[(html.year == 2001) & (html.month == 12)].iloc[0]
    assert loader.source_conflicts == [
        {
            "year": 2001,
            "month": 12,
            "column": "oil_bbl",
            "pdf": 999.0,
            "html": float(december.oil_bbl),
            "kept": "pdf",
        },
        {
            "year": 2001,
            "month": 12,
            "column": "gas_mcf",
            "pdf": 3000.0,
            "html": float(december.gas_mcf),
            "kept": "pdf",
        },
        {
            "year": 2001,
            "month": 12,
            "column": "water_bbl",
            "pdf": 777.0,
            "html": float(december.water_bbl),
            "kept": "pdf",
        },
    ]
    assert frame.attrs["source_conflicts"] == loader.source_conflicts
    kept = frame[(frame.year == 2001) & (frame.month == 12)].iloc[0]
    assert kept.oil_bbl == 999.0  # the PDF value is kept
    assert "2001-12" in caplog.text and "PDF values are kept" in caplog.text


def test_agreeing_sources_report_nothing():
    html = parse_cnloer_production_html(synthetic_html(), field_name="Hibernia")
    assert source_conflicts(html.tail(3), html.tail(3)) == []
