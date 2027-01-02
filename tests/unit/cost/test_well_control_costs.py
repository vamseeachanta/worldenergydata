"""Published costs of offshore blowouts and losses of well control."""

from __future__ import annotations

import csv
import dataclasses
import datetime
import math
import re
import shutil
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.cost import well_control_costs as wcc

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data" / "modules" / "hse" / "well_control_costs"


@pytest.fixture(scope="module")
def dataset():
    return wcc.load(DATA)


@pytest.fixture()
def copy(tmp_path):
    target = wcc.data_dir(tmp_path)
    shutil.copytree(DATA, target)
    return target


def _rows(path: Path) -> tuple[list[dict], list[str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        return list(reader), list(reader.fieldnames)


def _write(path: Path, rows: list[dict], cols: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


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


def test_macondo_control_dates_have_distinct_evidence(dataset):
    facts = {
        f.value: (f.source_id, f.quote)
        for f in dataset.facts
        if f.event_id == "macondo-2010" and f.field == "control_date"
    }
    assert facts["2010-07-15"] == (
        "epa-dwh-enforcement",
        "before it was finally capped on July 15, 2010",
    )
    assert facts["2010-09-19"] == (
        "edla-phase2-2015",
        "On September 19, 2010, the NIC stated that the MC 252 Well was killed.",
    )
    row = next(r for r in wcc.event_table(dataset) if r["event_id"] == "macondo-2010")
    assert row["control_dates"] == "2010-07-15; 2010-09-19"
    assert row["control_notes"] == "2010-07-15: capped; 2010-09-19: declared killed"
    assert row["days_to_control"] == "87 days"


@pytest.mark.parametrize(
    "charge,part",
    [
        ("c01", "c05"),
        ("c01", "c08"),
        ("c01", "c09"),
        ("c03", "c06"),
        ("c04", "c02"),
        ("c04", "c03"),
        ("c04", "c07"),
        ("c04", "c08"),
        ("c04", "c09"),
    ],
)
def test_macondo_charges_flag_components_in_both_directions(dataset, charge, part):
    rows = {r["cost_id"]: r for r in wcc.cost_table(dataset, root=ROOT)}
    first, second = f"macondo-2010-{charge}", f"macondo-2010-{part}"
    for cost, peer in ((first, second), (second, first)):
        assert peer in rows[cost]["overlaps_with"].split(";")
        assert peer in rows[cost]["usd_2026_note"]


def test_adriatic_proceeds_and_deductible_are_complementary(dataset):
    rows = {r["cost_id"]: r for r in wcc.cost_table(dataset, root=ROOT)}
    proceeds = rows["adriatic-iv-2004-c01"]
    deductible = rows["adriatic-iv-2004-c03"]
    for row, other in ((proceeds, deductible), (deductible, proceeds)):
        assert other["cost_id"] not in row["overlaps_with"].split(";")
        assert other["cost_id"] not in row["usd_2026_note"]
        assert (row["scale"], row["currency"]) == ("million", "USD")
    assert int(proceeds["amount"]) + int(deductible["amount"]) == 50


def test_redirected_events_csv_preserves_all_records_under_cp1252(dataset, tmp_path):
    path = tmp_path / "events.csv"
    with path.open("w", encoding="cp1252") as redirected, redirect_stdout(redirected):
        assert wcc.main(["--root", str(ROOT), "--table", "events"]) == 0
    rows, columns = _rows(path)
    assert columns == list(wcc.EVENT_COLUMNS)
    assert len(rows) == 53
    assert rows == wcc.event_table(dataset)
    assert any("井涌事故" in row["scope_note"] for row in rows)


def test_eugene_island_condensate_is_an_estimate_at_the_well(dataset):
    rows = {r["event_id"]: r for r in wcc.event_table(dataset)}
    row = rows["bsee-20030308-ei107"]
    assert row["oil_spilled"] == ""
    assert "10 bbl (operator estimate" in row["condensate_expelled"]
    assert "assumed" in row["condensate_expelled"]


def test_spill_rate_keeps_its_qualification_with_the_value(dataset):
    rows = {r["event_id"]: r for r in wcc.event_table(dataset)}
    assert rows["taylor-mc20-2004"]["oil_spilled"] == (
        "55 bbl/day (highest daily sheen volume in the Taylor Energy contractor "
        "reports since September 2014); 9-108 bbl/day (NOAA NCCOS flow-rate "
        "estimate, published 24 June 2019)"
    )
    assert (
        "2000-3000 tonnes/day (rate on 25 April 1977)"
        in rows["ekofisk-bravo-1977"]["oil_spilled"]
    )


def test_spill_measurement_refuses_a_trailing_newline(dataset):
    fact = next(f for f in dataset.facts if f.field == "oil_spilled")
    bad = dataclasses.replace(fact, value="10\n")
    with pytest.raises(ValueError, match="oil_spilled must be a number"):
        wcc.event_table(dataclasses.replace(dataset, facts=(bad,)))


def test_taylor_claim_preserves_the_published_lower_bound(dataset):
    row = next(c for c in dataset.costs if c.cost_id == "taylor-mc20-2004-c06")
    assert row.amount == "128367063.57"
    assert "more than $128,367,063.57" in row.quote
    assert row.status == "estimate"


def test_facility_loss_identifies_the_vessel(dataset):
    rows = {r["event_id"]: r for r in wcc.event_table(dataset)}
    assert "liftboat Mako" in rows["ks-endeavour-2012"]["facility_lost_notes"]
    assert rows["macondo-2010"]["facility_lost_notes"] == ""


def test_single_day_to_control(dataset):
    rows = {r["event_id"]: r for r in wcc.event_table(dataset)}
    assert rows["snorre-a-2004"]["days_to_control"] == "1 day (derived from dates)"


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


@pytest.mark.parametrize(
    "rate", ["NaN", "nan", "inf", "0", "0.0", "", "-1.0359", "1e0", "x"]
)
def test_bad_exchange_rates_are_refused(copy, rate):
    _edit(copy / "fx_rates.csv", {"currency": "AUD", "year": "2012"}, {"rate": rate})
    errors = wcc.validate(wcc.load(copy))
    assert any("rate must be a finite positive number" in e for e in errors), errors
    with pytest.raises(ValueError, match="invalid dataset"):
        wcc.cost_table(wcc.load(copy), root=ROOT)


def test_zero_nok_rate_is_refused_not_divided(copy):
    _edit(copy / "fx_rates.csv", {"currency": "NOK", "year": "2005"}, {"rate": "0"})
    assert wcc.main(["--root", str(copy.parents[3]), "--table", "costs"]) == 1


def test_duplicate_currency_year_rate_is_refused(copy):
    rows, cols = _rows(copy / "fx_rates.csv")
    rows.append(dict(rows[0], rate="0.6951"))
    _write(copy / "fx_rates.csv", rows, cols)
    errors = wcc.validate(wcc.load(copy))
    assert any("duplicate fx currency-year pairs" in e for e in errors), errors


@pytest.mark.parametrize("amount", ["inf", "NaN", "1e3", "-4", "0"])
def test_nonfinite_or_nonpositive_amounts_are_refused(copy, amount):
    _edit(copy / "costs.csv", {"cost_id": "macondo-2010-c01"}, {"amount": amount})
    errors = wcc.validate(wcc.load(copy))
    assert any("amount must be a positive number" in e for e in errors), errors


@pytest.mark.parametrize(
    "amount",
    ["9" * 400, "1" + "0" * 300, "12\n"],
    ids=["overflow", "scaled", "newline"],
)
def test_unusable_amounts_are_refused(dataset, amount):
    costs = tuple(
        dataclasses.replace(c, amount=amount) if c.cost_id == "macondo-2010-c01" else c
        for c in dataset.costs
    )
    data = dataclasses.replace(dataset, costs=costs)
    assert any("amount" in error for error in wcc.validate(data))
    with pytest.raises(ValueError, match="invalid dataset"):
        wcc.cost_table(data, root=ROOT)


@pytest.mark.parametrize(
    "rate",
    ["9" * 400, "0." + "0" * 310 + "1", "2\n"],
    ids=["overflow", "inverse", "newline"],
)
def test_unusable_exchange_rates_are_refused(dataset, rate):
    rates = tuple(
        dataclasses.replace(r, rate=rate) if r.currency == "BRL" else r
        for r in dataset.fx_rates
    )
    data = dataclasses.replace(dataset, fx_rates=rates)
    assert any("rate" in error for error in wcc.validate(data))
    with pytest.raises(ValueError, match="invalid dataset"):
        wcc.cost_table(data, root=ROOT)


def test_conversion_cannot_export_infinity_from_finite_inputs(copy, tmp_path, capsys):
    ppi = Path("data/modules/cost/curated/cost_component_timeseries.csv")
    (tmp_path / ppi).parent.mkdir(parents=True)
    shutil.copyfile(ROOT / ppi, tmp_path / ppi)
    # Both inputs fit in a float, but their product exceeds its range.
    huge = "1" + "0" * 200
    _edit(copy / "costs.csv", {"cost_id": "montara-2009-c03"}, {"amount": huge})
    _edit(copy / "fx_rates.csv", {"currency": "AUD", "year": "2012"}, {"rate": huge})
    assert wcc.main(["--root", str(tmp_path), "--table", "costs"]) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "montara-2009-c03" in captured.err
    with pytest.raises(ValueError, match="montara-2009-c03"):
        wcc.cost_table(wcc.load(copy), root=tmp_path)


def test_cli_rejects_non_text_arguments_before_parsing():
    with pytest.raises(TypeError, match="text"):
        wcc.main(["--root", np.timedelta64(1, "D")])


def test_none_is_not_an_explicit_project_root(dataset):
    with pytest.raises(TypeError, match="Path"):
        wcc.cost_table(dataset, root=None)


def test_none_is_not_an_argument_sequence(monkeypatch):
    monkeypatch.setattr("sys.argv", ["well_control_costs", "--root", str(ROOT)])
    with pytest.raises(TypeError, match="text"):
        wcc.main(None)


def test_1997_money_year_gets_no_2026_value(copy):
    _edit(copy / "costs.csv", {"cost_id": "macondo-2010-c01"}, {"money_year": "1997"})
    row = {r["cost_id"]: r for r in wcc.cost_table(wcc.load(copy), root=ROOT)}[
        "macondo-2010-c01"
    ]
    assert row["usd_2026_mm"] == "" and row["escalation_factor"] == ""
    assert "outside the held index coverage" in row["usd_2026_note"]


def test_1998_is_the_first_covered_money_year(copy):
    _edit(copy / "costs.csv", {"cost_id": "macondo-2010-c01"}, {"money_year": "1998"})
    row = {r["cost_id"]: r for r in wcc.cost_table(wcc.load(copy), root=ROOT)}[
        "macondo-2010-c01"
    ]
    assert row["usd_2026_mm"] != ""


def test_money_year_after_target_is_refused(copy):
    _edit(copy / "costs.csv", {"cost_id": "macondo-2010-c01"}, {"money_year": "2027"})
    errors = wcc.validate(wcc.load(copy))
    assert any("money_year after 2026" in e for e in errors), errors


def test_converted_rows_carry_escalation_caveats(dataset):
    rows = [r for r in wcc.cost_table(dataset, root=ROOT) if r["usd_2026_mm"]]
    assert rows
    for row in rows:
        assert "method assumption: capital-cost PPI blend" in row["usd_2026_note"]
        assert "Provisional partial-year means" in row["usd_2026_note"]


@pytest.mark.parametrize("table", ["costs", "events"])
def test_header_only_tables_are_refused_cleanly(copy, table, capsys):
    for name in (
        ("costs.csv",)
        if table == "costs"
        else (
            "events.csv",
            "facts.csv",
            "costs.csv",
        )
    ):
        rows, cols = _rows(copy / name)
        _write(copy / name, [], cols)
    errors = wcc.validate(wcc.load(copy))
    assert any("has no rows" in e for e in errors), errors
    assert wcc.main(["--root", str(copy.parents[3]), "--table", table]) == 1
    assert "has no rows" in capsys.readouterr().err


def test_empty_facts_still_export_every_column(copy):
    rows, cols = _rows(copy / "facts.csv")
    _write(copy / "facts.csv", [], cols)
    table = wcc.event_table(wcc.load(copy))
    assert list(table[0]) == list(wcc.EVENT_COLUMNS)
    assert table[0]["control_dates"] == "" and table[0]["days_to_control"] == ""


def test_control_date_before_event_is_refused(copy):
    _edit(
        copy / "facts.csv",
        {"event_id": "ixtoc-1979", "field": "control_date"},
        {"value": "1979-03-23"},
    )
    errors = wcc.validate(wcc.load(copy))
    assert any("control_date precedes the event date" in e for e in errors), errors
    with pytest.raises(ValueError, match="invalid dataset"):
        wcc.event_table(wcc.load(copy))


def test_ensco_51_is_not_recorded_as_a_lost_facility(dataset):
    rows = {row["event_id"]: row for row in wcc.event_table(dataset)}
    assert rows["bsee-20010301-ei284"]["facility_lost"] == ""


def test_hercules_fire_duration_is_kept_apart_from_control(dataset):
    row = {r["event_id"]: r for r in wcc.event_table(dataset)}["hercules-265-2013"]
    assert row["fire_duration"] == "71 hours"
    # 23 Jul 2013 to 25 Jul = 2, 26 Jul = 3, 10 Aug = 18, 12 Nov = 112 days.
    assert row["days_to_control"] == (
        "2 days to 2013-07-25; 3 days to 2013-07-26; 18 days to 2013-08-10; "
        "112 days to 2013-11-12 (derived from dates)"
    )
    assert "date conflicts" in row["control_notes"]


def test_elgin_measurements_are_the_fields(dataset):
    row = {r["event_id"]: r for r in wcc.event_table(dataset)}["elgin-2012"]
    assert row["water_depth"] == "93 m"
    assert row["oil_spilled"] == ""


@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(True),
        np.int32(4),
        np.timedelta64(4, "D"),
        np.float64("nan"),
        float("nan"),
        None,
        datetime.date(2012, 1, 1),
        datetime.timedelta(days=4),
        complex(4, 0),
        np.ma.masked,
    ],
)
def test_non_text_fields_are_refused(dataset, value):
    bad = dataclasses.replace(dataset.costs[0], amount=value)
    data = dataclasses.replace(dataset, costs=(bad,) + dataset.costs[1:])
    errors = wcc.validate(data)
    assert errors and "must be text" in errors[0], errors
    with pytest.raises(ValueError, match="invalid dataset"):
        wcc.cost_table(data, root=ROOT)
    rate = dataclasses.replace(dataset.fx_rates[0], rate=value)
    assert (
        "must be text"
        in wcc.validate(
            dataclasses.replace(dataset, fx_rates=(rate,) + dataset.fx_rates[1:])
        )[0]
    )


def test_validate_refuses_a_non_dataset():
    with pytest.raises(TypeError):
        wcc.validate({"events": []})


def test_blank_ids_cannot_move_a_cost_to_an_unrelated_event(copy):
    _edit(copy / "events.csv", {"event_id": "bsee-20070823-mp91"}, {"event_id": ""})
    _edit(copy / "costs.csv", {"cost_id": "bsee-20020808-gi93-c01"}, {"event_id": " "})
    data = wcc.load(copy)
    errors = wcc.validate(data)
    assert any("events" in e and "event_id" in e for e in errors)
    assert any("costs" in e and "event_id" in e for e in errors)
    with pytest.raises(ValueError, match="event_id"):
        wcc.event_table(data)


@pytest.mark.parametrize("value", ["", "  ", "bad;id", "NaN"])
def test_invalid_cost_id_without_overlaps(dataset, value):
    costs = [
        (
            dataclasses.replace(c, cost_id=value)
            if c.cost_id == "bsee-20020808-gi93-c01"
            else c
        )
        for c in dataset.costs
    ]
    data = dataclasses.replace(dataset, costs=costs)
    assert any("cost_id" in e for e in wcc.validate(data))
    with pytest.raises(ValueError, match="cost_id"):
        wcc.cost_table(data, root=ROOT)


@pytest.mark.parametrize(
    "source, tables",
    [
        ("bsee-20020808-gi93-panel", ("sources", "facts", "costs")),
        ("fed-g5a-20060103", ("sources", "fx_rates")),
    ],
)
def test_blank_source_and_matching_references_are_invalid(copy, source, tables):
    for table in tables:
        _edit(copy / f"{table}.csv", {"source_id": source}, {"source_id": ""})
    errors = wcc.validate(wcc.load(copy))
    for table in tables:
        assert any(table in e and "source_id" in e for e in errors)


def test_unquoted_commas_cannot_truncate_taylor_evidence(copy, capsys):
    path = copy / "costs.csv"
    text = path.read_text(encoding="utf-8")
    quote = '"the Fund has incurred more than $128,367,063.57 in"'
    line = text[: text.index(quote)].count("\n") + 1
    message = f"costs.csv line {line}"
    path.write_text(text.replace(quote, quote.strip('"')), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        wcc.load(copy)
    assert wcc.main(["--root", str(copy.parents[3]), "--table", "costs"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert message in captured.err


@pytest.mark.parametrize("problem", ["missing column", "short row", "unclosed quote"])
def test_csv_structure_error_stops_cli_before_export(copy, capsys, problem):
    path = copy / "sources.csv"
    rows, cols = _rows(path)
    if problem == "missing column":
        for row in rows:
            del row[cols[-1]]
        _write(path, rows, cols[:-1])
    else:
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        lines[-1] = lines[-1].rsplit(",", 1)[0]
        if problem == "unclosed quote":
            lines[-1] += ',"'
        path.write_text("".join(lines), encoding="utf-8")
    assert wcc.main(["--root", str(copy.parents[3]), "--table", "events"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "sources.csv" in captured.err


@pytest.mark.parametrize(
    "folder", [None, False, np.bool_(False), np.int32(0), np.ma.masked, ""]
)
def test_invalid_folder_never_selects_default_data(folder):
    with pytest.raises(TypeError, match="Path"):
        wcc.load(folder)


@pytest.mark.parametrize("root", ["", "   ", "bad\x00path"])
def test_cli_rejects_malformed_root_text(root):
    with pytest.raises(SystemExit) as exc:
        wcc.main(["--root", root])
    assert exc.value.code == 2


def test_hercules_265_damage_and_insurance_rows_are_linked(dataset):
    rows = {r["cost_id"]: r for r in wcc.cost_table(dataset, root=ROOT)}
    damage, insurance = "hercules-265-2013-c04", "hercules-265-2013-c01"
    for cost, peer in ((damage, insurance), (insurance, damage)):
        assert peer in rows[cost]["overlaps_with"].split(";")
        assert peer in rows[cost]["usd_2026_note"]


WORKING_TEXT = re.compile(
    r"this sweep|left to|caller to decide|^added:|remain unconfirmed|"
    r"absent from the incinvrawdata|could not be opened|openable|sec 403",
    re.IGNORECASE,
)


def test_scope_notes_state_facts_not_collection_work():
    events, _ = _rows(DATA / "events.csv")
    for row in events:
        assert not WORKING_TEXT.search(row["scope_note"]), row["event_id"]
    gaps = (DATA / "README.md").read_text(encoding="utf-8").split("## Gaps")[1]
    assert not WORKING_TEXT.search(gaps.split("## ")[0])


def test_high_island_a443_note_does_not_deny_its_recorded_estimate(dataset):
    costs = {r["cost_id"]: r for r in wcc.cost_table(dataset, root=ROOT)}
    assert costs["high-island-a443-2012-c02"]["amount"] == "300"
    note = {r["event_id"]: r for r in wcc.event_table(dataset)}[
        "high-island-a443-2012"
    ]["scope_note"]
    assert "$300" not in note


def test_walker_ridge_578_note_explains_underground_box():
    events = {r["event_id"]: r for r in _rows(DATA / "events.csv")[0]}
    note = events["bsee-20141027-wr578"]["scope_note"]
    assert events["bsee-20141027-wr578"]["in_scope"] == "no"
    assert "LWC - Underground" in note
    assert "cross flow" in note and "broach" in note


def test_usumacinta_activity_note_says_drilling_had_not_begun():
    facts = _rows(DATA / "facts.csv")[0]
    (row,) = [
        r
        for r in facts
        if r["event_id"] == "usumacinta-2007" and r["field"] == "activity"
    ]
    assert row["value"] == "other"
    assert "Sinan-52" in row["note"] and "Kab 103" in row["note"]


def test_frade_fine_rows_name_the_agreement_as_their_basis():
    events = {r["event_id"]: r for r in _rows(DATA / "events.csv")[0]}
    note = events["frade-2011"]["scope_note"]
    assert "signed MPF agreement" in note and "ANP" in note
    assert "face value" not in note and "do not reconcile" in note
    costs = {r["cost_id"]: r for r in _rows(DATA / "costs.csv")[0]}
    for paid, total, pct in (("c02", "c01", "30.2%"), ("c04", "c03", "20.6%")):
        cut = 1 - float(costs[f"frade-2011-{paid}"]["amount"]) / float(
            costs[f"frade-2011-{total}"]["amount"]
        )
        assert f"{cut:.1%}" == pct and pct in note


def test_taylor_readme_limits_the_bsee_figures_to_their_period():
    text = " ".join((DATA / "README.md").read_text(encoding="utf-8").split())
    assert "highest reported daily rate" not in text
    assert "average over the reporting period" not in text
    assert "seven months" in text and "sea surface" in text
    assert "9 to 108 bbl/day" in text and "coastalscience.noaa.gov" in text


def test_ei277_spill_note_says_condensate_and_oil(dataset):
    rows = {r["event_id"]: r for r in wcc.event_table(dataset)}
    assert rows["bsee-20040209-ei277"]["oil_spilled"] == (
        "5.4 bbl (condensate and oil)"
    )


def test_frade_face_value_rows_do_not_claim_a_30_percent_discount():
    costs = {r["cost_id"]: r for r in _rows(DATA / "costs.csv")[0]}
    for cid in ("frade-2011-c01", "frade-2011-c03"):
        note = costs[cid]["description"]
        assert "30%" not in note and "face value" in note


@pytest.mark.parametrize(
    "event_id, note",
    [
        ("montara-2009", "source states no fatalities"),
        ("ekofisk-bravo-1977", "source states no loss of life or serious injury"),
    ],
)
def test_zero_deaths_note_preserves_source_limits(dataset, event_id, note):
    fact = next(
        f for f in dataset.facts if f.event_id == event_id and f.field == "deaths"
    )
    assert fact.value == "0"
    assert fact.note == note


def test_brazos_fatality_is_recorded(dataset):
    rows = {r["event_id"]: r for r in wcc.event_table(dataset)}
    row = rows["bsee-20010713-ba417"]
    assert row["deaths"] == "1"
    assert "deaths not recorded" not in row["scope_note"]


def test_santa_barbara_spill_distinguishes_fault_release(dataset):
    rows = {r["event_id"]: r for r in wcc.event_table(dataset)}
    assert rows["santa-barbara-platform-a-1969"]["oil_spilled"] == (
        "100000 bbl (natural faults through December 1969); 80000 bbl"
    )


def test_approximate_spills_keep_the_qualifier(dataset):
    rows = {r["event_id"]: r for r in wcc.event_table(dataset)}
    for fact in dataset.facts:
        if fact.field == "oil_spilled" and re.search(
            r"approximately|aproximadamente", fact.quote, re.I
        ):
            spill = rows[fact.event_id]["oil_spilled"]
            assert f"{fact.value} {fact.unit} (approximately" in spill


@pytest.mark.parametrize("value", ["2-1", "10.01-9.99", "1.0000000000000001-1"])
def test_reversed_measurement_is_refused(dataset, value):
    spill = next(f for f in dataset.facts if f.field == "oil_spilled")
    data = dataclasses.replace(
        dataset, facts=(dataclasses.replace(spill, value=value),)
    )
    with pytest.raises(ValueError, match="oil_spilled"):
        wcc.event_table(data)


def test_missing_root_reports_input_error(tmp_path, capsys):
    assert wcc.main(["--root", str(tmp_path / "absent")]) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "events.csv" in captured.err
