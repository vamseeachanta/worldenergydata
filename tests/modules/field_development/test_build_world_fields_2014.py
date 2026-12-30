"""Synthetic source rows exercise the same curation as the public snapshot."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from scripts.field_development import build_world_fields_2014 as builder
from worldenergydata.field_development import subseaiq

LINK_COLUMNS = ["FIELD_KEY", "PUBLIC_LIST", "PUBLIC_ID", "STATUS"]
BAD = [
    True,
    np.bool_(True),
    np.ma.masked,
    float("nan"),
    np.inf,
    None,
    np.timedelta64(1, "ns"),
    timedelta(days=1),
    np.datetime64("2014-01-01"),
    datetime(2014, 1, 1),
    3 + 0j,
    np.complex64(3),
    "nan",
    "inf",
    "0",
    -1,
    "1,2",
    "1_2",
    "5 m",
]


def test_header_only_links_and_missing_depth_column():
    source = (
        builder._read(builder.OUT / "world_fields_2014.csv")
        .head(1)
        .rename(
            columns={
                "SOURCE_PROJECT_ID": "FIELD_ID",
                "STATUS": "CURRENT_STATUS",
                "HOST_TYPE": "PROJECT_HOST_TYPES",
            }
        )
    )
    links = pd.DataFrame(columns=LINK_COLUMNS)
    result = builder.build_fields(source, links)
    assert list(result) == builder.FIELD_COLUMNS
    assert result.CONFIRMATION.tolist() == ["not_confirmed"]
    assert result.CONFIRMED_BY.tolist() == [""]
    assert builder.build_fields(
        source.drop(columns="WATER_DEPTH_M"), links
    ).WATER_DEPTH_M.tolist() == [""]
    assert builder.build_fields(source.iloc[:0], links).empty


def test_rejected_matches_cannot_return_on_rebuild():
    links = pd.DataFrame(
        [
            ("OGF-0574", "boem_field", "MC445", "matched"),
            ("OGF-2031", "sodir_discovery", "28975188", "matched"),
            ("OGF-2031", "sodir_field", "42002481", "matched"),
            ("OGF-2031", "world_project", "Verdande", "matched"),
            ("OGF-0894", "sodir_discovery", "42002499", "matched"),
            ("OGF-0326", "sodir_field", "21123063", "matched"),
            ("OGF-0326", "sodir_discovery", "44984", "matched"),
        ],
        columns=LINK_COLUMNS,
    )
    out = builder.confirmation(links, links.FIELD_KEY.drop_duplicates())
    assert out.CONFIRMATION.tolist() == ["doubtful"] * 3 + ["confirmed"]
    assert out.SODIR_DISCOVERY_ID.tolist() == ["", "", "", "18212532"]
    assert not out.SODIR_FIELD_ID.any() and not out.BOEM_FIELD_CODE.any()


def test_only_positive_finite_real_depths():
    values = pd.Series([*BAD, np.int32(105), "1,050.5", np.float32(95)], dtype=object)
    assert builder._positive(values).tolist() == [105, 1050.5, 95]
    assert all(subseaiq._float(v) is None for v in BAD)
    assert subseaiq._float(np.int32(95)) == 95
    assert subseaiq._float("1,050.5") == 1050.5


def test_regulators_filter_before_computing_medians():
    values = pd.Series([*BAD, np.int32(100)], dtype=object)
    fixed = pd.DataFrame(
        dict(fclBelongsToKind="FIELD", fclBelongsToS="1", fclWaterDepth=values)
    )
    wells = pd.DataFrame(
        dict(wlbDiscoveryWellbore="YES", dscNpdidDiscovery="2", wlbWaterDepth=values)
    )
    sand = pd.DataFrame(dict(BOEM_FIELD="GC123", WDEP=values))
    assert builder.regulator_depths(fixed, wells, sand) == (
        {"1": 100},
        {"2": 100},
        {"GC123": 30.48},
    )
    assert builder.regulator_depths(
        fixed.drop(columns="fclWaterDepth"),
        wells.assign(wlbWaterDepth=None),
        sand.drop(columns="WDEP"),
    ) == ({}, {}, {})


def test_depth_check_validates_both_sides_and_inclusive_boundary():
    values = pd.Series([*BAD, 94.9, np.int32(95), "105", 105.1], dtype=object)
    fields = pd.DataFrame(
        dict(
            FIELD_KEY="example",
            FIELD_NAME="Sample",
            COUNTRY_CODE="NO",
            CONFIRMATION="confirmed",
            SODIR_FIELD_ID="1",
            SODIR_DISCOVERY_ID="",
            BOEM_FIELD_CODE="",
            WATER_DEPTH_M=values,
        )
    )
    depths = ({"1": np.int32(100)}, {}, {})
    check = builder.depth_check(fields, depths, "2026-12-30")
    assert check.WITHIN_5_PCT.tolist() == ["N", "Y", "Y", "N"]
    assert builder.depth_check(
        fields.drop(columns="WATER_DEPTH_M"), depths, "2026-12-30"
    ).empty
    for bad in BAD:
        assert builder.depth_check(
            fields.tail(1), ({"1": bad}, {}, {}), "2026-12-30"
        ).empty
    with pytest.raises(ValueError):
        builder.depth_check(fields, depths, "2026-02-30")


def test_rebuild_applies_snapshot_corrections_before_publication():
    source = (
        builder._read(builder.OUT / "world_fields_2014.csv")
        .rename(
            columns={
                "SOURCE_PROJECT_ID": "FIELD_ID",
                "STATUS": "CURRENT_STATUS",
                "HOST_TYPE": "PROJECT_HOST_TYPES",
            }
        )
        .set_index("FIELD_KEY", drop=False)
    )
    source = source.loc[["OGF-0022", "OGF-0943", "OGF-0531", "OGF-0502"]].reset_index(
        drop=True
    )
    source.WATER_DEPTH_M = ["914", "152", "4390", "nan"]
    source.DISCOVERY_YEAR = ["1996", "2010", "", "2007"]
    source.COUNTRY_CODE = ["NE", "US", "GH", "GB"]
    out = builder.build_fields(source, pd.DataFrame(columns=LINK_COLUMNS))
    assert out.WATER_DEPTH_M.tolist() == ["", "152", "", ""]
    assert out.COUNTRY_CODE.tolist() == ["NG", "BR", "GH", "GB"]
    assert out.DISCOVERY_YEAR.iloc[-1] == "1975"
    facilities = builder._read(builder.OUT / "world_facilities_2014.csv").rename(
        columns={
            "SOURCE_PROJECT_ID": "FACILITY_ID",
            "STATUS": "CURRENT_STATUS",
            "BLOCK": "LOCATION",
        }
    )
    facilities = facilities[facilities.FACILITY_KEY == "OGP-0006"].assign(
        COUNTRY="Niger", COUNTRY_CODE="NE", WATER_DEPTH_M="900", SERVED_PROJECT_ID="708"
    )
    corrected = builder.build_facilities(facilities)
    assert corrected.COUNTRY.tolist() == ["Nigeria"]
    assert corrected.WATER_DEPTH_M.tolist() == [""]


def test_source_ids_and_years_reject_wrong_scalar_types():
    fields = (
        builder._read(builder.OUT / "world_fields_2014.csv")
        .head(1)
        .rename(
            columns={
                "SOURCE_PROJECT_ID": "FIELD_ID",
                "STATUS": "CURRENT_STATUS",
                "HOST_TYPE": "PROJECT_HOST_TYPES",
            }
        )
    )
    links = pd.DataFrame(columns=LINK_COLUMNS)
    for key in ("FIELD_ID", "DISCOVERY_YEAR", "FIRST_PRODUCTION_YEAR"):
        for bad in BAD:
            with pytest.raises(ValueError):
                builder.build_fields(fields.assign(**{key: bad}), links)
    typed = builder.build_fields(
        fields.assign(FIELD_ID=np.int32(720), DISCOVERY_YEAR=np.int32(1997)), links
    )
    assert str(typed.DISCOVERY_YEAR.iloc[0]) == "1997"


def test_invalid_regulator_ids_cannot_confirm_or_join():
    for bad in BAD:
        links = pd.DataFrame(
            [("F", "sodir_field", bad, "matched")], columns=LINK_COLUMNS
        )
        with pytest.raises(ValueError):
            builder.confirmation(links, pd.Series(["F"]))
    ids = pd.Series([*BAD, np.int32(42)], dtype=object)
    frame = pd.DataFrame(
        dict(fclBelongsToKind="FIELD", fclBelongsToS=ids, fclWaterDepth=50)
    )
    actual, _, _ = builder.regulator_depths(frame, pd.DataFrame(), pd.DataFrame())
    assert actual == {"42": 50}


def test_loader_rejects_embedded_garbage_and_invalid_dates(tmp_path):
    path = tmp_path / "fields.csv"
    path.write_text(
        "FIELD_NAME,WATER_DEPTH_M,FIRST_PRODUCTION_YEAR\n"
        "Good,1.5,2014-08-07\nBad,nan,bad2012year\nBroken,0,2013-02-29\n"
    )
    loaded = subseaiq.load_subseaiq_fields(path)
    assert [(r.water_depth_m, r.year_first_oil) for r in loaded] == [
        (1.5, 2014),
        (None, None),
        (None, None),
    ]
