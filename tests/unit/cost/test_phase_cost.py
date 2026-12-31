"""Three synthetic revisions of one scope, with independently priced assets."""

import json
from datetime import datetime, timedelta

import numpy as np
import pytest

from worldenergydata.cost.phase_cost import compare_project_costs

SOURCE = "https://example.org"


@pytest.fixture
def rounds():
    base = dict(money_year=np.int32(2020), count=2, source=SOURCE)
    well = dict(base, phase="Build", activity="Drill", asset="Well", unit_usd=30)
    tree = dict(base, phase="Build", activity="Install", asset="Tree", unit_usd=10)
    site = dict(base, phase="Plan", activity="Survey", asset="Site", unit_usd=10)
    revisions = [(2020, 100, 2), (2026, 160, np.int32(3)), (2026, 150, 1)]
    result = []
    for year, budget, count in revisions:
        items = [dict(well, count=count), tree.copy(), dict(site, money_year=year)]
        row = dict(money_year=year, published_usd=budget, source=SOURCE)
        result.append(dict(row, items=items))
    return result


def test_reconcile_three_rounds(rounds):
    report = compare_project_costs(rounds)
    json.dumps(report, allow_nan=False)
    first, middle, last = report["rounds"]
    assert first["phase_usd"] == {"Build": 80, "Plan": 20}
    assert first["activity_usd"]["Build"] == {"Drill": 60, "Install": 20}
    assert first["gap_usd"] == 0 and first["change"] is None
    factor = (400.1825 / 313.95 + 336.447 / 269.5417) / 2
    assert middle["items"][0]["count"] == 3
    assert middle["items"][0]["subtotal_money_year"] == 2026
    assert middle["items"][0]["money_year"] == 2020
    assert middle["money_year"] == 2026 and middle["source"] == SOURCE
    assert middle["built_usd"] == pytest.approx(110 * factor + 20)
    assert middle["gap_usd"] == pytest.approx(110 * factor + 20 - 160)
    assert middle["change"]["published_usd"] == pytest.approx(
        {"inflation_usd": 100 * (factor - 1), "real_growth_usd": 160 - 100 * factor}
    )
    assert last["change"]["built_usd"]["real_growth_usd"] == pytest.approx(-60 * factor)
    assert last["change"]["published_usd"] == {
        "inflation_usd": 0,
        "real_growth_usd": -10,
    }


def test_money_year_and_budget_edges(rounds):
    for row, year, price in zip(rounds, [1998, 2026, 2026], [0, 1e12, 0.1]):
        row["items"] = [dict(row["items"][0], money_year=year, unit_usd=price, count=1)]
        row.update(money_year=year, published_usd=price)
    rounds[-1]["items"][0]["count"] = 3
    rounds[-1]["published_usd"] = 0.3
    assert [r["gap_usd"] for r in compare_project_costs(rounds)["rounds"]] == [0, 0, 0]


def test_incomplete_or_overlapping_scope(rounds):
    items = rounds[0]["items"]
    for bad in [rounds[:2], rounds * 2] + [
        [dict(rounds[0], items=lines), *rounds[1:]]
        for lines in ([], items * 2, [dict(i, count=0) for i in items])
    ]:
        with pytest.raises(ValueError):
            compare_project_costs(bad)
    for item in items:
        del item["unit_usd"]
    with pytest.raises(ValueError):
        compare_project_costs(rounds)


INVALID = [True, np.bool_(False), np.ma.masked, np.nan, None, -1, np.inf, 1j, " ", "\n"]
DATES = [timedelta(1), np.timedelta64(1), datetime.min, np.datetime64("2020")]


@pytest.mark.parametrize("bad", INVALID + DATES)
def test_reject_bad_fields(rounds, bad):
    for record in (rounds[0], rounds[0]["items"][0]):
        for key, value in record.items():
            record[key] = bad
            with pytest.raises(ValueError):
                compare_project_costs(rounds)
            record[key] = value
