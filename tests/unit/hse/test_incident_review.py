# ABOUTME: Tests for the BSEE incident review: header aliases, annual counts, rates and cause groups.
# ABOUTME: Every row below is synthetic; expected values are hand-calculated in the docstrings.

"""Synthetic rows only; none is a public incident measurement.

Hand calculation for ``_rows()`` (four incidents):
    2023, old header era (combined counts):
        a: 1 fatality, fire; summary "fell from the stairs"     -> fatal incident
        b: 2 injuries >3 days LT, crane; coded human error       -> lost-time incident
    2024, new header era (operator + contractor split):
        c: 1 + 1 injuries 1-3 days LT, shut-down gas release     -> lost-time incident, 2 persons
        d: 1 restricted-work injury, muster; no coded cause      -> restricted-work incident
    Totals: 2023 incidents 2, fatalities 1, lost-time persons 2;
            2024 incidents 2, fatalities 0, lost-time persons 2, restricted persons 1.
    Rates with 2.0 and 4.0 million hours: 2023 fatalities 0.5, lost time 1.0;
            2024 lost time 0.5.
"""

from datetime import datetime

import pytest

from worldenergydata.hse import incident_review as ir

OLD = {
    "Date": datetime(2023, 3, 1),
    "Incident Summary": "",
    "Number Fatalities": None,
    "Number Injury > 3 Days Lost Time": None,
    "Number Injury 1-3 Days Lost Time": None,
    "Number Injury > 3 Days Restricted Work/Job Transfer": None,
    "Number Injury 1-3 Days Restricted Work/Job Transfer": None,
    "Number of Injury No Lost Time": None,
    "Fire": "N",
    "Explosion": "N",
    "Loss of Well Control (Surface)": "N",
    "Major Collision (Property damage >$25k)": "N",
    "Crane": "N",
    "Reportable H2S Release": "N",
    "Shut Down Gas Release": "N",
    "Required Muster": "N",
    "Equipment Failure": "N",
    "Human Error": "N",
    "Slip Trip Fall": "N",
    "Weather": "N",
    "Other Cause": "N",
}

NEW = {
    "Date": datetime(2024, 6, 1),
    "Redacted Incident Summary": "",
    "Operator Fatalities": 0,
    "Contractor Fatalities": 0,
    "Operator Number Injuries >3 Days LT ": 0,
    "Contractor Number Injuries >3 Days LT ": 0,
    "Operator Number Injuries 1-3 Days LT": 0,
    "Contractor Number Injuries 1-3 Days LT": 0,
    "Operator Number Injuries >3 Days RW": 0,
    "Contractor Number Injuries >3 Days RW": 0,
    "Operator Number Injuries 1-3 Days RW": 0,
    "Contractor Number Injuries 1-3 Days RW": 0,
    "Operator Number of Other Injuries": 0,
    "Contractor Number of Other Injuries": 0,
    "Fire": "N",
    "Explosion": "N",
    "Loss of Well Control Surface": "N",
    "Major Collision": "N",
    "Crane": "N",
    "Reportable H2S Release": "N",
    "Shut Down Gas Release": "N",
    "Muster": "N",
    "Equipment Failure": "N",
    "Human Error": "N",
    "Slip Trip and Fall": "N",
    "Weather": "N",
    "Other Cause": "N",
}


def _rows():
    a = dict(
        OLD,
        **{
            "Number Fatalities": 1,
            "Fire": "Y",
            "Incident Summary": "The worker fell from the stairs to the deck.",
        },
    )
    b = dict(
        OLD,
        **{
            "Number Injury > 3 Days Lost Time": 2,
            "Crane": "Y",
            "Human Error": "Y",
            "Incident Summary": "The hand was caught between the load and the rail.",
        },
    )
    c = dict(
        NEW,
        **{
            "Operator Number Injuries 1-3 Days LT": 1,
            "Contractor Number Injuries 1-3 Days LT": 1,
            "Shut Down Gas Release": "Y",
            "Redacted Incident Summary": "Two workers were struck by a swinging hose.",
        },
    )
    d = dict(
        NEW,
        **{
            "Contractor Number Injuries >3 Days RW": 1,
            "Muster": "Y",
            "Redacted Incident Summary": "Felt pain in the back while pulling a line.",
        },
    )
    return [ir.normalize_record(r) for r in (a, b, c, d)]


def test_header_aliases_join_two_eras():
    a, b, c, d = _rows()
    assert (a.year, a.fatalities, a.flags["fire"]) == (2023, 1, True)
    assert (b.lost_time, b.causes["human_error"]) == (2, True)
    assert (c.year, c.lost_time, c.flags["gas_release"]) == (2024, 2, True)
    assert (d.restricted, d.flags["muster"], d.coded_cause) == (1, True, False)
    assert c.summary.startswith("Two workers")


def test_outcome_is_the_most_severe_harm():
    assert [r.outcome for r in _rows()] == [
        "fatality",
        "lost_time",
        "lost_time",
        "restricted",
    ]


def test_annual_table_and_rates_match_hand_calculation():
    table = ir.annual_table(_rows(), years=(2023, 2024))
    assert table[2023]["incidents"] == 2 and table[2023]["fatalities"] == 1
    assert table[2023]["lost_time_persons"] == 2
    assert (
        table[2024]["lost_time_persons"] == 2 and table[2024]["restricted_persons"] == 1
    )
    assert (
        table[2024]["incidents_lost_time"] == 1
        and table[2024]["incidents_restricted"] == 1
    )
    rates = ir.rates_per_million_hours(table, {2023: 2.0, 2024: 4.0})
    assert rates[2023]["fatalities"] == pytest.approx(0.5)
    assert rates[2023]["lost_time_persons"] == pytest.approx(1.0)
    assert rates[2024]["lost_time_persons"] == pytest.approx(0.5)


def test_rates_refuse_a_year_without_hours():
    table = ir.annual_table(_rows(), years=(2023, 2024))
    with pytest.raises(KeyError):
        ir.rates_per_million_hours(table, {2023: 2.0})


def test_trailing_running_mean_needs_a_full_window():
    values = {2019: 1, 2020: 2, 2021: 3, 2022: 4, 2023: 5, 2024: 6}
    mean = ir.trailing_mean(values, window=5)
    assert 2022 not in mean
    assert mean[2023] == pytest.approx(3.0) and mean[2024] == pytest.approx(4.0)


def test_coded_cause_shares_count_uncoded_records():
    shares = ir.coded_cause_shares(_rows())
    assert shares["human_error"] == pytest.approx(0.25)
    assert shares["no_coded_cause"] == pytest.approx(0.75)


def test_mechanism_by_outcome_uses_supplied_labels():
    rows = _rows()
    labels = {
        ir.record_key(rows[1]): "caught_between",
        ir.record_key(rows[2]): "struck_by",
    }
    matrix = ir.mechanism_by_outcome(rows, labels)
    assert matrix["lost_time"]["caught_between"] == 1
    assert matrix["lost_time"]["struck_by"] == 1
    assert sum(matrix["lost_time"].values()) == 2


def test_mechanism_by_outcome_counts_each_requested_outcome_apart():
    rows = _rows()
    outcomes = tuple(dict.fromkeys(r.outcome for r in rows))
    assert len(outcomes) >= 2
    labels = {ir.record_key(r): "struck_by" for r in rows}
    matrix = ir.mechanism_by_outcome(rows, labels, outcomes=outcomes)
    assert set(matrix) == set(outcomes)
    for outcome in outcomes:
        expected = sum(r.outcome == outcome for r in rows)
        assert matrix[outcome]["struck_by"] == expected


def test_mechanism_by_outcome_refuses_a_missing_or_unknown_label():
    rows = _rows()
    with pytest.raises(KeyError):
        ir.mechanism_by_outcome(rows, {ir.record_key(rows[1]): "struck_by"})
    with pytest.raises(ValueError):
        ir.mechanism_by_outcome(
            rows, {ir.record_key(rows[1]): "struck_by", ir.record_key(rows[2]): "luck"}
        )


def test_record_key_is_date_and_summary_digest():
    key = ir.record_key(_rows()[0])
    assert key.startswith("2023-03-01:") and len(key) == len("2023-03-01:") + 12


def test_unknown_header_is_refused():
    with pytest.raises(ValueError, match="Date"):
        ir.normalize_record({"Incident Summary": "x"})


def test_text_date_is_read_and_note_text_is_refused():
    record = ir.normalize_record(dict(OLD, Date="11-Apr-2015"))
    assert record.year == 2015 and record.date.month == 4
    with pytest.raises(ValueError, match="Date"):
        ir.normalize_record(dict(OLD, Date="Note: totals differ"))
