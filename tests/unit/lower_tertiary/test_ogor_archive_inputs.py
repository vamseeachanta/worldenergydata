"""Small, headerless OGOR-A examples for the canonical production path (#875)."""

from zipfile import ZipFile

import pandas as pd
import pytest

from worldenergydata.lower_tertiary import ops_timeline
from worldenergydata.lower_tertiary import v30_reproducer as v30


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
    data = v30.load_ogor_production(2024, 2024)
    assert list(data.MON_O_PROD_VOL) == [10, 7]
    assert data.attrs["duplicate_rows_dropped"] == 1


def test_renamed_member_and_conflicting_copies(tmp_path, monkeypatch):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    archive(tmp_path, {"part.txt": [row(202401, 8)]})
    assert v30.load_ogor_production(2024, 2024).MON_O_PROD_VOL.sum() == 8
    archive(
        tmp_path,
        {
            "a.txt": [row(202401, 8)],
            "b.txt": [row(202401, 9)],
        },
    )
    with pytest.raises(ValueError, match="duplicate production key"):
        v30.load_ogor_production(2024, 2024)


def test_empty_year_diagnosed(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    archive(tmp_path, {"empty.txt": []})
    with pytest.raises(FileNotFoundError):
        v30.load_ogor_production(2024, 2024)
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
    data = v30.load_ogor_production(2024, 2024)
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
