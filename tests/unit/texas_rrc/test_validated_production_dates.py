"""Validated Texas RRC production keeps its dated rows (refs #2502).

The processor writes every production date as ``YYYY-MM``. The validator
could not parse that form, so ``process(..., validate=True)`` (the default,
used by ``TexasRRCAnalysis``) dropped every dated row as invalid and the
district totals came out empty. The same production read with and without
validation must give the same totals.
"""

import pandas as pd

from worldenergydata.texas_rrc.analysis.texas_rrc_analysis import TexasRRCAnalysis
from worldenergydata.texas_rrc.processors.production_processor import (
    ProductionProcessor,
)
from worldenergydata.texas_rrc.validators import TexasDataValidator

RECORDS = [
    {"district": "01", "production_date": "202301", "oil_production": "100"},
    {"district": "01", "production_date": "202302", "oil_production": "200"},
    {"district": "02", "production_date": "2023-03", "oil_production": "50"},
]


def test_validator_accepts_the_processor_month_format():
    assert TexasDataValidator().validate_date_range("2023-01", min_year=1900) == (
        True,
        None,
    )


def test_validator_still_rejects_an_invalid_month():
    ok, _ = TexasDataValidator().validate_date_range("2023-13", min_year=1900)
    assert not ok


def test_validated_dataframe_keeps_dated_rows():
    frame = pd.DataFrame(RECORDS)
    checked = ProductionProcessor().process(frame, validate=True)
    unchecked = ProductionProcessor().process(frame, validate=False)
    assert len(checked) == 3
    assert checked["oil_production"].sum() == unchecked["oil_production"].sum() == 350


def test_validated_records_keep_dated_rows():
    processor = ProductionProcessor()
    checked = processor.process([dict(r) for r in RECORDS], validate=True)
    assert len(checked) == 3
    assert processor.stats["records_invalid"] == 0


def test_analysis_district_totals_equal_the_record_sum():
    analysis = TexasRRCAnalysis(production_processor=ProductionProcessor())
    result = analysis._production_analysis(
        {"production": {"records": [dict(r) for r in RECORDS]}}, "district", {}
    )
    assert result["total_records"] == 3
    totals = result["aggregated_data"].set_index("district")["oil_production"]
    assert totals.to_dict() == {"01": 300.0, "02": 50.0}
