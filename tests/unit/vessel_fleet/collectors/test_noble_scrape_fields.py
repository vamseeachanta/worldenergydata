"""Check the parsed Noble fleet-page fields against the rig-summary PDFs (#407).

The fleet page gives each rig's design and water depth but no rig type.
The rig-summary PDF table (``raw/spec_pdfs/noble/extracted_specs.yaml``)
is the independent record each parsed field is checked against.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
import yaml

import worldenergydata.vessel_fleet as vessel_fleet
from worldenergydata.vessel_fleet.collectors import scrape_parser
from worldenergydata.vessel_fleet.collectors.scrape_parser import parse_noble_scrape

_RAW = Path(vessel_fleet.__file__).parent / "_data" / "raw"
_NOBLE_JSON = _RAW / "contractor_scrape" / "noble.json"
_NOBLE_PDFS = _RAW / "spec_pdfs" / "noble" / "extracted_specs.yaml"

# The fleet page rounds the PDF water depth (9,840 ft -> 10,000 ft for
# Noble GreatWhite, 1,476 ft -> 1,500 ft for Noble Patriot): both 1.6 %.
_DEPTH_REL_TOL = 0.02


@pytest.fixture(scope="module")
def parsed() -> dict[str, dict]:
    return {r["VESSEL_NAME"]: r for r in parse_noble_scrape(_NOBLE_JSON)}


@pytest.fixture(scope="module")
def pdf_specs() -> dict[str, dict]:
    return yaml.safe_load(_NOBLE_PDFS.read_text(encoding="utf-8"))["vessels"]


def test_same_31_rigs(parsed, pdf_specs):
    assert len(parsed) == 31
    assert set(parsed) == set(pdf_specs)


def test_rig_type_matches_pdf(parsed, pdf_specs):
    wrong = {
        name: (rec.get("RIG_TYPE"), pdf_specs[name]["rig_type"])
        for name, rec in parsed.items()
        if rec.get("RIG_TYPE") != pdf_specs[name]["rig_type"]
    }
    assert wrong == {}


@pytest.mark.parametrize(
    "name",
    [
        "Noble Courage",
        "Noble GreatWhite",
        "Noble Developer",
        "Noble Deliverer",
        "Noble Discoverer",
    ],
)
def test_10000_ft_semisubmersibles_not_drillships(parsed, name):
    assert parsed[name]["WATER_DEPTH_RATING_FT"] == 10000.0
    assert parsed[name]["RIG_TYPE"] == "semi_submersible"


def test_rig_type_counts(parsed):
    counts: dict[str, int] = {}
    for rec in parsed.values():
        counts[rec["RIG_TYPE"]] = counts.get(rec["RIG_TYPE"], 0) + 1
    assert counts == {"drillship": 17, "semi_submersible": 8, "jack_up": 6}


def test_design_matches_pdf(parsed, pdf_specs):
    for name, rec in parsed.items():
        page = rec["RIG_DESIGN"].replace(",", "")
        pdf = pdf_specs[name]["rig_design"].replace(",", "")
        assert page in pdf, name


def test_water_depth_matches_pdf(parsed, pdf_specs):
    checked = 0
    for name, rec in parsed.items():
        pdf_ft = pdf_specs[name]["specs"].get("WATER_DEPTH_RATING_FT")
        if pdf_ft is None:  # Noble Courage: the PDF gives no water depth
            continue
        checked += 1
        assert math.isclose(
            rec["WATER_DEPTH_RATING_FT"], pdf_ft, rel_tol=_DEPTH_REL_TOL
        ), name
    assert checked == 30


class TestClassifyRigTypeByDesign:
    @pytest.mark.parametrize(
        ("design", "expected"),
        [
            ("Gusto P10000", "drillship"),
            ("Samsung 96K", "drillship"),
            ("Ship shaped, Samsung 96K", "drillship"),
            ("Samsung 12000 Double Hull", "drillship"),
            ("Globetrotter Class", "drillship"),
            ("DSS21-DPS2", "semi_submersible"),
            ("F&G ExD Millennium", "semi_submersible"),
            ("Moss CS60E", "semi_submersible"),
            ("Odeco Victory", "semi_submersible"),
            ("Enhanced Victory Class", "semi_submersible"),
            ("Trosvik, Bingo 3000", "semi_submersible"),
            ("Gusto MSC CJ70 X150 MD", "jack_up"),
            ("Gusto MSC CJ 70 - 150 MC", "jack_up"),
            ("Gusto MSC CJ50 X100 MC", "jack_up"),
            ("  moss cs60e  ", "semi_submersible"),
        ],
    )
    def test_known_designs(self, design, expected):
        assert scrape_parser.classify_rig_type_by_design(design) == expected

    def test_first_and_last_page_rig(self, parsed):
        names = list(parsed)
        assert parsed[names[0]]["RIG_TYPE"] == "semi_submersible"  # Ocean Apex
        assert parsed[names[-1]]["RIG_TYPE"] == "drillship"  # Noble Voyager

    def test_unknown_design_is_none(self):
        assert scrape_parser.classify_rig_type_by_design("Pacific Class 400") is None

    @pytest.mark.parametrize("design", ["", "   ", "\t\n"])
    def test_blank_text_refused(self, design):
        with pytest.raises(ValueError):
            scrape_parser.classify_rig_type_by_design(design)

    @pytest.mark.parametrize(
        "design",
        [
            None,
            True,
            np.bool_(True),
            float("nan"),
            np.int32(10000),
            12000,
            1 + 2j,
            np.ma.masked,
            b"Moss CS60E",
            ["Moss CS60E"],
        ],
    )
    def test_non_text_refused(self, design):
        with pytest.raises(TypeError):
            scrape_parser.classify_rig_type_by_design(design)


def test_unknown_design_falls_back_to_water_depth(tmp_path):
    raw = (
        "Noble TestRig Summary Pacific Class 400 Currently in Norway "
        "12,000 ft Water Depth Available: 2027-Q1 Download Summary PDF "
        "Noble OtherRig Summary Moss CS60E Currently in Norway "
        "12,000 ft Water Depth Available: 2027-Q1 Download Summary PDF"
    )
    path = tmp_path / "noble.json"
    path.write_text(
        json.dumps({"rawHtml": raw, "links": []}),
        encoding="utf-8",
    )
    recs = {r["VESSEL_NAME"]: r for r in parse_noble_scrape(path)}
    assert recs["Noble Test"]["RIG_TYPE"] == "drillship"
    assert recs["Noble Other"]["RIG_TYPE"] == "semi_submersible"
