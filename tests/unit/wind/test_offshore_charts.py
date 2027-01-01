"""Checks on the stored offshore wind series, events and the two charts."""

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from worldenergydata.wind import offshore_charts as oc

DATA = Path(__file__).resolve().parents[3] / "data" / "modules" / "wind"
NS = "{http://www.w3.org/2000/svg}"


@pytest.fixture(scope="module")
def costs():
    return oc.load_costs(DATA / oc.COST_FILE)


@pytest.fixture(scope="module")
def events():
    return oc.load_events(DATA / oc.EVENTS_FILE)


def test_cost_series_matches_the_totals_irena_states_in_its_text(costs):
    # Table S1 and the chapter 4 highlights: 5 518 to 2 852, a 48% fall.
    series = dict(costs)
    assert list(series) == list(range(2010, 2025))
    assert (series[2010], series[2024]) == (5518, 2852)
    assert round(100 * (1 - series[2024] / series[2010])) == 48


def test_cost_chart_plots_every_year_to_scale(costs):
    root = ET.fromstring(oc.cost_chart(costs, standalone=True))
    dots = [(float(c.get("cx")), float(c.get("cy"))) for c in root.iter(f"{NS}circle")]
    assert len(dots) == len(costs)
    assert dots == sorted(dots)
    per_usd = (dots[-1][1] - dots[0][1]) / (costs[0][1] - costs[-1][1])
    for (_, y), (_, value) in zip(dots, costs):
        assert y == pytest.approx(dots[0][1] + (costs[0][1] - value) * per_usd, abs=0.2)
    for year, value in costs:
        assert f"{year} {value:,}" in root.find(f"{NS}desc").text


def test_events_cover_every_kind_of_policy_and_the_main_european_rounds(events):
    assert {e.region for e in events} == {"US", "UK", "Denmark", "Germany"}
    kinds = {"Lease", "Tax credit", "Permit", "Stop-work", "Contract", "Auction"}
    assert kinds <= {e.type for e in events}


def test_policy_chart_shows_the_chosen_events_by_shape_not_colour(events):
    chosen = [e for e in events if e.figure_order]
    assert [e.figure_order for e in chosen] == list(range(1, 11))
    root = ET.fromstring(oc.policy_chart(events, standalone=True))
    words = " ".join(t.text for t in root.iter(f"{NS}text"))
    for e in chosen:
        assert e.figure_headline in words
    marks = [p.get("class") for p in root.iter(f"{NS}path")][2:]  # after the legend
    assert marks == ["b-navy" if e.effect == "helps" else "b-hatch" for e in chosen]


@pytest.mark.parametrize("chart", ["cost", "policy"])
def test_type_is_readable_on_a_360_px_phone(chart, costs, events):
    svg = oc.cost_chart(costs) if chart == "cost" else oc.policy_chart(events)
    sizes = [float(t.get("font-size")) for t in ET.fromstring(svg).iter(f"{NS}text")]
    assert min(sizes) * 328 / oc.WIDTH >= 9.5  # 360 px less the page margins


@pytest.mark.parametrize(
    "change",
    [
        ("2010-11-01", "2010-13-01"),
        ("2010-11-01", "2014-11-01"),
        (",helps,", ",good,"),
        ("https://", "http://"),
    ],
)
def test_bad_events_are_refused(tmp_path, change):
    text = (DATA / oc.EVENTS_FILE).read_text(encoding="utf-8")
    path = tmp_path / "events.csv"
    path.write_text(text.replace(*change), encoding="utf-8")
    with pytest.raises(ValueError):
        oc.load_events(path)


def test_gap_in_the_cost_series_is_refused(tmp_path):
    path = tmp_path / "costs.csv"
    path.write_text("year,usd_per_kw_2024\n2010,1\n2012,1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        oc.load_costs(path)


def test_main_writes_both_charts_in_both_forms(tmp_path):
    oc.main(str(DATA), str(tmp_path))
    assert len(list(tmp_path.glob("*.svg"))) == 2
    assert len(list(tmp_path.glob("*.svg.html"))) == 2


def test_cost_chart_requires_two_distinct_years(tmp_path):
    path = tmp_path / oc.COST_FILE
    path.write_text("year,usd_per_kw_2024\n2024,4000\n")
    with pytest.raises(ValueError, match="two distinct years"):
        oc.cost_chart(oc.load_costs(path))
