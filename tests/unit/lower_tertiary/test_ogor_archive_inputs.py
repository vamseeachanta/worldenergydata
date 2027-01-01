"""Small, headerless OGOR-A examples for the canonical production path (#875)."""

from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from scripts.refresh_bsee_all import BSEERefreshOrchestrator
from worldenergydata.lower_tertiary import ops_timeline
from worldenergydata.lower_tertiary import v30_reproducer as v30

# Bind the ZIP reader before data-backed tests switch the module to its .bin fallback.
from worldenergydata.lower_tertiary.v30_reproducer import load_ogor_production


def row(period, oil, product="O", interval="S01"):
    return [
        "G00001",
        "A",
        period,
        "10",
        product,
        oil,
        "0",
        "0",
        "123456789012",
        "08",
        "AA 001",
        "00001",
        "Synthetic",
        "AA001",
        "0",
        interval,
        "",
        "",
        "",
    ]


def archive(root, members):
    with ZipFile(root / "ogora2024delimit.zip", "w") as output:
        for name, rows in members.items():
            output.writestr(name, "".join(",".join(map(str, r)) + "\n" for r in rows))


def test_all_partitions_preserve_intervals_and_count_copies_once(tmp_path, monkeypatch):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    first = row(202401, 10)
    archive(
        tmp_path,
        {
            "ogora2024delimit.txt": [first],
            "part/b.TXT": [first, row(202401, 7, interval="S02")],
            "notes.pdf": [first],
        },
    )
    data = load_ogor_production(2024, 2024)
    assert list(data.MON_O_PROD_VOL) == [10, 7]
    assert data.attrs["duplicate_rows_dropped"] == 1


def test_renamed_member_and_conflicting_copies(tmp_path, monkeypatch):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    archive(tmp_path, {"part.txt": [row(202401, 8)]})
    assert load_ogor_production(2024, 2024).MON_O_PROD_VOL.sum() == 8
    archive(
        tmp_path,
        {
            "a.txt": [row(202401, 8)],
            "b.txt": [row(202401, 9)],
        },
    )
    with pytest.raises(ValueError, match="duplicate production key"):
        load_ogor_production(2024, 2024)


def test_empty_year_diagnosed(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    archive(tmp_path, {"empty.txt": []})
    with pytest.raises(FileNotFoundError):
        load_ogor_production(2024, 2024)
    assert "ogora2024delimit.zip" in caplog.text


def test_flag_other_products_without_changing_historical_basis(
    tmp_path, monkeypatch, caplog
):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    archive(
        tmp_path,
        {
            "ogora2024delimit.txt": [
                row(202401, 11, " o "),
                row(202401, 20, "G"),
                row(202401, 4, "C"),
            ]
        },
    )
    leases = pd.DataFrame({"LEASE_NUM": ["G00001"], "DEV_NAME": ["Example"]})
    data = load_ogor_production(2024, 2024)
    result = v30.aggregate_production_by_development(data, leases)
    assert list(result["Example"].oil_bbl) == [35]
    assert "Example: historical oil total includes 24 bbl from 2 rows" in caplog.text
    assert len(data) == 3


def test_current_bin_only_adds_uncovered_months(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    # Headerless .bin files store the first record in the column names.
    pd.DataFrame(columns=row(202401, 10)).to_pickle(tmp_path / "ogora2024delimit.bin")
    pd.DataFrame(
        [row(202401, 99), row(202402, 4), row(202501, 1)],
        columns=row(202312, 2),
    ).to_pickle(tmp_path / "ogoradelimit.bin")
    result = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    assert list(result.MON_O_PROD_VOL) == [10, 4]
    assert "202401" in caplog.text


def test_partial_month_retains_other_well(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    other = row(202401, 20)
    other[0], other[8] = "G00002", "123456789013"
    pd.DataFrame([row(202402, 2)], columns=row(202401, 10)).to_pickle(
        tmp_path / "ogora2024delimit.bin"
    )
    pd.DataFrame([row(202403, 4)], columns=other).to_pickle(
        tmp_path / "ogoradelimit.bin"
    )
    result = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    assert result.groupby("LEASE_NUMBER").MON_O_PROD_VOL.sum().to_dict() == {
        "G00001": 16,
        "G00002": 20,
    }


@pytest.mark.parametrize("yearly_start, rolling_start", [(2, 3), (0, 5)])
def test_partial_month_keeps_one_first_production_for_padded_api(
    tmp_path, monkeypatch, yearly_start, rolling_start
):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    monkeypatch.setattr(
        v30, "load_ogor_production", ops_timeline._load_ogor_from_bin_uncached
    )
    fixture = Path(__file__).parents[2] / "fixtures/bsee/gulf_uptime/ogoradelimit.csv"
    lines = fixture.read_text().splitlines(keepends=True)
    # Put the padded API in one inferred header and the other file's numeric body.
    for name, records in [
        ("ogora2026delimit.bin", lines[yearly_start:5]),
        ("ogoradelimit.bin", lines[rolling_start:6]),
    ]:
        BSEERefreshOrchestrator._read_csv_text("".join(records)).to_pickle(
            tmp_path / name
        )

    data = v30.load_ogor_production(np.int32(2026), np.int32(2026))
    well = data.loc[data.LEASE_NUMBER == "S00538"]
    assert well.MON_O_PROD_VOL.tolist() == [64, 154]
    assert well.MON_O_PROD_VOL.sum() == 218
    events = ops_timeline.derive_first_production_dates("S00538", "2026-02-28")
    assert events.API_WELL_NUMBER.tolist() == ["012032029300"]
    assert events.date.tolist() == [pd.Timestamp("2026-01-01")]
    assert well.API_WELL_NUMBER.tolist() == ["012032029300"] * 2


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(12032029300, "s"),
        np.datetime64("2026-01-01"),
        12032029300 + 0j,
        12032029300.5,
        "01203202930X",
        "1203202930",
        "0012032029300",
    ],
)
def test_legacy_bin_rejects_invalid_api_without_overlap(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    first = row(202601, 64)
    first[8] = bad
    pd.DataFrame([first], columns=first).to_pickle(tmp_path / "ogora2026delimit.bin")
    with pytest.raises(ValueError, match="API"):
        ops_timeline._load_ogor_from_bin_uncached(2026, 2026)


def test_zero_oil_rolling_well_is_absent_from_first_production(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    monkeypatch.setattr(
        v30, "load_ogor_production", ops_timeline._load_ogor_from_bin_uncached
    )
    fixture = (
        Path(__file__).parents[3]
        / "examples/workflows/bsee-production-summary/ogora2024_GC478.csv"
    )
    records = pd.read_csv(fixture, dtype=str, keep_default_na=False, nrows=2).rename(
        columns={
            "PROD_DATE": "PRODUCTION_DATE",
            "OIL_PRODUCTION": "MON_O_PROD_VOL",
            "GAS_PRODUCTION": "MON_G_PROD_VOL",
            "WATER_PRODUCTION": "MON_WTR_PROD_VOL",
        }
    )
    for name, index in [("ogora2024delimit.bin", 1), ("ogoradelimit.bin", 0)]:
        text = records.loc[[index], ops_timeline.OGOR_COLUMNS].to_csv(
            index=False, header=False
        )
        BSEERefreshOrchestrator._read_csv_text(text).to_pickle(tmp_path / name)

    events = ops_timeline.derive_first_production_dates("G35662", "2024-01-31")
    assert events.API_WELL_NUMBER.tolist() == ["608114068000"]
    assert events.date.tolist() == [pd.Timestamp("2024-01-01")]
    data = v30.load_ogor_production(np.int32(2024), np.int32(2024))
    assert data.set_index("API_WELL_NUMBER").MON_O_PROD_VOL.to_dict() == {
        "608114068000": 402181,
        "608114077600": 0,
    }


def test_zero_oil_interval_does_not_inflate_other_interval(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    rolling = row(202401, 0, interval="S02")
    rolling[3] = "0"
    for name, record in [
        ("ogora2024delimit.bin", row(202401, 1)),
        ("ogoradelimit.bin", rolling),
    ]:
        text = ",".join(map(str, record)) + "\n"
        BSEERefreshOrchestrator._read_csv_text(text).to_pickle(tmp_path / name)

    result = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    assert result.MON_O_PROD_VOL.sum() == 1
    assert result.PROD_INTERVAL_CD.tolist() == ["S01", "S02"]
    for column in ["MON_G_PROD_VOL", "MON_WTR_PROD_VOL", "INJECTION_VOLUME"]:
        assert pd.to_numeric(result[column]).tolist() == [0, 0]


def test_yearly_precedence_matches_only_the_same_interval(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    # As in the refresh script, the first row becomes text column labels,
    # while later rows have inferred numeric APIs and missing unit codes.
    yearly = [row(202401, 11)]
    rolling = [row(202401, 7, interval="S02"), row(202401, 99, product=" o ")]
    # A blank in the same column makes the agreement number a float.
    yearly[0][17] = rolling[0][17] = rolling[1][17] = "1234"
    rolling.append(row(202403, 4))
    for name, rows in [("ogora2024delimit.bin", yearly), ("ogoradelimit.bin", rolling)]:
        text = "".join(",".join(map(str, r)) + "\n" for r in rows)
        pd.read_csv(StringIO(text)).to_pickle(tmp_path / name)
    result = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    assert list(result.MON_O_PROD_VOL) == [11, 7, 4]


def test_padded_lease_in_rolling_header_matches_yearly_body(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    # July wells, intervals and oil from BSEE OGOR-A, p. 7 (2026-12-29).
    # https://www.data.bsee.gov/Production/Files/Production-A-2026.pdf
    # Other fields are synthetic.
    first = row(202607, 729, interval="S01")
    first[0], first[1], first[8] = "00016", "N019", "177194026000"
    second = row(202607, 4159, interval="D01")
    second[0], second[1], second[8] = "00016", "N020", "177194026101"
    for name, rows in [
        ("ogora2026delimit.bin", [first, second]),
        ("ogoradelimit.bin", [second]),
    ]:
        text = "".join(",".join(map(str, r)) + "\n" for r in rows)
        frame = BSEERefreshOrchestrator._read_csv_text(text)
        assert frame.columns[0] == "00016"
        if len(frame):
            assert frame.iat[0, 0] == 16
        frame.to_pickle(tmp_path / name)

    result = ops_timeline._load_ogor_from_bin_uncached(2026, 2026)
    assert result.MON_O_PROD_VOL.sum() == 4888
    assert list(result.COMPLETION_NAME) == ["N019", "N020"]


def test_padded_completion_in_rolling_header_matches_yearly_body(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    # July rows from BSEE OGOR-A Production-A-2026.pdf (2026-12-29):
    # p. 7 lease 00016, N019, API 177194026000, S01, 729 bbl, and p. 22
    # lease 00057, unit 8910029450, completion 013, API 177114140600, S06,
    # 1,227 bbl. https://www.data.bsee.gov/Production/Files/Production-A-2026.pdf
    # Other fields are synthetic.
    first = row(202607, 729, interval="S01")
    first[0], first[1], first[8] = "00016", "N019", "177194026000"
    second = row(202607, 1227, interval="S06")
    second[0], second[1], second[8] = "00057", "013", "177114140600"
    second[17] = "8910029450"
    for name, rows in [
        ("ogora2026delimit.bin", [first, second]),
        ("ogoradelimit.bin", [second]),
    ]:
        text = "".join(",".join(map(str, r)) + "\n" for r in rows)
        frame = BSEERefreshOrchestrator._read_csv_text(text)
        if len(frame):
            assert frame.columns[1] == "N019"
            assert frame.iat[0, 1] == 13
        else:
            assert frame.columns[1] == "013"
        frame.to_pickle(tmp_path / name)

    result = ops_timeline._load_ogor_from_bin_uncached(2026, 2026)
    # 729 + 1,227 = 1,956 bbl; each well month is counted once.
    assert result.MON_O_PROD_VOL.sum() == 1956
    assert len(result) == 2


@pytest.mark.parametrize("column", ["COMPLETION_NAME", "UNIT_AGT_NUMBER"])
def test_bin_padding_ignored_only_in_digit_only_codes(column):
    values = ["013", np.int32(13), np.float32(13), 13, "S013", "S13", "000", 0]
    frame = pd.DataFrame(
        [row(202607, 1) for _ in values], columns=ops_timeline.OGOR_COLUMNS
    )
    frame[column] = pd.Series(values, dtype=object)
    keys = ops_timeline._bin_record_keys(frame)
    assert keys.duplicated().tolist() == [
        False,
        True,
        True,
        True,
        False,
        False,
        False,
        True,
    ]
    assert frame[column].iloc[0] == "013"


@pytest.mark.parametrize("column", ["COMPLETION_NAME", "UNIT_AGT_NUMBER"])
@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.timedelta64(13, "D"),
        np.datetime64("2026-07-13"),
        13 + 0j,
        13.5,
        '01"3',
    ],
)
def test_bin_rejects_invalid_completion_and_unit_codes(column, bad):
    frame = pd.DataFrame([row(202607, 1)], columns=ops_timeline.OGOR_COLUMNS)
    frame[column] = pd.Series([bad], dtype=object)
    with pytest.raises(ValueError, match=column):
        ops_timeline._bin_record_keys(frame)


def test_bin_lease_padding_only_matches_equivalent_numeric_keys():
    leases = ["00016", np.int32(16), np.float32(16), "G00016", "00017", "00000", 0]
    frame = pd.DataFrame(
        [row(202607, 1) for _ in leases], columns=ops_timeline.OGOR_COLUMNS
    )
    frame["LEASE_NUMBER"] = pd.Series(leases, dtype=object)
    frame["UNIT_AGT_NUMBER"] = np.nan
    frame["UNIT_ALOC_SUFFIX"] = None
    keys = ops_timeline._bin_record_keys(frame)
    assert keys.duplicated().tolist() == [False, True, True, False, False, False, True]
    assert frame.LEASE_NUMBER.iloc[0] == "00016"


def test_bin_unit_only_rows_remain_distinct_from_zero_lease():
    frame = pd.DataFrame([row(202607, 1)] * 4, columns=ops_timeline.OGOR_COLUMNS)
    frame["LEASE_NUMBER"] = ["Unnamed: 0", None, "00000", np.int32(0)]
    frame["UNIT_AGT_NUMBER"] = ["1234", 1234.0, 1234, "1234"]
    keys = ops_timeline._bin_record_keys(frame)
    assert keys.duplicated().tolist() == [False, True, False, True]


def test_empty_numeric_bin_has_no_keys():
    frame = pd.DataFrame(columns=ops_timeline.OGOR_COLUMNS, dtype=np.int32)
    assert ops_timeline._bin_record_keys(frame).empty


@pytest.mark.parametrize(
    "column",
    [
        "API_WELL_NUMBER",
        "COMPLETION_NAME",
        "PRODUCTION_DATE",
        "PROD_INTERVAL_CD",
        "PRODUCT_CODE",
    ],
)
def test_bin_rejects_missing_required_key_column(column):
    frame = pd.DataFrame([row(202607, 1)] * 2, columns=ops_timeline.OGOR_COLUMNS)
    frame[column] = np.nan
    with pytest.raises(ValueError, match=column):
        ops_timeline._bin_record_keys(frame)


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(16, "D"),
        np.datetime64("2026-07-16"),
        16 + 0j,
        16.5,
        "16.5",
        '00"016',
        "not a lease",
    ],
)
def test_bin_rejects_invalid_lease_without_a_unit(bad):
    frame = pd.DataFrame([row(202607, 1)], columns=ops_timeline.OGOR_COLUMNS)
    frame["LEASE_NUMBER"] = pd.Series([bad], dtype=object)
    with pytest.raises(ValueError, match="LEASE_NUMBER"):
        ops_timeline._bin_record_keys(frame)


def test_bin_days_on_prod_are_numeric(tmp_path, monkeypatch):
    """c126 round 3: DAYS_ON_PROD stayed text, so a groupby max of "9" and
    "15" gave "9" and the sum concatenated to "915"."""
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    first = row(202401, 10)
    second = row(202401, 20)
    second[3] = '"15"'
    third = row(202402, 5)
    third[3] = ""
    pd.DataFrame([second, third], columns=first).to_pickle(
        tmp_path / "ogora2024delimit.bin"
    )
    result = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    days = result.DAYS_ON_PROD
    assert pd.api.types.is_float_dtype(days)
    assert list(days[:2]) == [10.0, 15.0]
    assert pd.isna(days.iloc[2])  # blank stays unknown, not 0


@pytest.mark.parametrize("bad", ['1"5', "abc", '"1"5"'])
def test_bin_malformed_days_on_prod_raise(tmp_path, monkeypatch, bad):
    """c126 round 4: every inner quote was deleted, so '1"5' became 15
    (1,000 bbl/d at both bounds), and 'abc' became a silent NaN."""
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    rows = [row(202400 + m, 15000) for m in range(1, 7)]
    for r in rows:
        r[3] = bad
    pd.DataFrame(rows[1:], columns=rows[0]).to_pickle(tmp_path / "ogora2024delimit.bin")
    with pytest.raises(ValueError, match="DAYS_ON_PROD has non-numeric"):
        ops_timeline._load_ogor_from_bin_uncached(2024, 2024)


def _yearly_bin_with_a_second_february(tmp_path, february, name="ogora2024delimit.bin"):
    rows = []
    for m, d in enumerate([31, 29, 31, 30, 31, 30], 1):
        r = row(202400 + m, 1000 * d)
        r[3] = str(d)
        rows.append(r)
    rows.append(row(february, 29000, interval="S02"))
    rows[-1][3] = "29"
    pd.DataFrame(rows[1:], columns=rows[0]).to_pickle(tmp_path / name)


@pytest.mark.parametrize(
    "bad", ["2024/02", "202413", "abc", "202402.5", 20240201, "99902"]
)
def test_bin_unreadable_production_date_raises(tmp_path, monkeypatch, bad):
    """c126 round 6: "2024/02" became NaN, the adapter's groupby dropped the
    row and 29,000 bbl vanished: 211,000 bbl loaded, six rates of 1,000."""
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    _yearly_bin_with_a_second_february(tmp_path, bad)
    with pytest.raises(ValueError, match="PRODUCTION_DATE"):
        ops_timeline._load_ogor_from_bin_uncached(2024, 2024)


def test_bin_quoted_production_date_reaches_the_adapter(tmp_path, monkeypatch):
    """Control: a valid second February gives 58,000/29 = 2,000 bbl/d."""
    from worldenergydata.bsee.analysis.forecasting.bsee_decline_adapter import (
        BseeDeclineAdapter,
    )

    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    _yearly_bin_with_a_second_february(tmp_path, '"202402"')
    df = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    assert df.MON_O_PROD_VOL.sum() == 211000
    ts = BseeDeclineAdapter().extract_from_dataframe(df)
    np.testing.assert_allclose(ts.rates, [1000, 2000, 1000, 1000, 1000, 1000])
    np.testing.assert_allclose(ts.rates_low, ts.rates)
    assert ts.ambiguous_periods == 0


def _benchmark_cut(df):
    """The well benchmark's date selection with an explicit end date."""
    return df[(df["date"] >= "2000-09-01") & (df["date"] <= "2024-06-30")]


@pytest.mark.parametrize("bad", [20240201, "20240201", ""])
def test_rolling_bin_bad_or_blank_month_with_volume_raises(tmp_path, monkeypatch, bad):
    """c126 round 7: in the rolling file, 20240201 passed the month check
    (remainder 1) and was dropped as year 202402; a blank month was kept with
    date NaT and the benchmark's date window dropped it. Either way February's
    second 29,000 bbl vanished: 182,000 bbl selected, six rates of 1,000."""
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    _yearly_bin_with_a_second_february(tmp_path, bad, "ogoradelimit.bin")
    with pytest.raises(ValueError, match="PRODUCTION_DATE"):
        ops_timeline._load_ogor_from_bin_uncached(2024, 2024)


@pytest.mark.parametrize("good", ['"202402"', 202402, 202402.0])
def test_rolling_bin_valid_month_reaches_the_fit(tmp_path, monkeypatch, good):
    """Controls: quoted, integer and integral-float months survive selection
    and give February 58,000/29 = 2,000 bbl/d."""
    from worldenergydata.bsee.analysis.forecasting.bsee_decline_adapter import (
        BseeDeclineAdapter,
    )

    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    _yearly_bin_with_a_second_february(tmp_path, good, "ogoradelimit.bin")
    df = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    cut = _benchmark_cut(df)
    assert df.MON_O_PROD_VOL.sum() == cut.MON_O_PROD_VOL.sum() == 211000
    ts = BseeDeclineAdapter().extract_from_dataframe(cut)
    np.testing.assert_allclose(ts.rates, [1000, 2000, 1000, 1000, 1000, 1000])
    np.testing.assert_allclose(ts.rates_low, ts.rates)
    assert ts.ambiguous_periods == 0


@pytest.mark.parametrize("name", ["ogora2024delimit.bin", "ogoradelimit.bin"])
def test_bin_blank_month_without_volume_is_harmless(tmp_path, monkeypatch, name):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    pd.DataFrame([row("", 0)], columns=row(202401, 10)).to_pickle(tmp_path / name)
    df = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    assert df.MON_O_PROD_VOL.sum() == 10


def test_bin_blank_month_with_volume_raises_in_yearly_file(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    pd.DataFrame([row("", 7)], columns=row(202401, 10)).to_pickle(
        tmp_path / "ogora2024delimit.bin"
    )
    with pytest.raises(ValueError, match="blank PRODUCTION_DATE"):
        ops_timeline._load_ogor_from_bin_uncached(2024, 2024)


@pytest.mark.parametrize("july", ['"202407"', 202407])
def test_latest_month_reads_a_quoted_header_month(tmp_path, monkeypatch, july):
    """c126 round 7: a quoted last month in the header row was coerced to NaN,
    so the default end date was 2024-06-30 and July's 31,000 bbl were cut."""
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    _yearly_bin_with_a_second_february(tmp_path, 202402)
    header = row(july, 31000)
    header[3] = "31"
    pd.DataFrame([], columns=header).to_pickle(tmp_path / "ogoradelimit.bin")
    end = ops_timeline.month_end_str(ops_timeline.detect_latest_ogor_month())
    assert end == "2024-07-31"
    df = ops_timeline._load_ogor_from_bin_uncached(2000, 2025)
    assert df.MON_O_PROD_VOL.sum() == 242000
    assert df.loc[df.date <= end, "MON_O_PROD_VOL"].sum() == 242000


def test_latest_month_refuses_an_unreadable_month(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    _yearly_bin_with_a_second_february(tmp_path, "20240701")
    with pytest.raises(ValueError, match="PRODUCTION_DATE"):
        ops_timeline.detect_latest_ogor_month()


@pytest.mark.parametrize("name", ["ogoradelimit.bin", "ogora2024delimit.bin"])
@pytest.mark.parametrize("bad", [240201, "240201", "167709"])
def test_bin_month_outside_the_date_type_raises(tmp_path, monkeypatch, name, bad):
    """c126 round 8: 240201 passed the six-digit check, latest-month detection
    gave 2402-01-31, and the loader's date became NaT, so the benchmark
    selection kept 182,000 of 211,000 bbl (29,000 lost) and six rates of
    1,000. 167709 starts before the earliest datetime64[ns], 1677-09-21."""
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    _yearly_bin_with_a_second_february(tmp_path, bad, name)
    with pytest.raises(ValueError, match=f"PRODUCTION_DATE.*{bad}"):
        ops_timeline.detect_latest_ogor_month()
    with pytest.raises(ValueError, match=f"PRODUCTION_DATE.*{bad}"):
        ops_timeline._load_ogor_from_bin_uncached(2000, 2402)


@pytest.mark.parametrize("name", ["ogoradelimit.bin", "ogora2024delimit.bin"])
def test_bin_every_loaded_month_has_a_date(tmp_path, monkeypatch, name):
    """Control: 202402 loads 211,000 bbl with no NaT date and ends 2024-06-30."""
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    _yearly_bin_with_a_second_february(tmp_path, 202402, name)
    end = ops_timeline.month_end_str(ops_timeline.detect_latest_ogor_month())
    assert end == "2024-06-30"
    df = ops_timeline._load_ogor_from_bin_uncached(2000, 2025)
    assert df.date.notna().all()
    cut = df[(df.date >= "2000-09-01") & (df.date <= end)]
    assert df.MON_O_PROD_VOL.sum() == cut.MON_O_PROD_VOL.sum() == 211000


def _fixture_bins(tmp_path, rolling_interval=None):
    """Fixture records 1-4 as the yearly BIN and records 3-4 as the rolling one."""
    fixture = (
        Path(__file__).parents[1] / "analysis" / "fixtures" / "ogor_small_sample.csv"
    )
    lines = [line for line in fixture.read_text().splitlines() if line.strip()]
    rolling = lines[2:4]
    if rolling_interval is not None:
        fields = rolling[0].split(",")
        fields[15] = f'"{rolling_interval}"'
        rolling[0] = ",".join(fields)
    for name, rows in [
        ("ogora2024delimit.bin", lines[:4]),
        ("ogoradelimit.bin", rolling),
    ]:
        text = "\n".join(rows) + "\n"
        BSEERefreshOrchestrator._read_csv_text(text).to_pickle(tmp_path / name)


def test_rolling_header_completion_equal_to_interval_counts_once(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    # February API 608000000001 has completion S01 and interval S01, 100 bbl.
    # read_csv labels the repeated header field S01.1.
    _fixture_bins(tmp_path)
    result = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    by_month = result.groupby("PRODUCTION_DATE").MON_O_PROD_VOL.sum()
    # January 155 + 155 = 310; February 100 + 45 = 145; total 455.
    assert by_month.to_dict() == {202401: 310, 202402: 145}
    assert result.MON_O_PROD_VOL.sum() == 455


def test_rolling_header_with_a_distinct_interval_is_retained(tmp_path, monkeypatch):
    monkeypatch.setattr(ops_timeline, "_ogor_bin_dir", lambda: tmp_path)
    # Control: the rolling S01 record on interval S02 is a different record.
    _fixture_bins(tmp_path, rolling_interval="S02")
    result = ops_timeline._load_ogor_from_bin_uncached(2024, 2024)
    # 310 + 145 from the yearly file + 100 bbl on interval S02 = 555.
    assert result.MON_O_PROD_VOL.sum() == 555
    assert sorted(result.PROD_INTERVAL_CD.astype(str)) == ["S01"] * 4 + ["S02"]


def _labels(**changes):
    from worldenergydata.bsee.data.ogor import OGOR_COLUMN_NAMES

    labels = [str(i + 100) for i in range(len(OGOR_COLUMN_NAMES))]
    for name, value in changes.items():
        labels[OGOR_COLUMN_NAMES.index(name)] = value
    return labels


@pytest.mark.parametrize(
    "changes, restored",
    [
        # Repeated code: completion S01, interval S01.1 -> S01.
        (
            {"COMPLETION_NAME": "S01", "PROD_INTERVAL_CD": "S01.1"},
            {"PROD_INTERVAL_CD": "S01"},
        ),
        # Third copy of a code: X, X.1, X.2.
        (
            {
                "COMPLETION_NAME": "X",
                "PROD_INTERVAL_CD": "X.1",
                "UNIT_ALOC_SUFFIX": "X.2",
            },
            {"PROD_INTERVAL_CD": "X", "UNIT_ALOC_SUFFIX": "X"},
        ),
        # No earlier field S01, a zero-padded or empty count: keep the label.
        ({"PROD_INTERVAL_CD": "S01.1"}, {}),
        ({"COMPLETION_NAME": "S01", "PROD_INTERVAL_CD": "S01.01"}, {}),
        ({"COMPLETION_NAME": "S01", "PROD_INTERVAL_CD": "S01."}, {}),
        # Restoring would not reproduce the stored labels: keep them.
        ({"COMPLETION_NAME": "X", "PROD_INTERVAL_CD": "X.2"}, {}),
        # Repeated volumes can be nonzero and padded, too.
        (
            {"MON_G_PROD_VOL": "000000012", "MON_WTR_PROD_VOL": "000000012.1"},
            {"MON_WTR_PROD_VOL": "000000012"},
        ),
    ],
)
def test_header_codes_restore_renamed_fields(changes, restored):
    from worldenergydata.bsee.data.ogor import _header_codes

    stored = _labels(**changes)
    assert _header_codes(stored) == _labels(**{**changes, **restored})


@pytest.mark.parametrize(
    "label", [np.int32(1), 1, 1.5, np.nan, None, True, np.timedelta64(1), 1 + 2j]
)
def test_header_codes_keep_non_text_labels(label):
    from worldenergydata.bsee.data.ogor import _header_codes

    stored = _labels(PROD_INTERVAL_CD=label)
    assert _header_codes(stored) == stored


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "D"),
        np.datetime64("2024-01-01"),
        1 + 0j,
        '1"2',
        "nan",
        "inf",
        "0.2",
    ],
)
def test_header_rejects_invalid_or_ambiguous_volume(bad):
    from worldenergydata.bsee.data.ogor import _header_codes

    with pytest.raises(ValueError, match="MON_O_PROD_VOL"):
        _header_codes(_labels(DAYS_ON_PROD="0", MON_O_PROD_VOL=bad))


@pytest.mark.parametrize("labels", ["not a header", ["0"] * 18, ["0"] * 20])
def test_header_rejects_malformed_shape(labels):
    from worldenergydata.bsee.data.ogor import _header_codes

    with pytest.raises(ValueError, match="19 OGOR-A"):
        _header_codes(labels)
