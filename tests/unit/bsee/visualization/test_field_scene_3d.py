"""Tests for the 3D field architecture scene builder.

All inputs are small synthetic files written to ``tmp_path`` in the layout of
the public BSEE and BOEM files, so no download is needed.
"""

from __future__ import annotations

import json
import math
import re
import struct

import pytest

from worldenergydata.bsee.data.models import deepwater_structure, platform
from worldenergydata.bsee.visualization import field_scene_3d as fs
from worldenergydata.bsee.visualization.well_path_export import minimum_curvature

# Codes counted in the live BSEE Platform Structures file on 2026-11-29.
LIVE_BSEE_CODES = [
    "FIXED",
    "CAIS",
    "WP",
    "SEMI",
    "SPAR",
    "TLP",
    "MTLP",
    "MOPU",
    "CT",
    "FPSO",
]


# --------------------------------------------------------------------------
# structure type codes
# --------------------------------------------------------------------------
def test_every_live_bsee_structure_code_is_mapped():
    assert sorted(fs.BSEE_STRUCTURE_TYPES) == sorted(LIVE_BSEE_CODES)
    for code in LIVE_BSEE_CODES:
        assert fs.structure_type_label(code) != "Unknown"
        assert fs.BSEE_STRUCTURE_TYPES[code]["host_type"]


def test_ct_is_a_compliant_tower_and_cais_is_the_caisson():
    assert fs.structure_type_label("CT") == "Compliant Tower"
    assert fs.structure_type_label("CAIS") == "Caisson"
    assert fs.structure_type_label(" tlp ") == "Tension Leg Platform"
    assert fs.structure_type_label("FP") == "Unknown"
    assert fs.structure_type_label(None) == "Unknown"


def test_mopu_does_not_identify_the_hull():
    assert fs.BSEE_STRUCTURE_TYPES["MOPU"]["host_type"] == "mopu"


def test_platform_model_uses_exactly_the_live_code_list():
    table = platform._STRUCTURE_TYPE_MAP
    assert sorted(table) == sorted(LIVE_BSEE_CODES)
    for stale in ("FP", "FPS", "SS", "SP", "MIN"):
        assert stale not in table


@pytest.mark.parametrize("module", [platform, deepwater_structure])
def test_bsee_models_share_the_corrected_labels(module):
    table = module._STRUCTURE_TYPE_MAP
    assert set(LIVE_BSEE_CODES) <= set(table)
    assert table["CT"] == "Compliant Tower"
    assert table["CAIS"] == "Caisson"
    assert table["SEMI"] == "Semisubmersible"


def test_caissons_and_well_protectors_are_not_hosts():
    assert "CAIS" not in fs.HOST_CODES
    assert "WP" not in fs.HOST_CODES
    assert {"TLP", "SPAR", "SEMI", "FPSO"} <= fs.HOST_CODES


# --------------------------------------------------------------------------
# geometry
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("ns", "deg", "minutes", "ew", "expected"),
    [
        ("N", 0, 0, "E", 0.0),
        ("N", 35, 30, "E", 35.5),
        ("S", 35, 30, "E", 144.5),
        ("S", 35, 30, "W", 215.5),
        ("N", 35, 30, "W", 324.5),
        ("N", 90, 0, "E", 90.0),
        ("S", 0, 0, "W", 180.0),
    ],
)
def test_quadrant_to_azimuth(ns, deg, minutes, ew, expected):
    assert fs.quadrant_to_azimuth(ns, deg, minutes, ew) == pytest.approx(expected)


def test_local_frame_distances_at_gulf_latitude():
    frame = fs.LocalFrame(-89.22, 28.17)
    assert frame.xy(-89.22, 28.17) == (0.0, 0.0)
    x, y = frame.xy(-89.21, 28.18)
    assert x == pytest.approx(982.0, abs=3.0)  # 0.01 degree of longitude
    assert y == pytest.approx(1108.0, abs=3.0)  # 0.01 degree of latitude
    west, south = frame.xy(-89.23, 28.16)
    assert west < 0 and south < 0


LON0, LAT0 = -89.22, 28.17
FRAME = fs.LocalFrame(LON0, LAT0)


def _synthetic_stations():
    raw = []
    for md in range(0, 12001, 500):
        inc = 0.0 if md <= 4000 else min(50.0, (md - 4000) / 3000 * 50.0)
        raw.append({"md": float(md), "inc": inc, "az": 60.0})
    pts = minimum_curvature(raw)
    out = []
    for p in pts:  # the helper returns x north and y east, in feet
        lon, lat = FRAME.lonlat(p["y"] * 0.3048, p["x"] * 0.3048)
        out.append(
            {
                "md_ft": p["md"],
                "inc_deg": p["inc"],
                "az_deg": p["az"],
                "tvd_ft": p["z"],
                "lon": round(lon, 7),
                "lat": round(lat, 7),
            }
        )
    return out


def test_local_frame_round_trip():
    lon, lat = FRAME.lonlat(1234.5, -987.6)
    assert FRAME.xy(lon, lat) == pytest.approx((1234.5, -987.6), abs=1e-6)


def test_published_positions_and_minimum_curvature_agree():
    stations = _synthetic_stations()
    a = fs.survey_path_from_positions(stations, FRAME, 25.0)
    b = fs.survey_path_minimum_curvature(stations, (0.0, 0.0), 25.0)
    assert fs.max_path_difference(a, b) < 0.1
    assert a[0] == pytest.approx((0.0, 0.0, 25.0))
    # azimuth 60 degrees heads east and north, and depth increases
    assert a[-1][0] > a[-1][1] > 500.0
    assert a[-1][2] < -2500.0


def test_minimum_curvature_check_handles_surveys_that_start_at_the_mudline():
    stations = [s for s in _synthetic_stations() if s["md_ft"] >= 3000.0]
    a = fs.survey_path_from_positions(stations, FRAME, 25.0)
    b = fs.survey_path_minimum_curvature(stations, a[0][:2], 25.0)
    assert a[0][2] == pytest.approx(25.0 - 3000.0 * 0.3048)
    assert fs.max_path_difference(a, b) < 0.1


def test_estimated_path_hits_both_ends_and_starts_vertical():
    pts = fs.estimate_build_hold_path((0.0, 0.0), (3000.0, 4000.0), 6000.0, 900.0)
    assert pts[0] == (0.0, 0.0, 0.0)
    assert pts[1] == (0.0, 0.0, -1200.0)  # kickoff 300 m below the mudline
    assert pts[-1] == pytest.approx((3000.0, 4000.0, -6000.0))
    depths = [p[2] for p in pts]
    assert depths == sorted(depths, reverse=True)
    # the path is longer than the straight line but not wildly so
    straight = math.dist(pts[0], pts[-1])
    assert straight < fs.path_length(pts) < 1.25 * straight
    # the hold section is tangent to the build: no kink above 4 degrees
    a, b, c = pts[-3], pts[-2], pts[-1]
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - b[i] for i in range(3)]
    cos = sum(p * q for p, q in zip(u, v)) / (math.hypot(*u) * math.hypot(*v))
    assert math.degrees(math.acos(min(1.0, cos))) < 4.0


def test_estimated_path_for_vertical_and_short_reach_wells():
    vertical = fs.estimate_build_hold_path((5.0, 5.0), (5.0, 5.0), 4000.0, 1000.0)
    assert vertical == [(5.0, 5.0, 0.0), (5.0, 5.0, -4000.0)]
    short = fs.estimate_build_hold_path((0.0, 0.0), (400.0, 0.0), 1500.0, 1000.0)
    assert short[-1] == pytest.approx((400.0, 0.0, -1500.0))
    assert all(math.isfinite(c) for p in short for c in p)


def test_trim_above_starts_exactly_at_the_mudline():
    pts = [
        (0.0, 0.0, 0.0),
        (0.0, 0.0, -500.0),
        (100.0, 0.0, -1500.0),
        (300.0, 0.0, -2500.0),
    ]
    out = fs.trim_above(pts, -1000.0)
    assert out[0] == pytest.approx((50.0, 0.0, -1000.0))
    assert out[1:] == pts[2:]


def test_simplify_keeps_ends_and_corners():
    line = [(float(i), 0.0, 0.0) for i in range(50)]
    assert fs.simplify_path(line, 0.5) == [line[0], line[-1]]
    bent = line + [(49.0, float(i), 0.0) for i in range(1, 30)]
    out = fs.simplify_path(bent, 0.5)
    assert out == [bent[0], (49.0, 0.0, 0.0), bent[-1]]


def test_seabed_interpolation_honours_controls():
    flat = fs.interpolate_seabed([(0.0, 0.0, 900.0)], (-1000, 1000), (-1000, 1000), n=5)
    assert set(flat.z) == {-900.0}
    grid = fs.interpolate_seabed(
        [(-5000.0, 0.0, 800.0), (5000.0, 0.0, 1200.0)],
        (-5000, 5000),
        (-5000, 5000),
        n=21,
        smoothing_m=50.0,
    )
    assert grid.at(-5000.0, 0.0) == pytest.approx(-800.0, abs=5.0)
    assert grid.at(5000.0, 0.0) == pytest.approx(-1200.0, abs=5.0)
    assert -1200.0 < grid.at(0.0, 0.0) < -800.0
    with pytest.raises(ValueError):
        fs.interpolate_seabed([], (0, 1), (0, 1))


@pytest.mark.parametrize(
    ("product", "status", "expected"),
    [
        ("OIL", "ACT", "oil"),
        ("BLKO", "ACT", "oil"),
        ("GAS", "ACT", "gas"),
        ("UMB", "ACT", "service"),
        ("OIL", "ABN", "out_of_service"),
        ("GAS", "OUT", "out_of_service"),
        ("BLKO", "REM", "out_of_service"),
        ("BLKO", "PROP", "proposed"),
        ("BLKO", "PREM", "oil"),
        ("", "", "service"),
    ],
)
def test_pipeline_style(product, status, expected):
    assert fs.pipeline_style(product, status) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("PLET", "plet"),
        ("PLET DS#2", "plet"),
        ("T4 Dual HUB PLET", "plet"),
        ("North Production PLE", "plet"),
        ("PLEM", "plem"),
        ("PLEM-KE", "plem"),
        ("SSMANIFO", "manifold"),
        ("West Boreas Manifold", "manifold"),
        ("MFD2", "manifold"),
        ("SSW#06", "subsea_well"),
        ("SS Well No. D3", "subsea_well"),
        ("Tempest Well", "subsea_well"),
        ("UTA", "umbilical_termination"),
        ("UTH2", "umbilical_termination"),
        ("WR52 SUTA", "umbilical_termination"),
        ("UTA at Tempest Well", "umbilical_termination"),
        ("SLED MC809N", "sled"),
        ("12inch SSTI", "tie_in"),
        ("A", None),
        ("A (Mars)", None),
        ("A-Ursa TLP", None),
        ("Platform A", None),
        ("Olympus TLP", None),
        ("PHOENIX FPU", None),
        ("Cut End", None),
        ("", None),
        (None, None),
    ],
)
def test_classify_component(name, expected):
    assert fs.classify_component(name) == expected


def test_every_component_type_has_a_plain_one_line_description():
    assert {k for k, _ in fs._COMPONENT_PATTERNS} == set(fs.COMPONENT_TYPES)
    for meta in fs.COMPONENT_TYPES.values():
        assert meta["label"] and meta["color"].startswith("#")
        assert 40 < len(meta["plain"]) < 160 and meta["plain"].endswith(".")
        assert "\n" not in meta["plain"]


def test_bsee_communications_cable_label():
    assert fs.PIPELINE_PRODUCTS["CBLC"] == "Communications cable (non-umbilical)"


def test_pipeline_edges_clipped_in_source_order(tmp_path):
    path = tmp_path / "route.csv"
    path.write_text(
        "SEGMENT_NUM,ASBUILT_SEQ_NUM,LONGITUDE,LATITUDE\n"
        "A,3,4,8\nA,1,4,2\nA,2,16,2\n"
        "B,2,12,6\nB,1,-2,6\n"
    )
    window = (0.0, 10.0)
    records = fs.read_pipeline_points(path, window, window)
    runs = {
        seg: fs._clip_runs([(x, y) for _, x, y in pts], window, window)
        for seg, pts in records.items()
    }
    assert runs == {
        "A": [[(4, 2), (10, 2)], [(10, 5), (4, 8)]],
        "B": [[(0, 6), (10, 6)]],
    }
    boundary_excursion = [(4, 2), (10, 2), (12, 2), (10, 2), (6, 2)]
    assert fs._clip_runs(boundary_excursion, window, window) == [
        [(4, 2), (10, 2)], [(10, 2), (6, 2)],
    ]


# --------------------------------------------------------------------------
# readers on synthetic files in the public layouts
# --------------------------------------------------------------------------
def _q(values):
    return ",".join(f'"{v}"' for v in values) + "\n"


@pytest.fixture
def public_files(tmp_path):
    deepqual = tmp_path / "deepqual.txt"
    deepqual.write_text(
        _q(
            "FLD_NICK_NAME LEASE_NUMBER AREA_CODE BLOCK_NUMBER FLD_AVG_WTR_DPTH BUS_ASC_NAME "
            "FIELD_NAME_CODE FLD_DISCVR_DATE FLD_FIRST_PROD LEASE_QLFY_DATE FIRST_PROD_DATE "
            "FLD_LSE_EXPIR_DT".split()
        )
        + '"Demo","G00001","XX","  100","3000","Demo Operator","XX100",4/1/1989,7/1/1996,,,\n'
        + '"Demo","G00002","XX","  101","3000","Demo Operator","XX100",4/1/1989,7/1/1996,,,\n'
        + '"Other","G00003","YY","  200","5000","Someone","YY200",1/1/2001,1/1/2005,,,\n'
    )

    bh_cols = (
        "API_WELL_NUMBER WELL_NAME WELL_NAME_SUFFIX BOTM_LEASE_NUMBER BOTM_AREA_CODE "
        "BOTM_BLOCK_NUMBER COMPANY_NAME WELL_SPUD_DATE BH_TOTAL_MD WELL_BORE_TVD WELL_TD_SS "
        "RKB_ELEVATION WELL_BP_ST_KICKOFF_MD TOTAL_DEPTH_DATE BOREHOLE_STAT_DT WELL_TYPE_CODE "
        "BOREHOLE_STAT_CD CASING_CUT_CODE WATER_DEPTH UNDWTR_COMP_STUB SURF_LEASE_NUMBER "
        "SURF_LATITUDE SURF_LONGITUDE BOTM_LATITUDE BOTM_LONGITUDE REGION_CODE"
    ).split()

    def bh(api, name, block, md, tvd, slat, slon, blat, blon, status="COM"):
        return (
            f'"{api}","  {name}","ST00BP00","G00001","XX","  {block}","Demo Operator",'
            f'6/1/1996,"{md}","{tvd}","{tvd - 80 if isinstance(tvd, int) else tvd}","80","",7/1/1996,10/10/1996,"D",'
            f'"{status}","N","3000","N","G00001","{slat}","{slon}","{blat}","{blon}","G"\n'
        )

    boreholes = tmp_path / "boreholes.txt"
    boreholes.write_text(
        _q(bh_cols)
        + bh(
            "600000000100",
            "A001",
            100,
            12000,
            10500,
            LAT0,
            LON0,
            LAT0 + 0.02,
            LON0 + 0.02,
        )
        + bh(
            "600000000200",
            "SS01",
            101,
            14000,
            13000,
            LAT0 + 0.05,
            LON0,
            LAT0 + 0.06,
            LON0,
        )
        + bh(
            "600000000300",
            "SS02",
            101,
            9000,
            9000,
            LAT0 - 0.03,
            LON0 + 0.03,
            "",
            "",
            "PA",
        )
        + bh(
            "600000000400",
            "NEW1",
            100,
            "*****",
            "*****",
            LAT0,
            LON0,
            "*****",
            "*****",
            "DRL",
        )
        + bh("600000009900", "ZZ01", 999, 9000, 9000, LAT0, LON0, LAT0, LON0)
    )

    surveys = tmp_path / "dspts.txt"
    lines = []
    for st in _synthetic_stations():
        lines.append(
            f'"600000000100","{int(st["inc_deg"])}","{round((st["inc_deg"] % 1) * 60)}",'
            f'"{st["md_ft"]}","N","60","0","E","{st["tvd_ft"]}","{st["lon"] - LON0:.6f}",'
            f'"{st["lat"] - LAT0:.6f}","{st["lon"]}","{st["lat"]}"\n'
        )
    lines.append('"600000007777","0","0","0","N","0","0","E","0","0","0","-90","28"\n')
    surveys.write_text("".join(reversed(lines)))

    st_cols = (
        "AREA_CODE BLOCK_NUMBER FIELD_NAME_CODE STRUCTURE_NAME STRUCTURE_NUMBER STRUC_TYPE_CODE "
        "BUS_ASC_NAME COMPLEX_ID_NUM MAJ_STRUC_FLAG INSTALL_DATE REMOVAL_DATE DISTRICT_CODE "
        "HELIPORT_FLAG LEASE_NUMBER WATER_DEPTH LATITUDE LONGITUDE"
    ).split()
    structures = tmp_path / "structures.txt"
    structures.write_text(
        _q(st_cols)
        + f'"XX","  100","XX100","A","1","TLP","Demo Operator","24199","Y",7/18/1996,,"1","Y",'
        f'"G00001","2940","{LAT0}","{LON0}"\n'
        + f'"XX","  101","XX101","OLD","2","CAIS","Demo Operator","111","N",1/1/1990,1/1/2000,'
        f'"1","N","G00001","2900","{LAT0 + 0.01}","{LON0}"\n'
        + '"YY","  200","YY200","B","1","SPAR","Someone","222","Y",1/1/2005,,"1","Y","G1",'
        '"5000","27.0","-90.0"\n'
    )

    pipe_cols = (
        "SEGMENT_NUM ASBUILT_SEQ_NUM LATITUDE LONGITUDE NAD_YEAR_CD PROJ_CODE X_COORD_LOC "
        "Y_COORD_LOC LAST_REV_DATE VERSION_DATE ASBUILT_FLAG PPL_APURT_TYPE BIDIR_FLAG"
    ).split()
    pipes = tmp_path / "pipes.txt"
    rows = [_q(pipe_cols)]
    for seq in range(5, 0, -1):  # written out of order on purpose
        rows.append(
            f'"11111","{seq}","{LAT0 + 0.004 * seq}","{LON0 - 0.004 * seq}","27","","","",'
            '1/1/2020,1/1/2020,"Y","","N"\n'
        )
    rows.append(
        '"22222","1","20.0","-80.0","27","","","",1/1/2020,1/1/2020,"Y","","N"\n'
    )
    pipes.write_text("".join(rows))

    master = tmp_path / "pplmast.txt"
    row = [""] * 42
    row[0], row[2], row[3], row[4] = "   11111", "A", "XX", "  100"
    row[6], row[7], row[8] = "PLET B", "WD", "  143"
    row[23], row[24], row[29] = "ACT", "02", "OIL"
    master.write_text(_q(row))

    dbf = tmp_path / "ppl_arcs.dbf"
    fields = [
        (b"SEGMENT_NU", 10),
        (b"STATUS_COD", 4),
        (b"PROD_CODE", 4),
        (b"SDE_COMPAN", 20),
    ]
    rec_len = 1 + sum(n for _, n in fields)
    head_len = 32 + 32 * len(fields) + 1
    blob = struct.pack("<BBBBIHH20x", 3, 126, 11, 3, 2, head_len, rec_len)
    for name, size in fields:
        blob += (
            name.ljust(11, b"\x00") + b"C" + b"\x00" * 4 + bytes([size]) + b"\x00" * 15
        )
    blob += b"\x0d"
    blob += (
        b" " + b"11111".rjust(10) + b"ACT " + b"OIL " + b"Demo Pipeline Co".ljust(20)
    )
    blob += b"*" + b"33333".rjust(10) + b"ABN " + b"GAS " + b"Deleted".ljust(20)
    dbf.write_bytes(blob)

    return {
        "deepqual": deepqual,
        "boreholes": boreholes,
        "surveys": surveys,
        "structures": structures,
        "pipes": pipes,
        "master": master,
        "dbf": dbf,
    }


def _scene(files):
    info = fs.read_field_blocks(files["deepqual"], "XX100")
    boreholes = fs.read_boreholes(files["boreholes"], info["blocks"])
    surveys = fs.read_surveys(files["surveys"], [b["api12"] for b in boreholes])
    structures = fs.read_structures(files["structures"], info["blocks"])
    points = fs.read_pipeline_points(files["pipes"], (-89.5, -89.0), (28.0, 28.4))
    attrs = fs.read_pipeline_master(files["master"], points)
    for seg, row in fs.read_pipeline_attributes(files["dbf"], points).items():
        attrs.setdefault(seg, {}).update(row)
    return fs.build_scene(
        title="Demo field architecture",
        field_code="XX100",
        field_info={**info, "blocks": [" ".join(b) for b in info["blocks"]]},
        boreholes=boreholes,
        surveys=surveys,
        structures=structures,
        pipeline_points=points,
        pipeline_attributes=attrs,
        sources=[
            {
                "publisher": "BSEE Data Center",
                "title": "Borehole raw data",
                "url": "https://www.data.bsee.gov/Well/Files/BoreholeRawData.zip",
                "retrieved_utc": "2026-11-23T18:54:40Z",
                "sha256": "ab" * 32,
                "used_for": "well list",
            }
        ],
        generated_utc="2026-12-01T00:00:00Z",
    )


def test_readers_select_the_field(public_files):
    info = fs.read_field_blocks(public_files["deepqual"], "XX100")
    assert info["blocks"] == [("XX", "100"), ("XX", "101")]
    assert info["nickname"] == "Demo"
    assert "operator" not in info
    assert info["first_production"] == "1996-07-01"
    assert info["avg_water_depth_m"] == 914
    with pytest.raises(ValueError):
        fs.read_field_blocks(public_files["deepqual"], "NOPE")

    boreholes = fs.read_boreholes(public_files["boreholes"], info["blocks"])
    assert [b["api12"] for b in boreholes] == [
        "600000000100",
        "600000000200",
        "600000000300",
        "600000000400",
    ]
    assert boreholes[3]["tvd_ft"] is None and boreholes[3]["tvd_ss_ft"] is None
    assert boreholes[0]["name"] == "XX 100 A001 ST00BP00"
    assert boreholes[2]["botm_lon"] is None

    surveys = fs.read_surveys(public_files["surveys"], [b["api12"] for b in boreholes])
    assert list(surveys) == ["600000000100"]
    mds = [s["md_ft"] for s in surveys["600000000100"]]
    assert mds == sorted(mds) and len(mds) == 25
    assert surveys["600000000100"][-1]["az_deg"] == pytest.approx(60.0)

    structures = fs.read_structures(public_files["structures"], info["blocks"])
    assert [s["struc_type_code"] for s in structures] == ["TLP", "CAIS"]
    assert structures[0]["type_label"] == "Tension Leg Platform"
    assert structures[0]["install_date"] == "1996-07-18"
    # a host outside the listed blocks is still found through its field code
    by_code = fs.read_structures(public_files["structures"], [("XX", "100")], "YY200")
    assert [s["struc_type_code"] for s in by_code] == ["TLP", "SPAR"]


def test_pipeline_readers(public_files):
    points = fs.read_pipeline_points(
        public_files["pipes"], (-89.5, -89.0), (28.0, 28.4)
    )
    assert list(points) == ["11111"]
    assert [p[0] for p in points["11111"]] == [1, 2, 3, 4, 5]
    master = fs.read_pipeline_master(public_files["master"], points)
    assert master["11111"]["FROM"] == "XX 100 A"
    assert master["11111"]["TO"] == "WD 143 PLET B"
    assert master["11111"]["TO_NAME"] == "PLET B"
    ranges = {}
    fs.read_pipeline_points(public_files["pipes"], (-89.5, -89.0), (28.0, 28.4), ranges)
    assert ranges == {"11111": (1, 5), "22222": (1, 1)}
    assert master["11111"]["PPL_SIZE_C"] == "02"
    attrs = fs.read_pipeline_attributes(public_files["dbf"], {"11111", "33333"})
    assert attrs == {
        "11111": {
            "SEGMENT_NU": "11111",
            "STATUS_COD": "ACT",
            "PROD_CODE": "OIL",
            "SDE_COMPAN": "Demo Pipeline Co",
        }
    }


def test_scene_contents_and_fidelity_labels(public_files):
    scene = _scene(public_files)
    assert scene["counts"] == {
        "wells": 2,
        "wells_survey": 1,
        "wells_estimated": 1,
        "wells_near_host": 1,
        "boreholes_not_drawn": 2,
        "hosts": 1,
        "pipeline_runs": 1,
        "components": 1,
        "seabed_controls": scene["counts"]["seabed_controls"],
    }
    by_api = {w["api12"]: w for w in scene["wells"]}

    surveyed = by_api["600000000100"]
    assert surveyed["nearest_host_m"] == 0.0
    assert surveyed["n_stations"] == 25
    assert surveyed["survey_check_m"] < 0.5
    assert surveyed["points"][0][2] == pytest.approx(-3000 * 0.3048, abs=0.1)
    assert surveyed["tvd_ss_m"] == pytest.approx(10420 * 0.3048, abs=0.1)
    assert surveyed["tvd_rig_m"] == pytest.approx(10500 * 0.3048, abs=0.1)
    assert "BSEE directional survey stations" in surveyed["path_basis"]

    estimated = by_api["600000000200"]
    assert estimated["style"] == "estimated"
    assert estimated["path_basis"].startswith("estimated")
    assert estimated["points"][0][2] == pytest.approx(
        -3000 * 0.3048, abs=0.1
    )  # mudline
    assert estimated["points"][-1][2] == pytest.approx(-(13000 - 80) * 0.3048, abs=0.1)

    assert "600000000300" not in by_api  # missing bottom-hole coordinates
    assert "600000000400" not in by_api  # depth not public, so not drawn

    host = [s for s in scene["structures"] if s["role"] == "host"]
    assert len(host) == 1
    assert (host[0]["x"], host[0]["y"]) == (0.0, 0.0)
    assert host[0]["label"] == "A (Tension Leg Platform)"
    assert host[0]["host_type"] == "tlp"
    removed = [s for s in scene["structures"] if s["role"] == "other"]
    assert removed[0]["struc_type_code"] == "CAIS"

    pipe = scene["pipelines"][0]
    assert pipe["style"] == "oil"
    assert pipe["from_to"] == "From XX 100 A to WD 143 PLET B"
    assert pipe["product_label"] == "Oil"
    assert "export" not in str(pipe).lower()
    # the destination is named a PLET, so one marker sits at the route end
    assert scene["counts"]["components"] == 1
    comp = scene["components"][0]
    assert comp["type"] == "plet" and comp["name"] == "PLET B"
    assert comp["segments"] == ["11111"]
    assert (comp["x"], comp["y"]) == tuple(pipe["points"][-1][:2])
    assert comp["plain"] == fs.COMPONENT_TYPES["plet"]["plain"]
    assert pipe["operator"] == "Demo Pipeline Co"
    assert all(-950.0 < p[2] < -850.0 for p in pipe["points"])  # draped on the seabed

    items = {f["item"]: f["statement"] for f in scene["fidelity"]}
    assert "1 of 2 boreholes" in items["Well paths"]
    assert "2 more boreholes" in items["Well paths"]
    assert "not a bathymetry survey" in items["Seabed"]
    assert "BSEE code TLP" in items["Host facilities"]
    assert len(scene["seabed"]["z"]) == scene["seabed"]["nx"] * scene["seabed"]["ny"]
    assert (
        ": 1 host facility, 2 boreholes" in scene["subtitle"]
    )
    assert scene["extent"]["z"][0] < scene["focus"]["z"] < 0
    assert 6000 <= scene["focus"]["radius_m"] <= 14000


def test_pipeline_size_code_preserves_enumerated_diameters(public_files):
    pipe = _scene(public_files)["pipelines"][0]
    assert pipe["size_code"] == "02"
    assert pipe["size_label"] == "2 1/2 or 2 7/8 in (BSEE size code 02)"


def test_coincident_named_sleds_remain_distinct(public_files):
    structures = fs.read_structures(public_files["structures"], [("XX", "100")])
    plan = [(1, LON0, LAT0), (2, LON0 + 0.001, LAT0)]
    scene = fs.build_scene(
        title="t", field_code="XX100", field_info={}, boreholes=[], surveys={},
        structures=structures, pipeline_points={"east": plan, "west": plan},
        pipeline_attributes={
            "east": {"TO_NAME": "SLED E1 HUB", "STATUS_COD": "ACT"},
            "west": {"TO_NAME": "SLED W1 HUB", "STATUS_COD": "ACT"},
        },
    )
    assert {c["name"] for c in scene["components"]} == {"SLED E1 HUB", "SLED W1 HUB"}


def test_two_terminal_stations_do_not_replace_borehole_depths(public_files):
    bh = fs.read_boreholes(public_files["boreholes"], [("XX", "100")])[0]
    stations = _synthetic_stations()[-2:]
    well = fs.build_well(dict(bh, md_ft=11000, tvd_ft=None), stations, FRAME, [(0, 0)])
    assert well["n_stations"] == len(well["points"]) == 2
    assert well["style"] != "estimated"
    assert well["md_m"] == pytest.approx(11000 * fs.FT_TO_M, abs=0.1)
    assert well["survey_md_rig_m"] == pytest.approx(12000 * fs.FT_TO_M, abs=0.1)
    assert well["tvd_rig_m"] is None
    assert well["tvd_ss_m"] == pytest.approx(10420 * fs.FT_TO_M, abs=0.1)
    assert well["points"][0][2] < -3000 * fs.FT_TO_M
    assert fs.build_well(dict(bh, tvd_ss_ft=None, tvd_ft=None), [], FRAME, [(0, 0)]) is None


def test_estimated_branch_starts_at_interpolated_parent_station(public_files):
    boreholes = fs.read_boreholes(public_files["boreholes"], [("XX", "100")])
    parent = boreholes[0]
    branch = dict(parent, api12="600000000101", suffix="ST01BP00", kickoff_md_ft=9250)
    stations = _synthetic_stations()
    sur = {parent["api12"]: stations}
    structures = fs.read_structures(public_files["structures"], [("XX", "100")])

    def scene_for(*branches):
        return fs.build_scene(title="Test", field_code="XX100", field_info={},
                              structures=structures, boreholes=[parent, *branches], surveys=sur)

    subsequent = dict(branch, api12="600000000102", suffix="ST02BP00")
    wells = scene_for(branch, subsequent)["wells"]
    assert [well["api12"] for well in wells] == [parent["api12"], branch["api12"]]
    assert wells[1]["style"] == "estimated"
    left, right = fs.survey_path_from_positions(stations[18:20], FRAME, 80 * fs.FT_TO_M)
    assert wells[1]["points"][0] == pytest.approx(
        [(a + b) / 2 for a, b in zip(left, right)], abs=0.1
    )
    assert "9250 ft" in wells[1]["path_basis"]
    for missing_tie in (
        dict(branch, kickoff_md_ft=13000),
        dict(branch, kickoff_md_ft=None),
        dict(branch, rkb_ft=90),
        dict(branch, suffix="ST02BP00"),
    ):
        assert scene_for(missing_tie)["counts"]["boreholes_not_drawn"] == 1


def test_no_component_at_a_route_end_that_is_only_the_window_edge(public_files):
    info = fs.read_field_blocks(public_files["deepqual"], "XX100")
    boreholes = fs.read_boreholes(public_files["boreholes"], info["blocks"])
    points = fs.read_pipeline_points(
        public_files["pipes"], (-89.5, -89.0), (28.0, 28.4)
    )
    attrs = fs.read_pipeline_master(public_files["master"], points)
    scene = fs.build_scene(
        title="t",
        field_code="XX100",
        field_info=info,
        boreholes=boreholes,
        surveys={},
        structures=fs.read_structures(public_files["structures"], info["blocks"]),
        pipeline_points=points,
        pipeline_attributes=attrs,
        pipeline_seq_ranges={"11111": (1, 40)},  # the segment runs on past the window
    )
    assert scene["components"] == []
    assert (
        "No component is named"
        in {f["item"]: f["statement"] for f in scene["fidelity"]}["Subsea components"]
    )


def test_scene_needs_an_in_place_host(public_files):
    info = fs.read_field_blocks(public_files["deepqual"], "XX100")
    with pytest.raises(ValueError):
        fs.build_scene(
            title="t",
            field_code="XX100",
            field_info=info,
            boreholes=[],
            surveys={},
            structures=[],
        )


def test_rendered_page_is_self_contained_and_pinned(public_files, tmp_path):
    scene = _scene(public_files)
    out = fs.render_field_scene_html(scene, tmp_path / "site" / "demo.html")
    html = out.read_text(encoding="utf-8")
    assert "__SCENE_JSON__" not in html and "__TITLE__" not in html
    assert "<title>Demo field architecture</title>" in html
    assert (
        f"https://cdn.jsdelivr.net/npm/three@{fs.THREE_VERSION}/build/three.module.js"
        in html
    )
    assert re.fullmatch(r"\d+\.\d+\.\d+", fs.THREE_VERSION)
    urls = set(re.findall(r'https://cdn[^"\']+', html))
    assert all(f"three@{fs.THREE_VERSION}/" in u for u in urls)
    assert "URLSearchParams(location.search).get('component')" in html
    for control in (
        'id="vx"',
        'id="compass"',
        'id="scalebar"',
        'id="legend"',
        'id="sources"',
    ):
        assert control in html
    m = re.search(
        r'<script id="scene-data" type="application/json">(.*?)</script>', html, re.S
    )
    embedded = json.loads(m.group(1))
    assert embedded["counts"] == scene["counts"]
    assert embedded["sources"][0]["url"].startswith("https://www.data.bsee.gov/")


def test_public_text_rules(public_files, tmp_path):
    scene = _scene(public_files)
    html = fs.render_field_scene_html(scene, tmp_path / "demo.html").read_text(
        encoding="utf-8"
    )
    assert "—" not in html and "–" not in html
    assert not re.search(r"\b[Ww]e\b", html)
    assert "alert(" not in html
