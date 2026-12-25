"""Structure-type symbols on the facility level of the drill-down (#768)."""

import datetime as dt
from xml.etree import ElementTree as ET

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.pipeline.field_facility_details import (
    render_facility_details,
)

# BSEE "Field Values for Platform Structures", Structure Type Code. MOPU is
# "Mobile Production Unit" there; BSEE TAP 738 (ICF, 2015) section 3.4 says the
# common MOPU is a jack-up whose legs stand on the seabed, so it is not floating.
PUBLISHED = {
    "CAIS": "fixed",
    "CT": "fixed",
    "FIXED": "fixed",
    "WP": "fixed",
    "FPSO": "floating",
    "MOPU": "mobile",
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
        "\ufb01xed",
        "ca\u0131s",
        "\u017fpar",
        np.datetime64("2026-01-01"),
        np.float64("nan"),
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


def test_mopu_is_labelled_mobile_not_floating():
    svg = ET.fromstring(_symbols().structure_symbol("MOPU"))
    assert svg.attrib["data-family"] == "mobile"
    assert svg.attrib["aria-label"] == "Mobile production unit (jack-up or floating)"
    assert svg.find("title").text == svg.attrib["aria-label"]


def test_contract_doc_does_not_call_mopu_floating():
    from pathlib import Path

    doc = (
        Path(__file__).parents[4]
        / "docs/data-sources/bsee/data/field_infrastructure_bundle_contract.md"
    ).read_text(encoding="utf-8")
    families = doc[doc.index("Each structure carries a schematic symbol") :]
    families = " ".join(families.split("\n\n")[0].split())
    assert "mobile (`MOPU`)" in families
    assert "floating (`FPSO`, `MTLP`, `SEMI`, `SPAR`, `TLP`)" in families


@pytest.mark.parametrize(
    "asset_type",
    [
        "fmp_measurement_location",
        "commingling_flow_system",
        "subsea_borehole",
        "platform_decom_removed",
        "",
        "platform_structure;",
        None,
        float("nan"),
        np.float64("nan"),
        pd.NA,
        np.ma.masked,
        True,
        np.bool_(True),
        np.int64(1),
        np.timedelta64(1, "D"),
        dt.datetime(2026, 1, 1),
        dt.timedelta(days=1),
        1 + 2j,
    ],
)
def test_only_platform_structure_rows_are_classified(asset_type):
    symbols = _symbols()
    assert symbols.structure_family("TLP", asset_type) == "unmapped"
    assert symbols.structure_family("TLP", "platform_structure") == "floating"
    assert symbols.structure_family("TLP", np.str_("platform_structure")) == "floating"


def test_measurement_and_commingling_rows_get_no_structure_symbol():
    structures = pd.DataFrame(
        {
            "asset_type": [
                "platform_structure",
                "fmp_measurement_location",
                "commingling_flow_system",
                np.nan,
            ],
            "structure_name": ["A", "B", "C", "D"],
            "structure_type": ["MOPU", "TLP", "FIXED", "SPAR"],
        }
    )
    root = ET.fromstring(
        render_facility_details(structures, pd.DataFrame({"segment_number": []}))
    )
    families = [
        d.find("summary").find("svg").attrib["data-family"]
        for d in root.iter("details")
    ]
    assert families == ["mobile", "unmapped", "unmapped", "unmapped"]
