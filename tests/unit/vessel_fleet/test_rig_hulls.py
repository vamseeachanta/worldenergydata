"""One hull per rig: sourced owner and status, unique IMO numbers."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from worldenergydata.vessel_fleet import ownership, rig_hulls, selection


@pytest.fixture(scope="module")
def hulls():
    return rig_hulls.load_hulls()


@pytest.fixture(scope="module")
def links():
    return rig_hulls.load_name_links()


@pytest.fixture(scope="module")
def rigs():
    return pd.read_parquet(rig_hulls.CURATED / "drilling_rigs.parquet")


@pytest.fixture
def small():
    hull = {
        "HULL_NAME": "Rig One",
        "IMO_NUMBER": "9618915",
        "IMO_SOURCE_URL": "https://example.com/imo",
        "OWNER": "Owner",
        "RIG_STATUS": "contracted",
        "SOURCE_URL": "https://example.com/rig",
        "ACCESS_DATE": "2026-12-18",
    }
    link = {
        "RIG_NAME": "OLD NAME",
        "HULL_NAME": "Rig One",
        "SOURCE_URL": "https://example.com/rename",
        "ACCESS_DATE": "2026-12-18",
        "REASON_UNRESOLVED": "",
    }
    return hull, link


def test_imo_check_digit():
    # 9*7 + 6*6 + 1*5 + 8*4 + 9*3 + 1*2 = 165, so the last digit is 5.
    assert rig_hulls.imo_is_valid("9618915")
    assert not rig_hulls.imo_is_valid("9618916")
    assert not rig_hulls.imo_is_valid("961891")
    assert not rig_hulls.imo_is_valid(None)
    # Sum 0 gives check digit 0, and 0*7 + 9*6 + 0*5 + 7*4 + 4*3 + 7*2 = 108
    # gives 8: both pass the check digit, but a leading 0 is treated as
    # unallocated (assumed).
    assert not rig_hulls.imo_is_valid("0000000")
    assert not rig_hulls.imo_is_valid("0907478")
    # Fullwidth digits of 9618915.
    assert not rig_hulls.imo_is_valid("\uff19\uff16\uff11\uff18\uff19\uff11\uff15")


def test_leading_zero_rule_is_marked_assumed():
    # No official source names the allocated range, so the docstring must not
    # state the leading-0 refusal as fact (after-merge read of #2769).
    doc = " ".join(rig_hulls.imo_is_valid.__doc__.split())
    assert "assumed: no allocated IMO ship number starts with 0" in doc
    assert "A.1117(30)" in doc
    assert "neither is an allocated IMO number" not in doc


def test_every_rig_since_2015_has_an_owner_or_a_reason(rigs, links):
    last = pd.to_datetime(rigs["LAST_WAR_DATE"], format="mixed")
    recent = rigs[last >= "2015-01-01"]
    assert len(recent) == 143
    reasons = {
        rig_hulls.rig_key(name): reason
        for name, reason in zip(links["RIG_NAME"], links["REASON_UNRESOLVED"])
    }
    for row in recent.itertuples():
        if row.HULL_NAME:
            assert row.OWNER and row.RIG_STATUS
        else:
            assert reasons[rig_hulls.rig_key(row.RIG_NAME)]


def test_no_hull_has_two_owners_or_imo_numbers(rigs):
    linked = rigs[rigs["HULL_NAME"].notna()]
    per_hull = linked.groupby("HULL_NAME")[["OWNER", "IMO_NUMBER"]]
    assert (per_hull.nunique(dropna=True) <= 1).all().all()
    assert (per_hull.nunique(dropna=False) == 1).all().all()
    numbered = linked[linked["IMO_NUMBER"].notna()]
    assert (numbered.groupby("IMO_NUMBER")["HULL_NAME"].nunique() == 1).all()


def test_renamed_rigs_share_a_hull(rigs):
    hull = rigs.dropna(subset=["HULL_NAME"]).set_index("RIG_NAME")["HULL_NAME"]
    for old, new in (
        ("DIAMOND OCEAN BLACKHAWK", "Noble BlackHawk"),
        ("ROWAN RELENTLESS", "VALARIS DS-18"),
        ("ENSCO 8505", "VALARIS DPS-5"),
        ("HERCULES 350", "WFD 350"),
        ("PACIFIC SHARAV", "Noble Stanley Lafosse"),
    ):
        assert hull[old] == new


def test_current_owners_agree_with_the_spec_fleet(hulls):
    fleet = selection.load_spec_fleet()
    spec = {
        rig_hulls.rig_key(name): owner
        for name, owner in zip(fleet["VESSEL_NAME"], fleet["OWNER"])
    }
    for hull in hulls.itertuples():
        owner = spec.get(rig_hulls.rig_key(hull.HULL_NAME))
        if owner:
            assert owner == hull.OWNER, hull.HULL_NAME


def test_contractors_that_had_no_rows_are_present(rigs):
    counts = rigs["OWNER"].value_counts()
    assert counts["Foresea"] == 5
    assert counts["Arabian Drilling"] == 10
    assert counts["Constellation Oil Services"] == 7


def test_curated_table_is_up_to_date(rigs):
    fresh = rig_hulls.add_missing_hulls(
        rig_hulls.apply_hulls(ownership.apply_ownership(rigs))
    )
    pd.testing.assert_frame_equal(fresh, rigs)
    columns = ["HULL_NAME", "OWNER", "RIG_STATUS", "IMO_NUMBER"]
    exported = pd.read_csv(
        rig_hulls.CURATED / "drilling_rigs.csv",
        dtype=str,
        keep_default_na=False,
        usecols=columns,
    )
    pd.testing.assert_frame_equal(exported[columns], rigs[columns].fillna(""))


def test_dates_are_in_range(hulls):
    for row in hulls.itertuples():
        status = date.fromisoformat(row.STATUS_DATE)
        assert date(2018, 1, 1) <= status <= date.fromisoformat(row.ACCESS_DATE)


@pytest.mark.parametrize(
    ("hull_change", "link_change"),
    [
        ({"IMO_NUMBER": "9618916"}, {}),
        ({"IMO_SOURCE_URL": ""}, {}),
        ({"OWNER": ""}, {}),
        ({"RIG_STATUS": "busy"}, {}),
        ({"SOURCE_URL": "http://example.com"}, {}),
        ({}, {"HULL_NAME": "Rig Two"}),
        ({}, {"HULL_NAME": ""}),
        ({}, {"REASON_UNRESOLVED": "both given"}),
    ],
)
def test_bad_rows_are_rejected(small, hull_change, link_change):
    hull, link = small
    rig_hulls.validate(pd.DataFrame([hull]), pd.DataFrame([link]))
    with pytest.raises(ValueError):
        rig_hulls.validate(
            pd.DataFrame([hull | hull_change]), pd.DataFrame([link | link_change])
        )


def test_repeats_are_rejected(small):
    hull, link = small
    names = pd.DataFrame([link])
    for other in ({"IMO_NUMBER": "9618927"}, {"HULL_NAME": "Rig Two"}):
        with pytest.raises(ValueError):
            rig_hulls.validate(pd.DataFrame([hull, hull | other]), names)
    with pytest.raises(ValueError):
        rig_hulls.validate(pd.DataFrame([hull]), pd.DataFrame([link, link]))


def _hull_dir(tmp_path, small):
    hull, link = small
    pd.DataFrame([hull]).to_csv(tmp_path / "rig_hulls.csv", index=False)
    pd.DataFrame([link]).to_csv(tmp_path / "rig_name_links.csv", index=False)
    return tmp_path


@pytest.mark.parametrize(
    "missing", [None, float("nan"), np.float64("nan"), pd.NA], ids=repr
)
def test_missing_rig_name_falls_back_to_vessel_name(tmp_path, small, missing):
    # After-merge read of #2722: a spec-sheet row has VESSEL_NAME only.
    curated = _hull_dir(tmp_path, small)
    fleet = pd.DataFrame(
        {
            "RIG_NAME": ["Other Rig", missing, "OLD NAME"],
            "VESSEL_NAME": ["Other Rig", "Rig One", "OLD NAME"],
        }
    )
    result = rig_hulls.apply_hulls(fleet, curated)
    assert list(result["HULL_NAME"]) == [None, "Rig One", "Rig One"]
    assert list(result["OWNER"]) == [None, "Owner", "Owner"]
    assert len(rig_hulls.add_missing_hulls(result, curated)) == 3


def test_categorical_rig_name_falls_back_to_vessel_name(tmp_path, small):
    curated = _hull_dir(tmp_path, small)
    fleet = pd.DataFrame(
        {"RIG_NAME": pd.Categorical(["-"]), "VESSEL_NAME": ["Rig One"]}
    )
    result = rig_hulls.apply_hulls(fleet, curated)
    assert list(result["HULL_NAME"]) == ["Rig One"]


def test_all_missing_rig_name_column_falls_back(tmp_path, small):
    curated = _hull_dir(tmp_path, small)
    fleet = pd.DataFrame({"RIG_NAME": [np.nan], "VESSEL_NAME": ["rig  one"]})
    assert list(rig_hulls.apply_hulls(fleet, curated)["HULL_NAME"]) == ["Rig One"]


@pytest.mark.parametrize("placeholder", ["", " ", "-", "."], ids=repr)
def test_rig_name_without_letters_or_digits_falls_back(tmp_path, small, placeholder):
    # raw/bsee_war holds four such placeholder names ("-", ".", "\\", "]").
    curated = _hull_dir(tmp_path, small)
    fleet = pd.DataFrame(
        {"RIG_NAME": [placeholder, "-"], "VESSEL_NAME": ["Rig One", "-"]}
    )
    assert list(rig_hulls.apply_hulls(fleet, curated)["HULL_NAME"]) == ["Rig One", None]


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        7,
        np.int64(7),
        2.5,
        complex(1, 2),
        np.timedelta64(3, "s"),
        np.timedelta64("NaT"),
        np.datetime64("NaT"),
        pd.NaT,
        timedelta(days=1),
        datetime(2026, 12, 26),
        date(2026, 12, 26),
        np.ma.masked,
        b"Rig One",
    ],
    ids=repr,
)
@pytest.mark.parametrize("column", ["RIG_NAME", "VESSEL_NAME"])
def test_non_text_names_are_refused(tmp_path, small, bad, column):
    curated = _hull_dir(tmp_path, small)
    fleet = pd.DataFrame({"RIG_NAME": [None], "VESSEL_NAME": ["Rig One"]}, dtype=object)
    fleet.at[0, column] = bad
    with pytest.raises(TypeError, match=column):
        rig_hulls.apply_hulls(fleet, curated)


def test_numpy_integer_name_column_is_refused(tmp_path, small):
    curated = _hull_dir(tmp_path, small)
    fleet = pd.DataFrame({"VESSEL_NAME": np.array([1, 2], dtype=np.int64)})
    with pytest.raises(TypeError, match="VESSEL_NAME"):
        rig_hulls.apply_hulls(fleet, curated)


def test_fleet_needs_a_name_column(tmp_path, small):
    curated = _hull_dir(tmp_path, small)
    with pytest.raises(ValueError, match="RIG_NAME or VESSEL_NAME"):
        rig_hulls.apply_hulls(pd.DataFrame(), curated)
    with pytest.raises(TypeError, match="DataFrame"):
        rig_hulls.apply_hulls([{"RIG_NAME": "Rig One"}], curated)
