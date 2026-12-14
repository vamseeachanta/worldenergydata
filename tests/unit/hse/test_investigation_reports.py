# ABOUTME: Reads Form BSEE-2010 report text into coded causes and investigator findings.
# ABOUTME: Covers block 9 check boxes, blocks 17 to 19, page noise, refusals and layer counts.

from datetime import date
from types import SimpleNamespace

import pytest

from worldenergydata.hse import investigation_reports as inv

REPORT = """          UNITED STATES DEPARTMENT OF THE INTERIOR  For Public Release
                           ACCIDENT INVESTIGATION REPORT
1. OCCURRED                                          STRUCTURAL DAMAGE
   DATE:    15-NOV-2024     TIME: 0837     HOURS     CRANE
                                                     OTHER LIFTING
   ACTIVITY                                        X OTHER
                                                       9. CAUSE:
7. TYPE:
   INJURIES:                                                 EQUIPMENT FAILURE
                                                           X HUMAN ERROR
         HISTORIC INJURY                                     EXTERNAL DAMAGE
                               OPERATOR      CONTRACTOR    X SLIP/TRIP/FALL
         REQUIRED EVACUATION                                 WEATHER RELATED
         LTA (>3 days)                                       UPSET H2O TREATING
         Other Injury                                        OTHER
                                                       10. WATER DEPTH:       3142 FT.
  MMS - FORM 2010                                                               PAGE: 1 OF 3
 EV2010R                                                                            19-FEB-2025
   17. INVESTIGATION FINDINGS:                                                   For Public Release
   A worker slipped on a wet deck
   while carrying a hose.
  MMS - FORM 2010                                                               PAGE: 2 OF 3
 EV2010R                                                                            19-FEB-2025
                                                                                 For Public Release
   18. LIST THE PROBABLE CAUSE(S) OF ACCIDENT:

   The worker did not use the handrail.
   19. LIST THE CONTRIBUTING CAUSE(S) OF ACCIDENT:

   The job safety analysis did not identify the wet deck.
   20. LIST THE ADDITIONAL INFORMATION:

   None.
"""


def test_report_text_is_read_into_its_blocks():
    report = inv.parse_report_text(REPORT)
    assert report.occurred == date(2024, 11, 15) and report.year == 2024
    assert report.time == "0837"
    assert report.causes == {"human_error", "slip_trip_fall"}
    assert report.findings == "A worker slipped on a wet deck while carrying a hose."
    assert report.probable == "The worker did not use the handrail."
    assert (
        report.contributing == "The job safety analysis did not identify the wet deck."
    )
    assert "handrail" in report.cause_text and "safety analysis" in report.cause_text


def test_an_other_box_outside_block_9_is_not_a_cause():
    assert "other_cause" not in inv.parse_report_text(REPORT).causes
    checked = REPORT.replace(
        "         Other Injury                                        OTHER",
        "         Other Injury                                      X OTHER",
    )
    assert "other_cause" in inv.parse_report_text(checked).causes


def test_empty_contributing_block_reads_as_empty():
    text = REPORT.replace(
        "   The job safety analysis did not identify the wet deck.\n", ""
    )
    report = inv.parse_report_text(text)
    assert report.contributing == ""
    assert report.cause_text == "The worker did not use the handrail."


@pytest.mark.parametrize(
    ("old", "message"),
    [
        ("DATE:    15-NOV-2024", "date"),
        ("9. CAUSE:", "cause block"),
        ("17. INVESTIGATION FINDINGS:", "findings"),
    ],
)
def test_text_that_is_not_a_report_is_refused(old, message):
    with pytest.raises(ValueError, match=message):
        inv.parse_report_text(REPORT.replace(old, "XX"))


def test_layer_counts_count_each_named_layer_and_reports_naming_none():
    labels = {"a": {"individual", "company"}, "b": set(), "c": {"equipment"}}
    counts = inv.layer_counts(["a", "b", "c"], labels)
    assert counts == {
        "individual": 1,
        "team": 0,
        "company": 1,
        "equipment": 1,
        "none_named": 1,
    }


def test_layer_counts_refuse_a_missing_or_unknown_label():
    with pytest.raises(KeyError):
        inv.layer_counts(["a"], {})
    with pytest.raises(ValueError, match="Unknown"):
        inv.layer_counts(["a"], {"a": {"luck"}})


def test_silent_share_by_year():
    records = [
        SimpleNamespace(year=2020, coded_cause=c) for c in (True, False, False, False)
    ]
    table = inv.silent_share_by_year(records, [2020])
    assert table[2020] == {"incidents": 4, "no_coded_cause": 3, "share": 0.75}
    with pytest.raises(ValueError):
        inv.silent_share_by_year(records, [2020, 2021])


def test_the_pre_2018_form_numbers_the_cause_block_8_and_wraps_the_date():
    old = (
        REPORT.replace(
            "   DATE:    15-NOV-2024     TIME: 0837     HOURS     CRANE",
            "      DATE:                                    STRUCTURAL DAMAGE\n"
            "               07-JUN-2017     TIME: 0930   HOURS      CRANE",
        )
        .replace("9. CAUSE:", "8. CAUSE:")
        .replace("10. WATER DEPTH:", "9. WATER DEPTH:")
        + "                                                  APPROVED\n"
        "                                                  DATE:         25-OCT-2017\n"
    )
    report = inv.parse_report_text(old)
    assert report.occurred == date(2017, 6, 7) and report.time == "0930"
    assert report.causes == {"human_error", "slip_trip_fall"}


def test_committed_defence_layer_outputs_agree_with_the_labels():
    import csv
    from pathlib import Path

    example = Path(__file__).resolve().parents[3] / "examples/bsee/hse_defence_layers"
    labels = {
        r["report_key"]: {x for x in r["layers"].split(";") if x}
        for r in csv.DictReader((example / "data/defence_layer_labels.csv").open())
    }
    manifest = list(csv.DictReader((example / "data/report_manifest.csv").open()))
    parsed = {r["report_key"] for r in manifest if r["status"] == "parsed"}
    assert set(labels) == parsed
    counts = inv.layer_counts(sorted(labels), labels)
    rows = {
        r["layer"]: r
        for r in csv.DictReader((example / "output/layer_counts.csv").open())
    }
    for layer in (*inv.DEFENCE_LAYERS, "none_named"):
        assert int(rows[layer]["reports_naming_layer"]) == counts[layer]
