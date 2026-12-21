"""Lease holders on a date, and the 100 % interest check (bsee_lease_history).

Real records: tests/fixtures/bsee/boem_raw_holders, original byte spans of the
BOEM archives retrieved 19 Dec 2026 (provenance.json there). Expected values were
read by hand from those records. Synthetic members cover orders of assignment
that the small real cut does not hold.
"""

import hashlib
import json
from pathlib import Path

import pytest

from worldenergydata.bsee.boem_lease_history import (
    MEMBER_COLUMNS,
    BoemLeaseSource,
    mcp_tool,
)

ROOT = Path(__file__).resolve().parents[4]
FIXTURES = ROOT / "tests/fixtures/bsee/boem_raw_holders"
CASES = ROOT / "tests/fixtures/mcp/bsee_lease_history_holders.json"
PROVENANCE = {"retrieved_utc": "2026-12-19T23:12:51Z"}
DATED = "SerialRegRawData/mv_serreg_lease_owner_remarks.txt"
PRESENT = "LeaseOwnerRawData/mv_lease_owners_main.txt"


@pytest.fixture(scope="module")
def source():
    return BoemLeaseSource(FIXTURES)


def _on(source, lease, day):
    result = mcp_tool(
        {"lease": lease, "as_of": day}, source=source, provenance=PROVENANCE
    )
    (answer,) = result["holders_by_lease"]
    return answer


def _names(answer):
    return {h["assignee"]: h["share_pct"] for h in answer["holders"]}


def _synthetic(root, dated, present=(), status="PROD", end=""):
    """Members for lease G11111, effective 1 Jan 2000, with the given records.

    ``dated``: (portion, effective, approved, company, share, portion wording).
    ``present``: (company, share, portion, status code).
    """
    records = {
        DATED: [
            f'"{a}",{eff},"{co}",{app},"G11111",1/1/1990,"{pct}","{words}",""'
            for a, eff, app, co, pct, words in dated
        ],
        PRESENT: [
            f'"G11111","{co}","Company {co}","{code}","{a}","1",1/1/2001,1/1/1990,,'
            f'"","{pct}",1/1/2001,"G11111"'
            for co, pct, a, code in present
        ],
        "LABRawData/mv_lease_area_block.txt": [
            f'"G11111","MC","1","{status}",1/1/2000,{end},"100"'
        ],
        "SerialRegRawData/mv_serreg_leases.txt": [
            f'"G11111",1/1/2000,,"{status}"' + ',""' * 12
        ],
        "SerialRegRawData/mv_serreg_companies.txt": [
            f'"{co}",1/1/1990,"Company {co}"' for co in ("1", "2", "3")
        ],
    }
    for member, rows in records.items():
        header = ",".join(f'"{c}"' for c in MEMBER_COLUMNS[member])
        path = root / member
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "\r\n".join([header, *rows]) + "\r\n", encoding="cp1252", newline=""
        )
    return BoemLeaseSource(root)


def test_fixture_bytes_match_their_provenance():
    members = json.loads((FIXTURES / "provenance.json").read_text())["members"]
    assert set(members) == set(MEMBER_COLUMNS)
    for member, entry in members.items():
        raw = (FIXTURES / member).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == entry["fixture_sha256"], member


# -- real leases ---------------------------------------------------------------


def test_past_date_gives_the_past_holders_not_the_present_owners(source):
    """G28148 changed hands: Hunt Oil alone, then five owners, then the present four."""
    first = _on(source, "G28148", "2010-01-01")
    assert _names(first) == {"Hunt Oil Company": 100.0}
    assert first["holders"][0]["start_date"] == "2006-05-01"
    assert first["holders"][0]["end_date"] == "2013-02-01"
    assert _names(_on(source, "G28148", "2015-06-01")) == {
        "Anadarko US Offshore Corporation": 30.0,
        "ConocoPhillips Company": 30.0,
        "Cobalt International Energy, L.P.": 20.0,
        "Marathon Oil Company": 10.0,
        "Venari Offshore LLC": 10.0,
    }


def test_present_holders_match_the_present_owner_table(source):
    answer = _on(source, "G28148", "2026-12-19")
    got = {
        (h["aliquot"], h["company_number"], h["share_pct"]) for h in answer["holders"]
    }
    want = {
        (
            r.values["OWNER_ALIQUOT_CD"],
            r.values["MMS_COMPANY_NUM"],
            float(r.values["ASSIGNMENT_PCT"]),
        )
        for r in source.by_lease(PRESENT)["G28148"]
    }
    assert got == want and len(got) == 7
    assert {h["end_basis"] for h in answer["holders"]} == {"present owner at retrieval"}


def test_lease_that_never_changed_hands(source):
    for day in ("1995-01-01", "2026-12-19"):
        answer = _on(source, "G10505", day)
        assert answer["status"] == "listed"
        assert _names(answer) == {"Chevron U.S.A. Inc.": 100.0}
        assert answer["holders"][0]["start_date"] == "1990-04-01"
        assert answer["holders"][0]["end_date"] is None


def test_ended_lease_keeps_its_past_holders(source):
    assert _names(_on(source, "G32306", "2010-04-20")) == {
        "BP Exploration & Production Inc.": 65.0,
        "Anadarko Petroleum Corporation": 25.0,
        "MOEX Offshore 2007 LLC": 10.0,
    }
    assert _on(source, "G32306", "2018-05-31")["status"] == "listed"
    for day, words in (
        ("2018-06-01", "ended on 2018-05-31"),
        ("2008-05-31", "took effect on 2008-06-01"),
    ):
        answer = _on(source, "G32306", day)
        assert answer["status"] == "not_in_force" and answer["holders"] == []
        assert words in answer["message"]


def test_periods_give_start_and_end_dates(source):
    result = mcp_tool({"lease": "G32306"}, source=source, provenance=PROVENANCE)
    (timeline,) = result["holder_periods"]
    assert timeline["gaps"] == []
    spans = [
        (h["share_pct"], h["start_date"], h["end_date"], h["end_basis"])
        for h in timeline["holders"]
        if h["company_number"] == "02481"
    ]
    nxt = "next assignment effective date"
    assert spans == [
        (100.0, "2008-06-01", "2009-10-01", nxt),
        (65.0, "2009-10-01", "2011-05-20", nxt),
        (75.0, "2011-05-20", "2011-10-16", nxt),
        (100.0, "2011-10-16", "2018-05-31", "lease ended"),
    ]


def test_holders_name_source_record_and_retrieval_date(source):
    result = mcp_tool(
        {"lease": "G10505", "as_of": "2000-01-01"}, source=source, provenance=PROVENANCE
    )
    (holder,) = result["holders_by_lease"][0]["holders"]
    record = source.rows(holder["source_file"])[holder["source_record"] - 1]
    assert holder["source_file"] == DATED
    assert record.values["LEASE_NUMBER"] == "G10505"
    assert {s["retrieved"] for s in result["holders_source"]} == {"2026-12-19"}


def test_present_table_that_marks_a_portion_ended_is_not_overruled(source):
    """G27070 portion A is marked T with no date: the open set is not given."""
    answer = _on(source, "G27070", "2026-01-01")
    assert answer["status"] == "not_determinable" and answer["holders"] == []
    assert "present-owner table" in answer["message"]
    assert _on(source, "G27070", "2010-01-01")["status"] == "listed"


# -- dates that cannot be answered ---------------------------------------------


def test_date_after_retrieval_or_without_retrieval_date_is_refused(source):
    payload = {"lease": "G10505", "as_of": "2026-12-20"}
    late = mcp_tool(payload, source=source, provenance=PROVENANCE)
    assert late["error"]["field"] == "as_of"
    assert "2026-12-19" in late["error"]["message"]
    undated = mcp_tool(payload, source=source, provenance={})
    assert undated["error"]["field"] == "as_of"


def test_later_approval_of_an_earlier_assignment_leaves_a_gap(tmp_path):
    src = _synthetic(
        tmp_path,
        [
            ("1", "1/1/2000", "1/1/2000", "1", "100", ""),
            ("1", "1/1/2010", "2/1/2010", "2", "100", ""),
            ("1", "1/1/2005", "3/1/2012", "3", "100", ""),
        ],
        [("3", "100", "1", "C")],
    )
    assert _names(_on(src, "G11111", "2004-12-31")) == {"Company 1": 100.0}
    unclear = _on(src, "G11111", "2007-01-01")
    assert unclear["status"] == "not_determinable" and unclear["holders"] == []
    present = _on(src, "G11111", "2020-01-01")
    assert _names(present) == {"Company 3": 100.0}
    assert present["holders"][0]["start_date"] is None
    assert present["holders"][0]["start_basis"] == "not determinable"


@pytest.mark.parametrize(
    "dated,words",
    [
        ([("1", "1/1/1900", "1/1/2000", "1", "100", "")], "no effective"),
        ([("1", "1/1/2005", "1/1/2005", "1", "100", "")], "first dated owner"),
        (
            [
                ("1", "1/1/2000", "1/1/2000", "1", "100", ""),
                ("A", "1/1/2001", "1/1/2001", "2", "100", "N/2"),
            ],
            "portion A only",
        ),
        (
            [
                ("A", "1/1/2000", "1/1/2000", "1", "100", "N/2"),
                ("B", "1/1/2000", "1/1/2000", "1", "100", "S/2"),
                ("A", "1/1/2001", "1/1/2001", "2", "100", "N/4"),
            ],
            "redraws one portion",
        ),
        (
            [
                ("1", "1/1/2000", "1/1/2000", "1", "100", ""),
                ("A", "1/1/2001", "1/1/2001", "1", "100", "N/3"),
                ("B", "1/1/2001", "1/1/2001", "2", "100", "S/3"),
                ("C", "1/1/2009", "1/1/2001", "3", "100", "mid"),
            ],
            "more than one date",
        ),
        (
            [
                ("1", "1/1/2000", "1/1/2000", "1", "100", ""),
                ("A", "1/1/2000", "1/1/2000", "2", "100", "N/2"),
            ],
            "whole lease and for a portion",
        ),
    ],
    ids=["undated", "before-first", "one-portion", "redrawn", "split-dates", "mixed"],
)
def test_unclear_records_are_refused_with_the_reason(tmp_path, dated, words):
    answer = _on(_synthetic(tmp_path, dated), "G11111", "2003-01-01")
    assert answer["status"] == "not_determinable"
    assert answer["holders"] == []
    assert words in answer["message"]


def test_missing_dated_source_file_is_named(tmp_path):
    src = _synthetic(tmp_path, [], [("1", "100", "1", "C")])
    (tmp_path / DATED).unlink()
    answer = _on(src, "G11111", "2003-01-01")
    assert answer["status"] == "not_determinable"
    assert DATED in answer["message"]


# -- 100 % check ---------------------------------------------------------------


def test_interest_check_flags_repeated_present_records(source):
    result = mcp_tool({"lease": "G20051"}, source=source, provenance=PROVENANCE)
    assert result["interest_check"]["flagged_leases"] == ["G20051"]
    (failure,) = result["interest_check"]["failures"]
    assert failure["total_pct"] == 200.0
    assert failure["reason"] == "source repeats identical owner records"
    # The dated sets hold the owner once.
    assert _names(_on(source, "G20051", "2020-01-01")) == {"Hess Corporation": 100.0}


def test_interest_check_flags_a_set_recorded_in_parts(source):
    answer = _on(source, "G05899", "1984-06-01")
    assert answer["status"] == "shares_do_not_add_up"
    assert "5.0505 %" in answer["message"]
    result = mcp_tool({"lease": "G05899"}, source=source, provenance=PROVENANCE)
    failures = result["interest_check"]["failures"]
    assert [f["total_pct"] for f in failures] == [94.9495, 5.0505]
    assert {f["reason"] for f in failures} == {
        "source records one owner list in parts with different dates"
    }


def test_interest_report_counts_leases_and_reasons(source):
    from worldenergydata.bsee.boem_lease_holders import interest_report

    report = interest_report(source)
    assert (report["leases_checked"], report["leases_failing"]) == (6, 2)
    assert report["by_table"][PRESENT]["leases_failing"] == 1
    assert report["by_table"][DATED]["leases_failing"] == 1


# -- old field name ------------------------------------------------------------


def test_old_field_holds_the_same_holders_and_says_it_is_deprecated(source):
    result = mcp_tool(
        {"lease": "G28148", "as_of": "2010-01-01"}, source=source, provenance=PROVENANCE
    )
    (old,) = result["holders_as_of"]
    assert (old["assignee"], old["end_date"]) == ("Hunt Oil Company", "2013-02-01")
    assert set(old) == set(result["rows"][0])
    assert any("holders_as_of is deprecated" in n for n in result["notes"])


def test_holder_parity_cases_match_the_tool(source):
    fixture = json.loads(CASES.read_text(encoding="utf-8"))
    for case in fixture["cases"]:
        result = mcp_tool(case["input"], source=source, provenance=fixture["source"])
        assert json.loads(json.dumps(result)) == case["expected"], case["name"]
