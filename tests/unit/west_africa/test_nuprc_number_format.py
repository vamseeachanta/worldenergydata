"""NUPRC blend volumes: separators must not be guessed (issue #431, NUPRC item).

All volumes are synthetic inputs, not source data. The old parser deleted
every comma, so a decimal comma ("12,5" kbd) became 125 kbd and a European
grouped value ("1.234,5") became 1.2345 kbd, both without an error.
"""

import numpy as np
import pytest

from worldenergydata.west_africa.nigeria import nuprc_client as nuprc


def parse(value):
    """Parse one synthetic row through the PDF table parser."""
    table = [["Blend", "Production (kbd)"], ["ALPHA", value]]
    return nuprc._parse_blend_rows_from_table(table, "March 2024")


@pytest.mark.parametrize(
    "value",
    ["12,5", "1.234,5", "1,23", "1,2345", ",5", "1,,234", "1,234,5", "1.234.567"],
)
def test_ambiguous_or_misgrouped_separators_are_rejected(value):
    with pytest.raises(nuprc.NuprcAPIError, match="value"):
        parse(value)


@pytest.mark.parametrize("value", ["0,125", "0,250"])
def test_zero_leading_group_is_not_a_thousands_prefix(value):
    with pytest.raises(nuprc.NuprcAPIError, match="value"):
        parse(value)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("150", 150.0),
        ("8.25", 8.25),
        ("1,234", 1234.0),
        ("1,234.5", 1234.5),
        ("12,345,678.25", 12345678.25),
        (" 0 ", 0.0),
        (np.int32(8), 8.0),
        (np.float64(8.5), 8.5),
        (7, 7.0),
    ],
)
def test_plain_and_comma_grouped_values_are_read(value, expected):
    assert parse(value)[0]["volume_kbd"] == expected


@pytest.mark.parametrize(
    "value", [float("nan"), np.float32("nan"), "nan", "-1", "1e3x"]
)
def test_nan_negative_and_unreadable_values_are_rejected(value):
    with pytest.raises(nuprc.NuprcAPIError):
        parse(value)


def test_missing_volume_column_returns_no_rows():
    table = [["Blend", "Operator"], ["ALPHA", "X"]]
    assert nuprc._parse_blend_rows_from_table(table, "March 2024") == []
