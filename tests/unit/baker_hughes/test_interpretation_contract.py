"""Calendar dates, text labels and retained summary rows (issue #1863).

All workbooks are synthetic. Expected dates are written out by hand.
"""

from datetime import date, datetime, timezone

import pandas as pd
import pytest

from worldenergydata.baker_hughes import load_pivot_table, load_summary
from worldenergydata.baker_hughes import loader as bh
from worldenergydata.baker_hughes.report import generate_report

DIMENSIONS = {
    "Country": "country",
    "StateProvince": "state",
    "County": "county",
    "BasinName": "basin",
    "DrillFor": "drill_for",
    "Location": "location",
    "Trajectory": "trajectory",
    "WellType": "well_type",
}


def pivot(tmp_path, dates, **columns):
    rows = len(dates)
    frame = pd.DataFrame(
        {
            "PublishDate": pd.Series(dates, dtype=object),
            **{name: ["A"] * rows for name in DIMENSIONS},
            "WellDepth_ft": [1] * rows,
            "WaterDepth_ft": [0] * rows,
            "RigCount": [1] * rows,
            **columns,
        }
    )
    path = tmp_path / "pivot.xlsx"
    frame.to_excel(path, sheet_name="Pivot Table", index=False)
    return path


@pytest.mark.parametrize("reverse", [False, True])
def test_supported_dates_mean_the_same_in_either_order(tmp_path, reverse):
    """1/2/2026 is 2 January whichever row comes first."""
    cells = ["2026-03-08", "1/2/2026", "02/29/2024", date(2026, 5, 4)]
    cells += [datetime(2026, 6, 7), pd.Timestamp("2026-07-09")]
    expected = ["2026-03-08", "2026-01-02", "2024-02-29"]
    expected += ["2026-05-04", "2026-06-07", "2026-07-09"]
    if reverse:
        cells, expected = cells[::-1], expected[::-1]
    result = load_pivot_table(pivot(tmp_path, cells))
    assert result["date"].dt.strftime("%Y-%m-%d").tolist() == expected
    assert result["date"].dtype == "datetime64[ns]"


@pytest.mark.parametrize("bad_first", [False, True])
@pytest.mark.parametrize(
    "bad",
    [
        "13/01/2026",
        "02/29/2026",
        "2026-01",
        "Jan 2, 2026",
        "2026-01-02 12:00",
        "NA",
        "NaT",
        "9999-01-01",
        46023,
        46023.5,
        True,
        datetime(2026, 1, 2, 12),
    ],
)
def test_other_dates_name_the_row(tmp_path, bad, bad_first):
    """A day-first or numeric date is rejected, never reinterpreted."""
    dates = [bad, "2026-01-02"] if bad_first else ["2026-01-02", bad]
    path = pivot(tmp_path, dates, Country=["X", "X"])
    with pytest.raises(ValueError, match=rf"^date row {0 if bad_first else 1}: "):
        # The filter matches nothing, but the bad date is still reported.
        load_pivot_table(path, country="ABSENT")


@pytest.mark.parametrize("value", [datetime(2026, 1, 2, tzinfo=timezone.utc), [1], {}])
def test_values_excel_cannot_store_are_rejected(value):
    with pytest.raises(ValueError, match="^date row 0: "):
        bh._validated_dates(pd.Series([value], dtype=object), "date")


@pytest.mark.parametrize("blank", [None, "", "  ", pd.NaT, float("nan")])
def test_blank_dates_stay_missing(blank):
    """All-missing and empty columns keep the date type."""
    result = bh._validated_dates(pd.Series([blank], index=[7], dtype=object), "date")
    assert result.isna().tolist() == [True] and result.index.tolist() == [7]
    empty = bh._validated_dates(pd.Series([], dtype=object), "date")
    assert result.dtype == empty.dtype == "datetime64[ns]"


@pytest.mark.parametrize("source, field", DIMENSIONS.items())
@pytest.mark.parametrize("bad, kind", [(5, "int"), (True, "bool")])
def test_mixed_dimension_values_name_the_row(tmp_path, source, field, bad, kind):
    path = pivot(tmp_path, ["2026-01-02"] * 2, **{source: ["A", bad]})
    with pytest.raises(ValueError, match=rf"^{field} row 1: .*got {kind};"):
        load_pivot_table(path)


def test_text_labels_are_kept_as_written(tmp_path):
    labels = ["NA", " a ", "A", None]
    result = load_pivot_table(pivot(tmp_path, ["2026-01-02"] * 4, BasinName=labels))
    assert result["basin"].tolist()[:3] == ["NA", " a ", "A"]


def summary(tmp_path, states):
    path = tmp_path / "summary.xlsx"
    frame = pd.DataFrame({"State": pd.Series(states, dtype=object)})
    frame["2026-01-02"] = range(1, len(states) + 1)
    frame["1/9/2026"] = range(11, len(states) + 11)
    frame.to_excel(path, sheet_name="Rigs by State", index=False)
    return path


def test_repeated_and_total_labels_are_kept(tmp_path):
    """Three rows by two dates give six records; none is merged or dropped."""
    result = load_summary(summary(tmp_path, ["Synthetic", "Synthetic", "Total"]))
    assert result["state"].tolist() == ["Synthetic", "Synthetic", "Total"] * 2
    assert result["rig_count"].tolist() == [1, 2, 3, 11, 12, 13]
    assert result["date"].dt.day.tolist() == [2, 2, 2, 9, 9, 9]


def test_numeric_state_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="^state row 1: .*got int;"):
        load_summary(summary(tmp_path, ["A", 48]))


@pytest.mark.parametrize("field", ["basin", "state", "country"])
@pytest.mark.parametrize("bad", [5, True, date(2026, 1, 2), ["A"]])
def test_report_rejects_mixed_labels_before_sorting(field, bad):
    frame = pd.DataFrame(
        {"date": pd.to_datetime(["2026-01-02"] * 2), field: ["A", bad]}
    )
    before = frame.copy(deep=True)
    with pytest.raises(ValueError, match=rf"^{field} row 1: expected a text label"):
        generate_report(frame, "pivot")
    pd.testing.assert_frame_equal(frame, before)


@pytest.mark.parametrize(
    "stamp", [pd.Timestamp("2026-01-02 12:00"), pd.Timestamp("2026-01-02", tz="UTC")]
)
def test_report_does_not_drop_times_or_timezones(stamp):
    with pytest.raises(ValueError, match="^date row 0: "):
        generate_report(pd.DataFrame({"date": [stamp], "state": ["A"]}), "summary")
