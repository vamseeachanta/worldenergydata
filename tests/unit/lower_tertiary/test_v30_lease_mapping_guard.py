"""Canonical V30 OGOR path: no silent misattribution or invented zeros (#875).

B12 in #875: the lease-to-development mapping was an unguarded ``dict(zip())``.
A lease listed under two developments went to whichever came last, and a lease
with no development name had its rows dropped by the groupby. Separately, an
oil volume that could not be read (for example "1,234") became 0 bbl.
"""

from datetime import date
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from worldenergydata.lower_tertiary import v30_financial_reproducer as financial
from worldenergydata.lower_tertiary import v30_reproducer as v30

# Bind the ZIP reader before data-backed tests switch the module to its .bin fallback.
from worldenergydata.lower_tertiary.v30_reproducer import load_ogor_production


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


@pytest.fixture
def field(monkeypatch):
    project = {"display_name": "A", "first_oil": "2024-01-01", "producers": 1}
    baseline = {"projects": {"a": project}}
    leases = pd.DataFrame(
        {"LEASE_NUM": ["G00001"], "LEASE_NAME": ["Test"], "DEV_NAME": ["A "]}
    )
    data = pd.concat([ogor("G00001", 300_000, 202301), ogor("G00001", 5_000)])
    data["API_WELL_NUMBER"] = "123456789012"
    data["AREA_CODE_BLOCK_NUM"] = "A1"
    for module in (v30, financial):
        monkeypatch.setattr(module, "load_golden_baseline", lambda: baseline)
        monkeypatch.setattr(module, "load_v30_leases", lambda: leases)
        monkeypatch.setattr(module, "load_ogor_production", lambda **kwargs: data)
    drilling = pd.DataFrame(
        columns=[
            "LEASE_NAME",
            "SURF_LEASE_NUM",
            "WELL_SPUD_DATE",
            "DRILLING_DAYS",
            "COMPLETION_DAYS",
        ]
    )
    prices = pd.DataFrame({"Month": data["date"], "WTI_USD": 60.0})
    assumptions = pd.DataFrame({"DEV_SYSTEM": ["default"], "SURF_PER_WELL_MM": [10]})
    monkeypatch.setattr(financial, "load_v30_drilling", lambda: drilling)
    monkeypatch.setattr(financial, "load_v30_wti_prices", lambda: prices)
    monkeypatch.setattr(financial, "_load_assumptions_wide", lambda: assumptions)
    return baseline


@pytest.mark.parametrize("padded", ["override", "baseline", "request"])
def test_first_oil_matches_across_financials(field, padded):
    if padded == "baseline":
        field["projects"]["a"]["display_name"] = " A "
    name = " A " if padded == "request" else "A"
    overrides = {"A " if padded == "override" else "A": "2023-01-01"}
    margin = 60 * (1 - 0.1875) - 4
    expected = 300_000 * margin - 10_000_000 + 5_000 * margin / 1.10
    timeline = financial.build_field_npv_timeline(
        name, first_oil_overrides=overrides, wti_price_multiplier=np.int32(1)
    )
    unpadded = financial.build_field_npv_timeline(
        "A", first_oil_overrides={"A": "2023-01-01"}
    )
    assert timeline["terminal_npv_usd"] == pytest.approx(expected, abs=0.005)
    pd.testing.assert_frame_equal(timeline["timeline"], unpadded["timeline"])
    assert timeline["first_oil"] == pd.Timestamp("2023-01-01")
    assert timeline["oil_bbl_total"] == 305_000
    summary = financial.reproduce_v30_financials(first_oil_overrides=overrides)["A"]
    assert summary["npv_usd"] == pytest.approx(expected, abs=0.005)
    stack = financial.build_well_npv_stackup(name, first_oil_overrides=overrides)
    assert stack["sum_well_npv_usd"] == pytest.approx(expected, abs=0.005)
    assert stack["field_oil_bbl"] == 305_000


@pytest.mark.parametrize("source", ["baseline", "override"])
@pytest.mark.parametrize("reverse", [True, False])
def test_conflicting_first_oil_is_order_independent(field, source, reverse):
    items = [("A", "2024-02-01"), ("A ", "2024-01-01")]
    if reverse:
        items.reverse()
    overrides = dict(items)
    if source == "baseline":
        field["projects"] = {
            str(i): {"display_name": name, "first_oil": date}
            for i, (name, date) in enumerate(items)
        }
        overrides = {"A": "2023-01-01"}
    with pytest.raises(ValueError, match="conflicting first_oil.*A"):
        v30.reproduce_v30_production(first_oil_overrides=overrides)


NON_NUMBERS = [
    "",
    "  ",
    True,
    np.bool_(False),
    np.ma.masked,
    np.nan,
    pd.NA,
    pd.NaT,
    np.timedelta64(1, "D"),
    np.datetime64("2024-01-01"),
    pd.Timestamp("2024-01-01"),
    1 + 2j,
]
INVALID_SCALARS = [*NON_NUMBERS, np.int32(1)]


@pytest.mark.parametrize(
    "bad", [None, *INVALID_SCALARS, "NaT", "12:00", "2024-02-30", "bad"]
)
def test_invalid_first_oil_override_raises(field, bad):
    with pytest.raises(ValueError, match="first_oil"):
        v30.reproduce_v30_production(first_oil_overrides={"A ": bad})


@pytest.mark.parametrize("bad", [*INVALID_SCALARS, "NaT", "12:00", "bad"])
def test_invalid_baseline_first_oil_raises(field, bad):
    field["projects"]["a"]["first_oil"] = bad
    with pytest.raises(ValueError, match="first_oil"):
        v30.reproduce_v30_production()


@pytest.mark.parametrize("bad", [None, *INVALID_SCALARS])
def test_invalid_baseline_display_name_raises(field, bad):
    field["projects"]["a"]["display_name"] = bad
    with pytest.raises(ValueError, match="display_name"):
        v30.reproduce_v30_production()


@pytest.mark.parametrize(
    "bad", [None, np.nan, True, np.bool_(False), " ", np.timedelta64(1, "D")]
)
def test_invalid_override_name_raises(field, bad):
    with pytest.raises(ValueError, match="display_name"):
        v30.reproduce_v30_production(first_oil_overrides={bad: "2023-01-01"})


@pytest.mark.parametrize("bad", [*INVALID_SCALARS, "2024-01", "2024-02-30"])
def test_invalid_end_date_raises(field, bad):
    with pytest.raises(ValueError, match="end_date"):
        v30.reproduce_v30_production(end_date=bad)


@pytest.mark.parametrize("bad", [None, *NON_NUMBERS, "1.0", np.inf])
def test_invalid_price_multiplier_raises(field, bad):
    with pytest.raises(ValueError, match="wti_price_multiplier"):
        financial.build_field_npv_timeline("A", wti_price_multiplier=bad)


def test_equal_cutoffs_and_optional_baseline_dates(field):
    field["projects"].update(
        {
            "b": {"display_name": "B", "first_oil": None},
            "c": {"display_name": "C"},
            "alias": {"display_name": " A ", "first_oil": date(2024, 1, 1)},
        }
    )
    overrides = {"A": "2023-01-01", " A ": "2023-01-01"}
    assert v30._build_first_oil_map(field, overrides) == {
        "A": pd.Timestamp("2023-01-01")
    }
    assert v30._build_first_oil_map(field) == {"A": pd.Timestamp("2024-01-01")}


@pytest.mark.parametrize("param", ["first_oil_overrides", "baseline", "leases_df"])
def test_invalid_production_input_container_raises(field, param):
    with pytest.raises(ValueError, match=param):
        v30.reproduce_v30_production(**{param: False})


@pytest.mark.parametrize("param", ["dev_name", "input_set"])
def test_invalid_financial_name_raises(field, param):
    args = {"dev_name": "A", param: pd.NA}
    with pytest.raises(ValueError, match=param):
        financial.build_field_npv_timeline(**args)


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
        load_ogor_production(2024, 2024)


def test_blank_oil_volume_stays_zero(tmp_path, monkeypatch):
    """Control: a blank volume on an OGOR-A row means no oil reported."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "", '"7"'])
    data = load_ogor_production(2024, 2024)
    assert data.MON_O_PROD_VOL.tolist() == [10.0, 0.0, 7.0]


def test_padded_blank_and_integer_oil_volumes(tmp_path, monkeypatch):
    """Control: spaces around a value or a blank are trimmed; integers stay int64."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, [" 10 ", "7"])
    data = load_ogor_production(2024, 2024)
    assert data.MON_O_PROD_VOL.tolist() == [10, 7]
    assert data.MON_O_PROD_VOL.dtype == np.int64
    _archive(tmp_path, ["10", "   "])
    assert load_ogor_production(2024, 2024).MON_O_PROD_VOL.tolist() == [10.0, 0.0]


@pytest.mark.parametrize("column", ["DEV_NAME", "LEASE_NUM"])
@pytest.mark.parametrize("bad", [True, np.bool_(False), np.timedelta64(1, "D"), 1 + 2j])
def test_invalid_lease_identifiers_are_not_coerced_to_names(column, bad):
    leases = pd.DataFrame({"LEASE_NUM": ["G00001"], "DEV_NAME": ["A"]})
    leases[column] = [bad]
    with pytest.raises(ValueError, match=column):
        v30.aggregate_production_by_development(two_leases(), leases)
