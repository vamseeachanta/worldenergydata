"""COMP r5.8 kit options: split legends and hover values on depth appendix panels.

Both options are opt in. The digest tests in test_series_kit.py keep every
figure that does not ask for them byte identical.
"""

import json
import re
from xml.etree import ElementTree as ET

import pytest

from worldenergydata.bsee.series import BANDS, with_trends
from worldenergydata.bsee.series.charts import make_figure, write_figures

NS = {"s": "http://www.w3.org/2000/svg"}
A, B = "a|All water depths", "b|All water depths"


def _rows():
    # Independent values: a rises by 10 a year, b is flat at 4. 2026 is partial.
    rows = [dict(group=A, year=y, value=10 * (y - 2015)) for y in range(2016, 2027)]
    rows += [dict(group=B, year=y, value=4) for y in range(2016, 2027)]
    return with_trends(rows, partial_year=2026).to_dict("records")


def _split(**options):
    return make_figure(
        "1A",
        "Two measures",
        "Count per year",
        "count",
        [(A, "Initial completion"), (B, "Other completion work")],
        "Note.",
        legend="split",
        **options,
    )


@pytest.fixture
def split_figure(tmp_path):
    write_figures(tmp_path, [_split()], _rows(), xlabel="Calendar year")
    return tmp_path


LEGEND = [
    "Initial completion, yearly",
    "Initial completion, 5 year trailing mean",
    "Other completion work, yearly",
    "Other completion work, 5 year trailing mean",
]


def _svg(directory, name="figure-1a.svg"):
    return ET.fromstring((directory / name).read_text(encoding="utf-8"))


def test_split_legend_names_each_line_type_in_reading_order(split_figure):
    root = _svg(split_figure)
    legends = root.findall(".//s:g[@data-legend]", NS)
    assert [g.get("data-legend") for g in legends] == ["0", "1", "2", "3"]
    texts = ["".join(g.find("s:text", NS).itertext()) for g in legends]
    assert texts == LEGEND


def test_split_groups_hold_one_line_type_each(split_figure):
    root = _svg(split_figure)
    groups = {g.get("data-series"): g for g in root.findall(".//s:g[@data-series]", NS)}
    assert sorted(groups) == ["0", "1", "2", "3"]
    assert [groups[str(i)].get("data-label") for i in range(4)] == LEGEND
    for index in ("0", "2"):
        kinds = [p.get("class") for p in groups[index].findall("s:path", NS)]
        assert kinds == ["annual"]
        points = groups[index].findall("s:circle", NS)
        assert len(points) == 11
        assert all("Annual value" in p.find("s:title", NS).text for p in points)
        assert not any("Five year mean" in p.find("s:title", NS).text for p in points)
    for index in ("1", "3"):
        kinds = [p.get("class") for p in groups[index].findall("s:path", NS)]
        assert kinds == ["trend"]
        targets = groups[index].findall("s:circle", NS)
        # Means run 2020 to 2025; the partial year enters no mean.
        assert [int(t.get("data-year")) for t in targets] == list(range(2020, 2026))
        assert all("Five year mean" in t.find("s:title", NS).text for t in targets)


def test_split_draws_means_beneath_the_yearly_points(split_figure):
    order = [
        g.get("data-series") for g in _svg(split_figure).iter() if g.get("data-series")
    ]
    assert order == ["1", "3", "0", "2"]


def test_split_page_reads_one_value_per_line_type(split_figure):
    page = (split_figure / "figure-1a.html").read_text(encoding="utf-8")
    series = json.loads(re.search(r"^const series = (.+);$", page, re.M).group(1))
    assert len(series) == 4
    by_year = [{row[0]: row[5] for row in s} for s in series]
    # Yearly a in 2020 is 50; its 5 year trailing mean is (10+20+30+40+50)/5 = 30.
    assert by_year[0][2020] == "50" and by_year[1][2020] == "30"
    assert by_year[2][2020] == "4" and by_year[3][2020] == "4"
    assert by_year[1][2019] == "No complete five year window"
    assert by_year[1][2026] == "No complete five year window"
    assert page.count('<th scope="col">Value</th>') == 1
    assert "Annual value</th>" not in page and "5 year mean</th>" not in page
    # The page pairs groups by their data-series number, not their drawing order.
    assert "dataset.series" in page


def test_split_rejects_figures_without_both_line_types():
    for options in (dict(means=False), dict(annual=False)):
        with pytest.raises(ValueError, match="split legend"):
            _split(**options)
    with pytest.raises(ValueError, match="split legend"):
        make_figure(
            "1D",
            "Bars",
            "Count per year",
            "count",
            [(A, "a"), (B, "b")],
            "Note.",
            kind="stacked_bar",
            legend="split",
        )
    with pytest.raises(ValueError, match="legend"):
        _split_bad = make_figure(
            "1A", "x", "Count per year", "count", [(A, "a")], "Note.", legend="both"
        )


def _appendix(tmp_path, hover):
    rows = [
        dict(group=f"d|{band}", band=band, year=year, value=i * 0.125 + (year % 3) / 3)
        for i, band in enumerate(BANDS)
        for year in range(2016, 2026)
    ]
    rows += [dict(group="a", year=y, value=3) for y in range(2016, 2026)]
    panels = make_figure(
        "E3",
        "Rate panels",
        "Approvals per well",
        "rate",
        [(f"d|{band}", "Approvals per well") for band in BANDS],
        "Note.",
    )
    panels.update(role="appendix", layout="4x1_shared_x", panel_by="depth_band")
    del panels["interactive"]
    if hover:
        panels["hover"] = True
    figures = [
        make_figure("1A", "Count", "Count per year", "count", [("a", "A")], "Note"),
        panels,
    ]
    write_figures(
        tmp_path, figures, with_trends(rows).to_dict("records"), xlabel="Calendar year"
    )
    return _svg(tmp_path, "figure-e3.svg")


def test_appendix_hover_titles_every_marker_with_its_values(tmp_path):
    root = _appendix(tmp_path, hover=True)
    markers = [c for c in root.iter(f"{{{NS['s']}}}circle") if c.get("data-year")]
    assert len(markers) == 40
    titles = {(m.get("data-year"), m.find("s:title", NS).text) for m in markers}
    # 2018 in the deepest band: 3 * 0.125 + (2018 % 3) / 3 = 0.375 + 0.667 = 1.042.
    assert (
        "2018",
        "Approvals per well (1,500 m and deeper), 2018. "
        "Annual value 1.042. Five year mean unavailable.",
    ) in titles
    # 2020 in the shallowest band: mean of 2016 to 2020 = (0+1/3+2/3+0+1/3)/5 = 0.267.
    assert any(
        t.startswith("Approvals per well (Under 100 m), 2020. Annual value 0.333.")
        and t.endswith("Five year mean 0.267.")
        for _, t in titles
    )


def test_appendix_without_hover_has_no_marker_titles(tmp_path):
    root = _appendix(tmp_path, hover=False)
    assert not [c for c in root.iter(f"{{{NS['s']}}}circle") if c.get("data-year")]
    assert len(root.findall(".//s:title", NS)) == 1
