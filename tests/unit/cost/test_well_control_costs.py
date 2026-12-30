"""Published costs of offshore blowouts and losses of well control."""

from __future__ import annotations

import csv
import math
import re
import shutil
from pathlib import Path

import pytest

from worldenergydata.cost import well_control_costs as wcc

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data" / "modules" / "hse" / "well_control_costs"


@pytest.fixture(scope="module")
def dataset():
    return wcc.load(DATA)


@pytest.fixture()
def copy(tmp_path):
    target = tmp_path / "well_control_costs"
    shutil.copytree(DATA, target)
    return target


def _edit(path: Path, match: dict, change: dict) -> None:
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows, cols = list(reader), reader.fieldnames
    hit = 0
    for row in rows:
        if all(row[k] == v for k, v in match.items()):
            row.update(change)
            hit += 1
    assert hit, match
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def test_committed_dataset_validates(dataset):
    assert wcc.validate(dataset) == []


def test_counts(dataset):
    summary = wcc.summary(dataset)
    assert summary["events"] == 53
    assert summary["events_in_scope"] == 50
    assert summary["events_with_cost"] == 21
    assert summary["costs"] == 66
    assert summary["costs_by_status"] == {"estimate": 20, "final": 39, "provision": 7}


def test_one_row_per_event_with_published_facts(dataset):
    rows = {row["event_id"]: row for row in wcc.event_table(dataset)}
    assert len(rows) == len(dataset.events)
    macondo = rows["macondo-2010"]
    assert macondo["deaths"] == "11"
    assert macondo["water_depth"] == "5000 ft"
    assert macondo["activity"] == "drilling"
    assert macondo["facility_lost"] == "yes"
    assert macondo["days_to_control"] == "87 days"
    assert rows["montara-2009"]["wellhead"] == "surface (inferred)"
    assert (
        rows["hercules-265-2013"]["repo_links"]
        == "bsee_incinv:2013-07-23|ST 220|G24980"
    )
    assert rows["vermilion-380-2010"]["in_scope"] == "no"


def test_days_to_control_derived_from_dates_is_marked(dataset):
    ixtoc = {row["event_id"]: row for row in wcc.event_table(dataset)}["ixtoc-1979"]
    # 3 Jun 1979 to 23 Mar 1980; no source states the count.
    assert ixtoc["days_to_control"] == "294 days (derived from dates)"


def test_usd_2026_for_usd_cost_uses_public_escalation(dataset):
    from worldenergydata.cost.escalation import CostEscalator
    from worldenergydata.cost.timeseries.dataset import read_timeseries_csv

    escalator = CostEscalator(
        read_timeseries_csv(
            ROOT / "data/modules/cost/curated/cost_component_timeseries.csv"
        )
    )
    row = {r["cost_id"]: r for r in wcc.cost_table(dataset, root=ROOT)}[
        "macondo-2010-c06"
    ]
    assert (
        row["amount"] == "4"
        and row["scale"] == "billion"
        and row["money_year"] == "2012"
    )
    expected = 4e9 * escalator.factor(2012, 2026, public_only=True).factor / 1e6
    assert math.isclose(float(row["usd_2026_mm"]), expected, rel_tol=1e-5)
    assert row["fx_rate_usd_per_unit"] == "1"


def test_usd_2026_for_non_usd_cost_converts_in_money_year_first(dataset):
    row = {r["cost_id"]: r for r in wcc.cost_table(dataset, root=ROOT)}[
        "montara-2009-c03"
    ]
    assert (row["amount"], row["currency"], row["money_year"]) == (
        "510000",
        "AUD",
        "2012",
    )
    factor = float(row["escalation_factor"])
    assert math.isclose(
        float(row["usd_2026_mm"]), 510000 * 1.0359 * factor / 1e6, rel_tol=1e-5
    )
    nok = {r["cost_id"]: r for r in wcc.cost_table(dataset, root=ROOT)}[
        "snorre-a-2004-c01"
    ]
    assert math.isclose(float(nok["fx_rate_usd_per_unit"]), 1 / 6.4412, rel_tol=1e-9)


def test_costs_outside_index_coverage_have_no_2026_value(dataset):
    rows = [
        r for r in wcc.cost_table(dataset, root=ROOT) if int(r["money_year"]) < 1998
    ]
    assert rows
    for row in rows:
        assert row["usd_2026_mm"] == ""
        assert "outside" in row["usd_2026_note"]


def test_per_day_rates_are_flagged(dataset):
    rows = [
        r for r in wcc.cost_table(dataset, root=ROOT) if r["amount_basis"] == "per_day"
    ]
    assert {r["event_id"] for r in rows} == {"elgin-2012"}
    assert all("per day" in r["usd_2026_note"] for r in rows)


@pytest.mark.parametrize(
    ("file", "match", "change", "message"),
    [
        ("costs.csv", {"cost_id": "macondo-2010-c01"}, {"status": "guess"}, "status"),
        ("costs.csv", {"cost_id": "macondo-2010-c01"}, {"covers": "misc"}, "covers"),
        (
            "costs.csv",
            {"cost_id": "macondo-2010-c01"},
            {"event_id": "nowhere"},
            "unknown event",
        ),
        (
            "costs.csv",
            {"cost_id": "macondo-2010-c01"},
            {"source_id": "nowhere"},
            "unknown source",
        ),
        ("costs.csv", {"cost_id": "macondo-2010-c01"}, {"amount": "lots"}, "amount"),
        ("costs.csv", {"cost_id": "macondo-2010-c01"}, {"currency": "usd"}, "currency"),
        (
            "costs.csv",
            {"cost_id": "macondo-2010-c01"},
            {"quote": "no number in this quote"},
            "quote",
        ),
        (
            "costs.csv",
            {"cost_id": "macondo-2010-c01"},
            {
                "quote": "one two three four five six seven eight nine ten 11 12 13 14 15"
            },
            "15 words",
        ),
        (
            "costs.csv",
            {"cost_id": "macondo-2010-c01"},
            {"overlaps_with": "montara-2009-c01"},
            "overlap",
        ),
        (
            "costs.csv",
            {"cost_id": "ixtoc-1979-c01"},
            {"currency": "AUD"},
            "exchange rate",
        ),
        (
            "facts.csv",
            {"event_id": "macondo-2010", "field": "deaths"},
            {"value": "eleven"},
            "deaths",
        ),
        (
            "facts.csv",
            {"event_id": "macondo-2010", "field": "deaths"},
            {"field": "colour"},
            "field",
        ),
        (
            "facts.csv",
            {"event_id": "macondo-2010", "field": "water_depth"},
            {"unit": "fathom"},
            "unit",
        ),
        (
            "sources.csv",
            {"source_id": "scotlegal-elgin-2015"},
            {"quoted_official_source": ""},
            "trade press",
        ),
        ("sources.csv", {"source_id": "bp-20f-2018"}, {"url": "ftp://x"}, "url"),
        (
            "sources.csv",
            {"source_id": "bp-20f-2018"},
            {"accessed_date": "30/12/2026"},
            "accessed",
        ),
        ("events.csv", {"event_id": "macondo-2010"}, {"country": "USA"}, "country"),
        (
            "events.csv",
            {"event_id": "macondo-2010"},
            {"repo_links": "bsee_incinv:2010/4/20"},
            "repo link",
        ),
    ],
)
def test_validation_rejects(copy, file, match, change, message):
    _edit(copy / file, match, change)
    errors = wcc.validate(wcc.load(copy))
    assert any(message in error for error in errors), errors


def test_note_matches_the_data(dataset):
    note = (DATA / "README.md").read_text(encoding="utf-8")
    summary = wcc.summary(dataset)
    first = note.split("\n## ")[0]
    for key in ("events", "events_with_cost", "costs"):
        assert re.search(rf"\b{summary[key]}\b", first), key
    assert f"{summary['costs_by_status']['final']} are final" in first


def test_no_cost_is_invented_for_events_without_one(dataset):
    with_cost = {c.event_id for c in dataset.costs}
    for event_id in (
        "usumacinta-2007",
        "ekofisk-bravo-1977",
        "santa-barbara-platform-a-1969",
    ):
        assert event_id not in with_cost
