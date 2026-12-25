"""Structure-type symbols on the facility level of the drill-down (#768)."""

import datetime as dt
from xml.etree import ElementTree as ET

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.pipeline.field_facility_details import (
    render_facility_details,
)

# BSEE "Field Values for Platform Structures", Structure Type Code.
PUBLISHED = {
    "CAIS": "fixed",
    "CT": "fixed",
    "FIXED": "fixed",
    "WP": "fixed",
    "FPSO": "floating",
    "MOPU": "floating",
    "MTLP": "floating",
    "SEMI": "floating",
    "SPAR": "floating",
    "TLP": "floating",
    "SSANC": "subsea",
    "SSMNF": "subsea",
    "SSTMP": "subsea",
    "UCOMP": "subsea",
}


def _symbols():
    from worldenergydata.bsee.pipeline import field_facility_symbols

    return field_facility_symbols


@pytest.mark.parametrize("code, family", sorted(PUBLISHED.items()))
def test_each_published_code_has_its_family(code, family):
    symbols = _symbols()
    assert symbols.structure_family(code) == family
    assert symbols.structure_family(f"  {code.lower()} ") == family
    assert symbols.structure_family(np.str_(code)) == family
    svg = ET.fromstring(symbols.structure_symbol(code))
    assert svg.attrib["data-family"] == family
    assert svg.attrib["role"] == "img"


@pytest.mark.parametrize(
    "value",
    [
        None,
        float("nan"),
        pd.NA,
        np.ma.masked,
        True,
        np.bool_(True),
        np.int32(1),
        7,
        1.5,
        1 + 2j,
        dt.datetime(2026, 1, 1),
        dt.timedelta(days=1),
        np.timedelta64(1, "D"),
        "",
        "UNK",
        "FIXED;",
        "FIX ED",
        "decom",
        "subsea_borehole",
        "<b>TLP</b>",
    ],
)
def test_values_that_are_not_a_published_code_are_unmapped(value):
    symbols = _symbols()
    assert symbols.structure_family(value) == "unmapped"
    svg = ET.fromstring(symbols.structure_symbol(value))
    assert svg.attrib["data-family"] == "unmapped"


def test_facility_summary_shows_the_symbol_of_its_type():
    structures = pd.DataFrame(
        {
            "structure_name": ["A", "B", "C", "D"],
            "structure_type": ["TLP", "FIXED", "SSMNF", np.nan],
            "area_code": ["WR"] * 4,
            "block_number": [508, 508, 508, 508],
            "complex_id": ["1", "2", "3", "4"],
        }
    )
    html = render_facility_details(structures, pd.DataFrame({"segment_number": []}))
    root = ET.fromstring(html)
    families = [
        d.find("summary").find("svg").attrib["data-family"]
        for d in root.iter("details")
    ]
    assert families == ["floating", "fixed", "subsea", "unmapped"]


def test_fully_missing_type_column_renders_unmapped_symbols():
    structures = pd.DataFrame({"structure_name": ["A"], "area_code": ["WR"]})
    root = ET.fromstring(
        render_facility_details(structures, pd.DataFrame({"segment_number": []}))
    )
    svg = root.find(".//details/summary/svg")
    assert svg.attrib["data-family"] == "unmapped"
