"""Tests for Colorado ECMC FacilityDetail/Form 5A source discovery (#749)."""

from pathlib import Path

import pandas as pd

from worldenergydata.modules.state_regulators.colorado_ecmc.facility_detail import (
    classify_facility_detail_pressures,
    parse_facility_detail_html,
)

FIXTURE = (
    Path(__file__).parents[3]
    / "fixtures"
    / "colorado_ecmc"
    / "facility_detail_12339345_excerpt.html"
)
SOURCE_URL = (
    "https://ecmc.state.co.us/cogisdb/Facility/FacilityDetail.aspx?api=12339345"
)


def test_parse_facility_detail_html_extracts_initial_test_rows():
    rows = parse_facility_detail_html(
        FIXTURE.read_text(encoding="utf-8"), source_url=SOURCE_URL
    )

    assert set(rows["test_type"]) == {
        "BBLS_H2O",
        "BBLS_OIL",
        "BTU_GAS",
        "CALC_MCF_GAS",
        "CASING_PRESS",
        "MCF_GAS",
        "TUBING_PRESS",
    }
    casing = rows.set_index("test_type").loc["CASING_PRESS"]
    tubing = rows.set_index("test_type").loc["TUBING_PRESS"]

    assert casing["api10"] == "0512339345"
    assert casing["api_fragment"] == "12339345"
    assert casing["facility_id"] == "436953"
    assert casing["field"] == "WATTENBERG"
    assert casing["formation_code"] == "NBRR"
    assert casing["formation"] == "NIOBRARA"
    assert casing["interval_top_ft"] == 7397
    assert casing["interval_bottom_ft"] == 14700
    assert casing["measured_td_ft"] == 14829
    assert casing["vertical_td_ft"] == 7041
    assert casing["first_production_date"] == pd.Timestamp("2017-05-16")
    assert casing["test_date"] == pd.Timestamp("2017-05-19")
    assert casing["test_method"] == "Flowing"
    assert casing["hours_tested"] == 24
    assert casing["gas_type"] == "WET"
    assert casing["measure_value"] == 1700
    assert casing["source_section"] == "initial_test_data"
    assert casing["source_url"] == SOURCE_URL
    assert tubing["measure_value"] == 1300


def test_time_only_test_stays_undated_through_candidate_selection():
    from worldenergydata.modules.state_regulators.colorado_ecmc.facility_detail_candidates import (
        build_form5a_pressure_candidates,
    )

    html = FIXTURE.read_text(encoding="utf-8").replace("5/19/2017", "12:30:00")
    rows = parse_facility_detail_html(html)
    assert rows.test_date.isna().all()
    candidates, _ = build_form5a_pressure_candidates(
        classify_facility_detail_pressures(rows), {}
    )
    assert set(candidates.test_type) == {"CASING_PRESS", "TUBING_PRESS"}
    assert candidates.test_date.isna().all()
    assert candidates.test_year.isna().all()
    assert not candidates.is_earliest_observation.any()


def test_parse_facility_detail_html_extracts_multiple_initial_test_blocks():
    html = """
    <html><body>
      <table>
        <tr><td>API# 05-123-32498</td></tr>
        <tr><td>FacilityID:</td><td>420193</td><td>Field:</td><td>WATTENBERG</td></tr>
      </table>
      <div class="accordion2">
        <h4>Formation NBRR Formation Classification: OW
            Interval Top: 7397 ft. Interval Bottom: 14700 ft.</h4>
        <table>
          <tr><td>Completed Information for Formation NIOBRARA</td></tr>
          <tr><td>1st Production Date:</td><td>5/19/2017</td></tr>
          <tr><td>Initial Test Data:</td></tr>
          <tr><td>Test Date:</td><td>5/19/2017</td><td>Test Method:</td><td>Flowing</td></tr>
          <tr><th>Test Type</th><th>Measure</th></tr>
          <tr><td>CASING_PRESS</td><td>1700</td></tr>
          <tr><td>TUBING_PRESS</td><td>1300</td></tr>
        </table>
      </div>
      <div class="accordion2">
        <h4>Formation CODE Formation Classification: OW
            Interval Top: 7020 ft. Interval Bottom: 7300 ft.</h4>
        <table>
          <tr><td>Completed Information for Formation CODELL</td></tr>
          <tr><td>1st Production Date:</td><td>6/1/2017</td></tr>
          <tr><td>Initial Test Data:</td></tr>
          <tr><td>Test Date:</td><td>6/2/2017</td><td>Test Method:</td><td>Flowing</td></tr>
          <tr><th>Test Type</th><th>Measure</th></tr>
          <tr><td>CASING_PRESS</td><td>1800</td></tr>
          <tr><td>TUBING_PRESS</td><td>1400</td></tr>
        </table>
      </div>
    </body></html>
    """

    rows = parse_facility_detail_html(html, source_url=SOURCE_URL)
    casing = rows[rows["test_type"] == "CASING_PRESS"].sort_values("formation_code")

    assert len(rows) == 4
    assert list(casing["formation_code"]) == ["CODE", "NBRR"]
    assert list(casing["formation"]) == ["CODELL", "NIOBRARA"]
    assert list(casing["interval_top_ft"]) == [7020, 7397]
    assert list(casing["interval_bottom_ft"]) == [7300, 14700]
    assert list(casing["measure_value"]) == [1800, 1700]


def test_classify_facility_detail_pressures_keeps_only_initial_test_candidates():
    raw = pd.DataFrame(
        [
            {
                "source_section": "initial_test_data",
                "test_type": "CASING_PRESS",
                "measure_value": 1700,
            },
            {
                "source_section": "initial_test_data",
                "test_type": "TUBING_PRESS",
                "measure_value": 1300,
            },
            {
                "source_section": "formation_treatment",
                "test_type": "MAX_TREATMENT_PRESS",
                "measure_value": 8871,
            },
            {
                "source_section": "mit_form_21",
                "test_type": "CASING_PRESS",
                "measure_value": 500,
            },
            {
                "source_section": "initial_test_data",
                "test_type": "MCF_GAS",
                "measure_value": 418,
            },
        ]
    )

    classified = classify_facility_detail_pressures(raw)
    by_key = classified.set_index(["source_section", "test_type"])

    casing = by_key.loc[("initial_test_data", "CASING_PRESS")]
    tubing = by_key.loc[("initial_test_data", "TUBING_PRESS")]
    treatment = by_key.loc[("formation_treatment", "MAX_TREATMENT_PRESS")]
    mit = by_key.loc[("mit_form_21", "CASING_PRESS")]
    gas_rate = by_key.loc[("initial_test_data", "MCF_GAS")]

    assert casing["pressure_role"] == "candidate_pressure_observation"
    assert casing["pressure_kind"] == "WHP_casing_initial_test"
    assert casing["underpressured_screen_eligible"] is False
    assert tubing["pressure_kind"] == "WHP_flowing_tubing_initial_test"
    assert treatment["pressure_role"] == "excluded_engineering_pressure"
    assert treatment["exclude_reason"] == "formation_treatment_pressure"
    assert mit["pressure_role"] == "excluded_integrity_pressure"
    assert mit["exclude_reason"] == "mechanical_integrity_pressure"
    assert gas_rate["pressure_role"] == "test_rate_or_property"


def _two_wellbores():
    html = FIXTURE.read_text(encoding="utf-8")
    header, block = html.split('<div class="accordion">')
    block = '<div class="accordion">' + block.split("</body>")[0]
    first = block.replace("NBRR", "JSND").replace("NIOBRARA", "J SAND")
    second = (
        block.replace("#00", "#01")
        .replace("14700", "")
        .replace("NBRR", "NB-CD")
        .replace("NIOBRARA", "NIOBRARA-CODELL")
        .replace("1700", "125")
    )
    return parse_facility_detail_html(header + first + second + "</body></html>")


def test_hyphenated_formation_owns_its_casing_pressure():
    rows = _two_wellbores()
    casing = rows.loc[rows.measure_value == 125].iloc[0]
    assert casing.formation_code == "NB-CD"
    assert casing.formation == "NIOBRARA-CODELL"


def test_missing_interval_uses_own_wellbore_vertical_depth():
    from worldenergydata.modules.state_regulators.colorado_ecmc.facility_detail_candidates import (
        build_form5a_pressure_candidates,
    )

    rows = _two_wellbores()
    assert rows.loc[rows.wellbore == "01", "interval_bottom_ft"].isna().all()
    candidates, _ = build_form5a_pressure_candidates(
        classify_facility_detail_pressures(rows), {}
    )
    assert candidates.groupby("wellbore").reference_depth_ft.first().to_dict() == {
        "00": 14700,
        "01": 7041,
    }


def test_complete_measure_tokens_preserve_qualified_pressure():
    html = (
        FIXTURE.read_text(encoding="utf-8")
        .replace(">24<", ">.5<")
        .replace(">1700<", ">1.7E3<")
        .replace(">1300<", ">&lt;100<")
    )
    rows = parse_facility_detail_html(html).set_index("test_type")
    assert rows.loc["CASING_PRESS", "measure_value"] == 1700
    assert rows.loc["CASING_PRESS", "hours_tested"] == 0.5
    assert rows.loc["TUBING_PRESS", "measure_raw"] == "<100"
    assert pd.isna(rows.loc["TUBING_PRESS", "measure_value"])
