"""Well-path labels name each sidetrack, not the original hole (#493).

Sidetracks share an API10 with the original hole. The label was looked up by
API10 and took the first row, so the Julia render labelled 608124003301
(JU102 ST01BP00) as "JU102-ST00BP00". Offline: synthetic rows only.
"""

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.well_api12 import WellAPI12

API12_ST00 = 608124003300
API12_ST01 = 608124003301
API12_BP01 = 608124012701


@pytest.fixture
def pipe():
    p = WellAPI12()
    p.output_data_api12_df = pd.DataFrame(
        {
            "API12": [API12_ST00, API12_ST01, 608124012700, API12_BP01],
            "API10": [6081240033, 6081240033, 6081240127, 6081240127],
            "Well Name": ["JU102", "JU102", "JU106", "JU106"],
            "Sidetrack and Bypass": ["ST00BP00", "ST01BP00", "ST00BP00", "ST00BP01"],
        }
    )
    path = pd.DataFrame(
        {"x_coor": [0.0, 1.0], "y_coor": [0.0, 1.0], "z_coor": [0.0, 100.0]}
    )
    p.output_data_well_path = {API12_ST00: path, API12_ST01: path}
    return p


def _exported_labels(pipe):
    payload = pipe.export_well_paths(field_name="Julia")
    return {w["api12"]: w["label"] for w in payload["wells"]}


def test_each_borehole_gets_its_own_suffix(pipe):
    assert pipe._well_path_label(API12_ST00) == "JU102-ST00BP00"
    assert pipe._well_path_label(API12_ST01) == "JU102-ST01BP00"
    assert pipe._well_path_label(API12_BP01) == "JU106-ST00BP01"


@pytest.mark.parametrize("column_type", [str, float])
def test_identifier_spellings_match(pipe, column_type):
    # int path keys against a str or float API12 column still find the row.
    pipe.output_data_api12_df = pipe.output_data_api12_df.astype({"API12": column_type})
    assert pipe._well_path_label(API12_ST01) == "JU102-ST01BP00"
    assert pipe._well_path_label(str(API12_BP01)) == "JU106-ST00BP01"


def test_missing_row_never_borrows_a_sibling_suffix(pipe):
    pipe.output_data_api12_df = pipe.output_data_api12_df[
        pipe.output_data_api12_df.API12 != API12_ST01
    ]
    assert pipe._well_path_label(API12_ST01) == "608124003301"
    assert pipe._well_path_label(177134000100) == "177134000100"


def test_exported_payload_maps_each_api12_to_its_label(pipe):
    assert _exported_labels(pipe) == {
        "608124003300": "JU102-ST00BP00",
        "608124003301": "JU102-ST01BP00",
    }


def test_export_with_a_missing_row_keeps_the_api12(pipe):
    df = pipe.output_data_api12_df
    pipe.output_data_api12_df = df[df.API12 != API12_ST01]
    assert _exported_labels(pipe) == {
        "608124003300": "JU102-ST00BP00",
        "608124003301": "608124003301",
    }


def test_export_without_metadata_falls_back_to_api12(pipe):
    del pipe.output_data_api12_df
    assert _exported_labels(pipe) == {
        "608124003300": "608124003300",
        "608124003301": "608124003301",
    }


def test_export_missing_borehole_never_borrows_a_well_name(pipe):
    # BSEE well_data.csv has different well names under this API10.
    key = "177000002801"
    pipe.output_data_well_path = {key: pipe.output_data_well_path[API12_ST01]}
    rows = pd.DataFrame(
        {
            "API12": ["177000002800", key],
            "API10": ["1770000028", "1770000028"],
            "Well Name": ["A002", "A010"],
            "Sidetrack and Bypass": ["ST00BP00", "ST01BP00"],
        }
    )
    pipe.output_data_api12_df = rows
    assert _exported_labels(pipe) == {key: "A010-ST01BP00"}
    pipe.output_data_api12_df = rows.iloc[:1]
    assert _exported_labels(pipe) == {key: key}
