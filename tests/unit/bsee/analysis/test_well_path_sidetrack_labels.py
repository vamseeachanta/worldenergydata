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
    return p


def test_each_borehole_gets_its_own_suffix(pipe):
    assert pipe._well_path_label(API12_ST00) == "JU102-ST00BP00"
    assert pipe._well_path_label(API12_ST01) == "JU102-ST01BP00"
    assert pipe._well_path_label(API12_BP01) == "JU106-ST00BP01"


def test_api10_fallback_and_unknown(pipe):
    pipe.output_data_api12_df = pipe.output_data_api12_df[
        pipe.output_data_api12_df.API12 != API12_ST01
    ]
    # No API12 row: the API10 sibling is the only name available.
    assert pipe._well_path_label(API12_ST01) == "JU102-ST00BP00"
    assert pipe._well_path_label(177134000100) == "177134000100"


def test_exported_payload_labels_sidetracks(pipe):
    path = pd.DataFrame({"x_coor": [0.0, 1.0], "y_coor": [0.0, 1.0], "z_coor": [0.0, 100.0]})
    pipe.output_data_well_path = {API12_ST00: path, API12_ST01: path}
    payload = pipe.export_well_paths(field_name="Julia")
    labels = {w["api12"]: w["label"] for w in payload["wells"]}
    assert set(labels.values()) == {"JU102-ST00BP00", "JU102-ST01BP00"}
