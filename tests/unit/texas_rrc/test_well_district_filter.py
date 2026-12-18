"""The district filter of the Texas well analysis."""

import pandas as pd
import pytest

from worldenergydata.texas_rrc.analysis.texas_rrc_analysis import TexasRRCAnalysis
from worldenergydata.texas_rrc.processors.well_processor import WellProcessor

WELLS = [
    {"api_number": "42-001-00001", "district": "01", "well_status": "A"},
    {"api_number": "42-001-00002", "district": "7C", "well_status": "A"},
    {"api_number": "42-001-00003", "well_status": "A"},
]


def _analyse(districts):
    data = {"wells": {"records": WELLS}}
    return TexasRRCAnalysis()._well_analysis(data, "district", {"districts": districts})


@pytest.mark.parametrize(
    "districts, expected", [(["01"], 1), ([1, "7c"], 2), (["02"], 0)]
)
def test_well_analysis_filters_by_district(districts, expected):
    assert _analyse(districts)["total_records"] == expected


def test_records_without_optional_fields_can_be_summarised():
    (row,) = _analyse(["01"])["district_summary"].to_dict("records")
    assert (row["total_wells"], row["active_wells"]) == (1, 1)
    assert row["horizontal_wells"] is None  # no well type or profile to tell from
    assert row["avg_depth"] is None


def test_horizontal_records_are_counted():
    wells = [{**WELLS[0], "well_type": "HZ", "total_depth": "9000"}]
    result = TexasRRCAnalysis()._well_analysis(
        {"wells": {"records": wells}}, "district", {}
    )
    (row,) = result["district_summary"].to_dict("records")
    assert (row["horizontal_wells"], row["avg_depth"]) == (1, 9000.0)


def test_unknown_district_is_refused():
    with pytest.raises(ValueError, match="Unknown Texas district: \\['99'\\]"):
        WellProcessor().filter_by_district(WELLS, ["01", "99"])


def test_table_and_records_agree():
    processor = WellProcessor()
    table = pd.DataFrame({"district": ["01", "7C", None]})
    records = table.to_dict("records")
    assert len(processor.filter_by_district(table, ["7C"])) == 1
    assert len(processor.filter_by_district(records, ["7C"])) == 1
    without = table.drop(columns="district")
    assert len(processor.filter_by_district(without, ["7C"])) == 0
