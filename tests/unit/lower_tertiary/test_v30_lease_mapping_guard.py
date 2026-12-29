"""Canonical V30 OGOR path: no silent misattribution or invented zeros (#875).

B12 in #875: the lease-to-development mapping was an unguarded ``dict(zip())``.
A lease listed under two developments went to whichever came last, and a lease
with no development name had its rows dropped by the groupby. Separately, an
oil volume that could not be read (for example "1,234") became 0 bbl.
"""

from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from worldenergydata.lower_tertiary import v30_reproducer as v30


def ogor(lease, oil, period=202401, interval="S01"):
    return pd.DataFrame(
        {
            "LEASE_NUMBER": [lease],
            "PRODUCT_CODE": ["O"],
            "MON_O_PROD_VOL": [oil],
            "date": [pd.Timestamp(f"{str(period)[:4]}-{str(period)[4:]}-01")],
        }
    )


def two_leases():
    return pd.concat([ogor("G00001", 10.0), ogor("G00002", 5.0)], ignore_index=True)


def test_lease_under_two_developments_raises():
    leases = pd.DataFrame(
        {"LEASE_NUM": ["G00001", "G00002", "G00001"], "DEV_NAME": ["A", "A", "B"]}
    )
    # Before the fix: {"A": 5, "B": 10}, G00001 silently moved to B.
    with pytest.raises(ValueError, match="G00001.*A.*B"):
        v30.aggregate_production_by_development(two_leases(), leases)


@pytest.mark.parametrize("missing", [None, np.nan, pd.NA, "", "  "])
def test_lease_without_development_name_raises(missing):
    leases = pd.DataFrame(
        {"LEASE_NUM": ["G00001", "G00002"], "DEV_NAME": ["A", missing]}
    )
    # Before the fix: a null name gave {"A": 10} and lost the 5 bbl on G00002;
    # "" or "  " kept the 5 bbl under an unnamed development.
    with pytest.raises(ValueError, match="G00002"):
        v30.aggregate_production_by_development(two_leases(), leases)


@pytest.mark.parametrize("override", [False, True], ids=["baseline", "override"])
def test_padded_development_keeps_first_oil_cutoff(monkeypatch, override):
    name = "A "
    leases = pd.DataFrame({"LEASE_NUM": ["G00001"], "DEV_NAME": [name]})
    data = pd.concat([ogor("G00001", 5), ogor("G00001", 10, 202402)])
    monkeypatch.setattr(v30, "load_ogor_production", lambda **kwargs: data)
    cutoff = "2024-02-01"
    project = {
        "display_name": "A" if override else name,
        "first_oil": "2024-01-01" if override else cutoff,
    }
    results = v30.reproduce_v30_production(
        leases_df=leases,
        baseline={"projects": {"a": project}},
        first_oil_overrides={name: cutoff} if override else None,
    )
    result = results["A"]
    assert result["total_oil_bbl"] == 10
    assert result["months"] == 1
    assert result["first_date"] == pd.Timestamp(cutoff)


def test_missing_development_column_raises():
    leases = pd.DataFrame({"LEASE_NUM": ["G00001"]})
    with pytest.raises(ValueError, match="DEV_NAME"):
        v30.aggregate_production_by_development(two_leases(), leases)


def test_repeated_identical_mapping_and_int32_volumes_still_aggregate():
    """Control: a lease listed twice under the same development is one lease."""
    leases = pd.DataFrame(
        {"LEASE_NUM": ["G00001", "G00002", "G00001"], "DEV_NAME": ["A", "A", "A"]}
    )
    data = two_leases()
    data["MON_O_PROD_VOL"] = data["MON_O_PROD_VOL"].astype(np.int32)
    result = v30.aggregate_production_by_development(data, leases)
    assert list(result) == ["A"]
    assert result["A"].oil_bbl.tolist() == [15]


def _archive(root, oil_values):
    rows = []
    for i, oil in enumerate(oil_values):
        r = [
            "G00001",
            "A",
            "202401",
            "10",
            "O",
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
            f"S0{i}",
            "",
            "",
            "",
        ]
        rows.append(",".join(r))
    with ZipFile(root / "ogora2024delimit.zip", "w") as output:
        output.writestr("ogora2024delimit.txt", "\n".join(rows) + "\n")


@pytest.mark.parametrize(
    "bad",
    # NULL, NaN, none and <NA> were read as missing (pandas NA rules or the
    # old exemption list) and '"1""2"' (text 1"2) lost its quote to give 12.
    ['"1,234"', "abc", "inf", "-inf", "NULL", "NaN", "none", "<NA>", '"1""2"'],
)
def test_unreadable_oil_volume_raises(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", bad])
    # Before the fix: total 10 bbl (the value became 0), or 22 bbl for 1"2.
    with pytest.raises(ValueError, match="MON_O_PROD_VOL"):
        v30.load_ogor_production(2024, 2024)


def test_blank_oil_volume_stays_zero(tmp_path, monkeypatch):
    """Control: a blank volume on an OGOR-A row means no oil reported."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "", '"7"'])
    data = v30.load_ogor_production(2024, 2024)
    assert data.MON_O_PROD_VOL.tolist() == [10.0, 0.0, 7.0]


def test_padded_blank_and_integer_oil_volumes(tmp_path, monkeypatch):
    """Control: spaces around a value or a blank are trimmed; integers stay int64."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, [" 10 ", "7"])
    data = v30.load_ogor_production(2024, 2024)
    assert data.MON_O_PROD_VOL.tolist() == [10, 7]
    assert data.MON_O_PROD_VOL.dtype == np.int64
    _archive(tmp_path, ["10", "   "])
    assert v30.load_ogor_production(2024, 2024).MON_O_PROD_VOL.tolist() == [10.0, 0.0]
