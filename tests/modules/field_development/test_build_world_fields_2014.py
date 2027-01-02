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
            ("OGF-0254", "sodir_discovery", np.int32(4445817), "matched"),
            ("OGF-0859", "sodir_discovery", "44018", "matched"),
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
    assert out.CONFIRMATION.tolist() == ["doubtful"] * 5 + ["confirmed"]
    assert out.SODIR_DISCOVERY_ID.tolist() == [""] * 5 + ["18212532"]
    assert not out.SODIR_FIELD_ID.any() and not out.BOEM_FIELD_CODE.any()


def test_disputed_fields_stay_doubtful_without_links():
    # The compile of 30 Dec 2026 drops the rejected Gyda Sor and Verdande links.
    keys = pd.Series(["OGF-0859", "OGF-2031", "OGF-0001"])
    out = builder.confirmation(pd.DataFrame(columns=LINK_COLUMNS), keys)
    assert out.CONFIRMATION.tolist() == ["doubtful", "doubtful", "not_confirmed"]
    assert not out.CONFIRMED_BY.any() and not out.SODIR_DISCOVERY_ID.any()


def test_rebuild_withholds_disputed_depths():
    fields = (
        builder._read(builder.OUT / "world_fields_2014.csv")
        .head(3)
        .assign(
            FIELD_KEY=["OGF-0445", "OGF-1764", "OGF-1241"],
            WATER_DEPTH_M=[np.int32(498), "1100", "1250"],
        )
    )
    out = builder.build_fields(fields, pd.DataFrame(columns=LINK_COLUMNS))
    assert out.WATER_DEPTH_M.tolist() == ["", "", ""]


def test_rebuild_limits_tunisia_correction_to_kerkouane_rows():
    fields = (
        builder._read(builder.OUT / "world_fields_2014.csv")
        .head(4)
        .assign(
            FIELD_KEY=["OGF-0596", "OGF-0597", "OGF-1150", "other"],
            BLOCK=["Kerkouane Permit"] * 3 + ["Pantelleria"],
            COUNTRY="Italy",
            COUNTRY_CODE="IT",
        )
    )
    out = builder.build_fields(fields, pd.DataFrame(columns=LINK_COLUMNS))
    assert out.COUNTRY.tolist() == ["Tunisia"] * 3 + ["Italy"]
    assert out.COUNTRY_CODE.tolist() == ["TN"] * 3 + ["IT"]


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
    source["DISCOVERY_YEAR"] = ["1996", "2010", "", "2007"]
    source["FLUID"] = ["oil", "gas", "", "oil_gas"]
    source.COUNTRY_CODE = ["NE", "US", "GH", "GB"]
    out = builder.build_fields(source, pd.DataFrame(columns=LINK_COLUMNS))
    assert out.WATER_DEPTH_M.tolist() == ["", "152", "", ""]
    assert out.COUNTRY_CODE.tolist() == ["NG", "BR", "GH", "GB"]
    assert not {"DISCOVERY_YEAR", "FLUID"} & set(out)
    review5 = (
        source.iloc[[0] * 7]
        .reset_index(drop=True)
        .assign(
            FIELD_KEY=[
                "OGF-0410",
                "OGF-0469",
                "OGF-0480",
                "OGF-0760",
                "OGF-0327",
                "OGF-1305",
                "OGF-2095",
            ],
            WATER_DEPTH_M=["107", "369", "340", "283", "82", "16", "1,050.5"],
            COUNTRY=["UK", "UK", "Australia", "UK", "UK", "Ireland", "Ireland"],
            COUNTRY_CODE=["GB", "GB", "AU", "GB", "GB", "IE", "IE"],
        )
    )
    fixed = builder.build_fields(review5, pd.DataFrame(columns=LINK_COLUMNS))
    assert fixed.WATER_DEPTH_M.tolist() == ["", "", "", "", "82", "16", "1,050.5"]
    assert fixed.COUNTRY_CODE.tolist() == ["GB", "GB", "AU", "GB", "NO", "GB", "GB"]
    assert fixed.COUNTRY.tolist()[4:] == ["Norway", "UK", "UK"]
    disputed = (
        source.iloc[[0] * 4]
        .reset_index(drop=True)
        .assign(
            FIELD_KEY=["OGF-0264", "OGF-0414", "OGF-1246", "OGF-1836"],
            WATER_DEPTH_M=["371", "2200", "1495", "640"],
        )
    )
    assert not builder.build_fields(
        disputed, pd.DataFrame(columns=LINK_COLUMNS)
    ).WATER_DEPTH_M.any()
    congo = source.iloc[:3].assign(
        FIELD_KEY=["OGF-0158", "OGF-1995", "OGF-2041"], COUNTRY="DRC", COUNTRY_CODE="CD"
    )
    corrected = builder.build_fields(congo, pd.DataFrame(columns=LINK_COLUMNS))
    assert corrected.COUNTRY.tolist() == ["Congo"] * 3
    assert corrected.COUNTRY_CODE.tolist() == ["CG"] * 3


def test_rebuild_fixes_kaliakra_and_zapffe_and_withholds_first_production():
    source = (
        builder._read(builder.OUT / "world_fields_2014.csv")
        .head(2)
        .rename(
            columns={
                "SOURCE_PROJECT_ID": "FIELD_ID",
                "STATUS": "CURRENT_STATUS",
                "HOST_TYPE": "PROJECT_HOST_TYPES",
            }
        )
        .assign(
            FIELD_KEY=["OGF-1032", "OGF-2134"],
            WATER_DEPTH_M=["650", "310"],
            COUNTRY=["Bulgaria", "Denmark"],
            COUNTRY_CODE=["BG", "DK"],
            # Heather's catalogue year 2013 dates a phase; first oil was 1978.
            FIRST_PRODUCTION_YEAR=["2013", np.int32(2014)],
        )
    )
    out = builder.build_fields(source, pd.DataFrame(columns=LINK_COLUMNS))
    assert out.WATER_DEPTH_M.tolist() == ["", "310"]
    assert out.COUNTRY_CODE.tolist() == ["BG", "NO"]
    assert out.COUNTRY.tolist() == ["Bulgaria", "Norway"]
    assert "FIRST_PRODUCTION_YEAR" not in out
    for bad in BAD:  # withheld, so even malformed source years cannot leak
        withheld = builder.build_fields(
            source.assign(FIRST_PRODUCTION_YEAR=pd.Series([bad] * 2, dtype=object)),
            pd.DataFrame(columns=LINK_COLUMNS),
        )
        assert "FIRST_PRODUCTION_YEAR" not in withheld


def test_world_match_requires_a_project_identifier():
    keys = pd.Series(["OGF-2149"])
    links = pd.DataFrame(
        [("OGF-2149", "world_project", "", "matched")], columns=LINK_COLUMNS
    )
    for bad in [*BAD, "", "   ", "None", "null", "N/A", ";;", "a\x00b"]:
        with pytest.raises(ValueError, match="project ID"):
            builder.confirmation(
                links.assign(PUBLIC_ID=pd.Series([bad], dtype=object)), keys
            )
    with pytest.raises(ValueError, match="PUBLIC_ID"):
        builder.confirmation(links.drop(columns="PUBLIC_ID"), keys)
    valid = links.assign(FIELD_KEY="OGF-2031", PUBLIC_ID="Verdande")
    assert builder.confirmation(valid, keys).CONFIRMATION.tolist() == ["not_confirmed"]
    for project in ("Johan Castberg (Skrugard)", np.int32(42)):
        valid = links.assign(FIELD_KEY="F", PUBLIC_ID=project)
        assert builder.confirmation(valid, pd.Series(["F"])).CONFIRMATION.tolist() == [
            "confirmed"
        ]


def test_public_build_neither_needs_nor_writes_facilities(tmp_path):
    fields = (
        builder._read(builder.OUT / "world_fields_2014.csv")
        .tail(1)
        .rename(
            columns={
                "SOURCE_PROJECT_ID": "FIELD_ID",
                "STATUS": "CURRENT_STATUS",
                "HOST_TYPE": "PROJECT_HOST_TYPES",
            }
        )
    )
    fields.to_csv(tmp_path / "fields.csv", index=False)
    pd.DataFrame(columns=LINK_COLUMNS).to_csv(tmp_path / "links.csv", index=False)
    export = tmp_path / "empty.csv"
    export.write_text("BOEM_FIELD,WDEP\n")
    out = tmp_path / "out"
    assert (
        builder.main(
            [
                "--source",
                str(tmp_path),
                "--out",
                str(out),
                "--retrieved",
                "2026-12-30",
                "--sodir-facilities",
                str(export),
                "--sodir-wellbores",
                str(export),
                "--atlas-sands",
                str(export),
            ]
        )
        == 0
    )
    assert {p.name for p in out.iterdir()} == {
        "world_fields_2014.csv",
        "world_fields_2014_depth_check.csv",
    }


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
    for bad in BAD:
        with pytest.raises(ValueError):
            builder.build_fields(fields.assign(FIELD_ID=bad), links)
        # Withheld, so even malformed source fluid and years cannot leak.
        withheld = builder.build_fields(
            fields.assign(
                DISCOVERY_YEAR=pd.Series([bad], dtype=object),
                FLUID=pd.Series([bad], dtype=object),
            ),
            links,
        )
        assert not {"DISCOVERY_YEAR", "FLUID"} & set(withheld)
    typed = builder.build_fields(
        fields.assign(FIELD_ID=np.int32(720), DISCOVERY_YEAR=np.int32(1997)), links
    )
    assert typed.SOURCE_PROJECT_ID.tolist() == [720]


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
        "FIELD_NAME,WATER_DEPTH_M,PRODUCTION_START\n"
        "Good,1.5,2014-08-07\nBad,nan,bad2012year\nBroken,0,2013-02-29\n"
    )
    loaded = subseaiq.load_subseaiq_fields(path)
    assert [(r.water_depth_m, r.year_first_oil) for r in loaded] == [
        (1.5, 2014),
        (None, None),
        (None, None),
    ]


def test_invalid_inputs_cannot_reach_public_output():
    fields = builder._read(builder.OUT / "world_fields_2014.csv").head(1)
    for bad in [*BAD[:12], "", "  ", "bad\x00value"]:
        for column in ("FIELD_KEY", "SOURCE_URL", "SNAPSHOT_DATE"):
            with pytest.raises(ValueError):
                builder.validate(
                    fields.assign(**{column: pd.Series([bad], dtype=object)})
                )
        with pytest.raises(ValueError):
            builder.main([bad])
        if bad is not None:
            with pytest.raises(ValueError):
                subseaiq._load_facility_picks(bad)
        assert not subseaiq._is_gom(bad)
    with pytest.raises(ValueError):
        builder.validate(fields.drop(columns="SOURCE_URL"))


def test_compiled_text_columns_reject_non_csv_values():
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
    for column in (
        "COUNTRY",
        "COUNTRY_CODE",
        "FIELD_NAME",
        "BLOCK",
        "PROJECT_HOST_TYPES",
    ):
        for bad in [*BAD[:12], "bad\x00value"]:
            with pytest.raises(ValueError):
                builder.build_fields(
                    fields.assign(**{column: pd.Series([bad], dtype=object)}),
                    pd.DataFrame(columns=LINK_COLUMNS),
                )
