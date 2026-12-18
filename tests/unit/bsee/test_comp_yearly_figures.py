"""Check the COMP overlay set, appendix selection and offline figure readback."""

import csv
import importlib.util
import json
import re
import subprocess
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

EXAMPLE = Path(__file__).resolve().parents[3] / "examples/bsee/completions_by_depth"
BANDS = ("Under 100 m", "100 to 500 m", "500 to 1,500 m", "1,500 m and deeper")
# r5.8 (owner save 4 Dec 19:14Z): a depth figure with more than four line types
# becomes a yearly figure and a 5 year mean figure; the stacked bars follow them.
INVENTORY = {
    "1A": ("initial", "other"),
    "1B": ("initial",),
    "1C": ("initial",),
    "1D": ("other",),
    "1E": ("other",),
    "1F": ("initial", "other"),
    "2A": ("recompletion",),
    "2B": ("recompletion",),
    "2C": ("recompletion",),
    "2D": ("recompletion",),
    "3A": ("exploratory_share", "development_share"),
    "3B": ("exploratory_share",),
    "3C": ("development_share",),
    "3D": ("exploratory_with_initial", "exploratory_without_initial"),
    "3E": ("development_with_initial", "development_without_initial"),
    "3F": ("exploratory_share", "development_share"),
    "E3": ("approvals_per_well",),
    "E4": ("modify_perforations", "reperforation"),
    "E5": ("completion_approvals",),
    "E6": ("modify_perforations", "reperforation"),
}
BAR_FIGURES = {"1F", "2D", "3D", "3E", "E5", "E6"}
YEARLY_ONLY = {"1B", "1D", "2B", "3B", "3C"}
MEANS_ONLY = {"1C", "1E", "2C", "3F"}
SPLIT_LEGEND = [
    "Initial completion, yearly",
    "Initial completion, 5 year trailing mean",
    "Other completion work, yearly",
    "Other completion work, 5 year trailing mean",
]


@pytest.fixture
def charts(monkeypatch):
    monkeypatch.syspath_prepend(
        str(EXAMPLE.parents[2] / "packages/worldenergydata-bsee/src")
    )
    spec = importlib.util.spec_from_file_location(
        "comp_charts", EXAMPLE / "comp_charts.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_round_trip_from_one_csv(charts, tmp_path):
    metrics = dict.fromkeys(
        metric for metrics in INVENTORY.values() for metric in metrics
    )
    with (tmp_path / "annual_trends.csv").open(
        "w", newline="", encoding="utf-8"
    ) as stream:
        writer = csv.writer(stream)
        writer.writerow(
            (
                "group",
                "metric",
                "band",
                "year",
                "partial",
                "value",
                "moving_average",
                "availability",
                "denominator",
            )
        )
        for metric in metrics:
            for band in ("All water depths", *BANDS):
                for year in range(2016, 2027):
                    value = "" if year == 2021 else (79 if metric == "initial" else 12)
                    mean = value if year == 2020 else ""
                    writer.writerow(
                        (
                            metric + "|" + band,
                            metric,
                            band,
                            year,
                            int(year == 2026),
                            value,
                            mean,
                            (
                                "unavailable"
                                if year == 2021 and metric.endswith("_share")
                                else "verified"
                            ),
                            0 if year == 2021 and metric.endswith("_share") else "",
                        )
                    )
    charts.write_figures(tmp_path)
    manifest = json.loads((tmp_path / "figures.json").read_bytes())
    assert [f["figure_number"] for f in manifest] == list(INVENTORY)
    for fig in manifest:
        number = fig["figure_number"]
        metrics = INVENTORY[number]
        svg = (tmp_path / fig["svg"]).read_text(encoding="utf-8")
        root = ET.fromstring(svg)
        assert {group.split("|")[0] for group in fig["groups"]} == set(metrics)
        assert "windows" not in fig  # COMP pairs classes observed over the same window.
        if number in ("E3", "E4"):
            assert fig["role"] == "appendix"
            assert len(root.findall(".//{*}g[@class='panel']")) == 4
            continue
        assert fig["layout"] == "overlay" and fig["role"] == "main"
        html = (tmp_path / fig["interactive"]).read_text(encoding="utf-8")
        assert svg.strip() in html
        assert "23 November 2026" in " ".join(root.itertext())
        assert fig["xlabel"] in html
        if number in BAR_FIGURES:
            kind = "grouped_bar" if number == "E6" else "stacked_bar"
            assert (fig["kind"], fig["trend"]) == (kind, "none")
            for control in ("pointerover", "click", 'id="year"'):
                assert control in html
            for g in root.findall(".//{*}g[@data-series]"):
                rects = {int(r.get("data-year")): r for r in g.findall("{*}rect")}
                # The 2021 gap draws no bar; partial 2026 is hollow.
                assert sorted(rects) == [y for y in range(2016, 2027) if y != 2021]
                assert rects[2026].get("fill") == "white"
                assert rects[2025].get("fill") != "white"
            assert any(cell.startswith("2021 ") for cell in fig["blank_cells"])
            continue
        for control in ("pointerover", "click", "aria-pressed", 'id="year"'):
            assert control in html
        if number in MEANS_ONLY:
            assert root.findall(".//{*}path[@class='annual']") == []
            trend = root.findall(".//{*}path[@class='trend']")
            assert len(trend) == len(fig["groups"]) == (8 if number == "3F" else 4)
            if number != "3F":
                assert [
                    g.get("data-label") for g in root.findall(".//{*}g[@data-series]")
                ] == list(BANDS)
            continue
        data = json.loads(html.split("const series = ", 1)[1].split(";", 1)[0])
        groups = root.findall(".//{*}g[@data-series]")
        if number == "1A":
            # Owner note 1: four legend entries, one per line type, each its own group.
            legends = root.findall(".//{*}g[@data-legend]")
            assert [lg.findtext("{*}text") for lg in legends] == SPLIT_LEGEND
            groups = sorted(groups, key=lambda g: int(g.get("data-series")))
            assert [g.get("data-label") for g in groups] == SPLIT_LEGEND
            assert len(data) == 4
            for index, g in enumerate(groups):
                dashed = index >= 2  # other completion work is dashed
                for line in g.findall("{*}path"):
                    assert bool(line.get("stroke-dasharray")) == dashed
                kinds = [p.get("class") for p in g.findall("{*}path")]
                assert kinds == (["annual"] if index % 2 == 0 else ["trend"])
                if index % 2:
                    assert [c.get("data-year") for c in g.findall("{*}circle")] == [
                        "2020"
                    ]
                    assert data[index][4][5] == ("79" if index == 1 else "12")
                    assert data[index][3][5] == "No complete five year window"
                    continue
                dots = g.findall("{*}circle")
                assert len(dots) == 10 and dots[-1].get("fill") == "white"
            continue
        if fig["series_by"] == "depth_band":
            assert [g.get("data-label") for g in groups] == list(BANDS)
        for index, g in enumerate(groups):
            dots = g.findall("{*}circle")
            assert len(dots) == 10 and all(dot.get("r") == "5" for dot in dots)
            assert dots[-1].get("fill") == "white"
            assert data[index][-1][2:4] == [None, True]
            assert data[index][5][1:3] == [None, None]
            if number.startswith("3"):
                assert data[index][5][5] == "No wells first drilled"
                assert "zero denominator" in fig["coverage_note"]
                assert "Source records are unavailable" not in fig["coverage_note"]
            path = g.find("{*}path[@class='annual']")
            assert path.get("d").count("M") == 2
            if number in YEARLY_ONLY:
                assert g.find("{*}path[@class='trend']") is None
    first = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    charts.write_figures(tmp_path)
    assert first == {p.name: p.read_bytes() for p in tmp_path.iterdir()}


def test_scale_notes_give_every_peer_maximum_per_the_chart_standard():
    figures = json.loads((EXAMPLE / "output/yearly/figures.json").read_bytes())
    by_measure = {}
    for fig in figures:
        by_measure.setdefault(fig["measure"], []).append(fig)
    # Only the permit measure mixes maxima; one-scale groups carry no note.
    assert len(by_measure["approvals_per_year"]) == 13
    for measure, members in by_measure.items():
        if len({f["y_scale"]["max"] for f in members}) == 1:
            assert all("scale_note" not in f for f in members), measure
            continue
        for fig in members:
            peers = ", ".join(
                f"{peer['y_scale']['max']:g} in Figure {peer['figure_number']}"
                for peer in members
                if peer is not fig
            )
            note = f"Y maximum {fig['y_scale']['max']:g}, against {peers}."
            assert fig["scale_note"] == note
            assert fig["caption"].endswith(note)


def test_retained_manifest_uses_chart_standard_maxima():
    figures = json.loads((EXAMPLE / "output/yearly/figures.json").read_bytes())
    # Independent desk-gate tops for the pinned COMP observations, in article order.
    # 1B keeps its own 500 top at the owner's request (N3); bars scale on totals.
    # r5.8 tops by hand: 1C own axis, peak mean 301.6 -> 4 x 100 = 400; 1D peak
    # 125 -> 3 x 50 = 150; 1E peak mean 104.6 -> 150; 2C peak mean 615.2 -> 800.
    assert {f["figure_number"]: f["y_scale"]["max"] for f in figures} == {
        "1A": 800,
        "1B": 500,
        "1C": 400,
        "1D": 150,
        "1E": 150,
        "1F": 800,
        "2A": 800,
        "2B": 800,
        "2C": 800,
        "2D": 800,
        "3A": 100,
        "3B": 100,
        "3C": 100,
        "3D": 300,
        "3E": 300,
        "3F": 100,
        "E3": 0.5,
        "E4": 80,
        "E5": 800,
        "E6": 100,
    }


YEARLY = EXAMPLE / "output/yearly"
ALL = "All water depths"
# Independent raw permit counts (test_comp_annual_series.MEASURED): initial,
# other and recompletion approvals in 2006, 2025 and partial 2026.
RAW = {2006: (547, 110, 576), 2025: (309, 22, 145), 2026: (209, 20, 145)}


def _manifest():
    return {
        f["figure_number"]: f
        for f in json.loads((YEARLY / "figures.json").read_bytes())
    }


def _counts():
    with (YEARLY / "annual_trends.csv").open(newline="", encoding="utf-8") as stream:
        return {
            (r["metric"], r["band"], int(r["year"])): r for r in csv.DictReader(stream)
        }


def _events(rows, metric, band, year):
    return int(rows[metric, band, year]["events"])


def _drawn(number):
    """Bar heights read back from the SVG geometry and the visible y ticks."""
    root = ET.parse(YEARLY / _manifest()[number]["svg"]).getroot()
    ticks = {
        float(t.text.replace(",", "")): float(t.get("y")) - 5
        for t in root.findall("{*}text[@text-anchor='end']")
        if (t.text or "").replace(",", "").replace(".", "").isdigit()
    }
    zero, top = ticks[0], ticks[max(ticks)]
    bars = {}
    for group in root.findall(".//{*}g[@data-series]"):
        for rect in group.findall("{*}rect"):
            value = float(rect.get("height")) * max(ticks) / (zero - top)
            assert value == pytest.approx(round(value), abs=0.05)
            year = int(rect.get("data-year"))
            bars.setdefault(year, []).append((group.get("data-label"), round(value)))
    return bars


def test_manifest_lists_twenty_figures_in_article_order():
    assert list(_manifest()) == [
        "1A", "1B", "1C", "1D", "1E", "1F", "2A", "2B", "2C", "2D", "3A", "3B",
        "3C", "3D", "3E", "3F", "E3", "E4", "E5", "E6",
    ]  # fmt: skip


def test_1f_bars_add_initial_and_other_approvals():
    rows, bars = _counts(), _drawn("1F")
    assert sorted(bars) == list(range(2005, 2027))
    for year, segments in bars.items():
        assert segments == [
            ("Initial completion", _events(rows, "initial", ALL, year)),
            ("Other completion work", _events(rows, "other", ALL, year)),
        ]
    for year, (initial, other, _) in RAW.items():
        assert sum(value for _, value in bars[year]) == initial + other


def test_2d_bars_add_to_the_all_depth_recompletion_count():
    rows, bars = _counts(), _drawn("2D")
    for year, segments in bars.items():
        assert segments == [(b, _events(rows, "recompletion", b, year)) for b in BANDS]
        assert sum(v for _, v in segments) == _events(rows, "recompletion", ALL, year)
    for year, (*_, recompletion) in RAW.items():
        assert sum(value for _, value in bars[year]) == recompletion


@pytest.mark.parametrize(
    "number,cohort", [("3D", "exploratory"), ("3E", "development")]
)
def test_drilled_bars_split_the_wells_first_drilled(number, cohort):
    rows, bars = _counts(), _drawn(number)
    for year, ((_, approved), (_, other)) in bars.items():
        share = rows[f"{cohort}_share", ALL, year]
        assert approved == int(share["events"])
        assert approved + other == int(share["denominator"])
        if share["value"]:
            assert 100 * approved / (approved + other) == pytest.approx(
                float(share["value"]), rel=1e-12
            )


def test_e5_segments_are_the_standing_well_rate_numerators():
    rows, bars, totals = _counts(), _drawn("E5"), _drawn("1F")
    for year, segments in bars.items():
        assert [label for label, _ in segments] == list(BANDS)
        for band, value in segments:
            assert value == _events(rows, "approvals_per_well", band, year)
            assert value == sum(
                _events(rows, k, band, year) for k in ("initial", "other")
            )
        # No approval lacks a depth band, so the band sum is the all-depth total.
        assert sum(v for _, v in segments) == sum(v for _, v in totals[year])


def test_e6_bars_count_each_flag_and_draw_no_total():
    rows, bars = _counts(), _drawn("E6")
    for year, segments in bars.items():
        assert segments == [
            (label, sum(_events(rows, metric, b, year) for b in BANDS))
            for metric, label in (
                ("modify_perforations", "Modify Perforations"),
                ("reperforation", "Reperforation"),
            )
        ]
    figure = _manifest()["E6"]
    assert "do not add" in figure["caption"]
    page = (YEARLY / figure["interactive"]).read_text(encoding="utf-8")
    assert "Bar total" not in page


def test_bars_stay_inside_the_plot_and_mark_the_partial_year():
    for number in sorted(BAR_FIGURES):
        figure = _manifest()[number]
        root = ET.parse(YEARLY / figure["svg"]).getroot()
        bottom = max(
            float(t.get("y")) - 5
            for t in root.findall("{*}text[@text-anchor='end']")
            if t.text == "0"
        )
        for rect in root.findall(".//{*}g[@data-series]/{*}rect"):
            x, y, w, h = (float(rect.get(k)) for k in ("x", "y", "width", "height"))
            assert 68 <= x and x + w <= 764 and y + h <= bottom + 0.01, number
            assert (rect.get("fill") == "white") == (rect.get("data-year") == "2026")
        assert (
            "Hollow bars show partial 2026 through 23 November 2026."
            in figure["caption"]
        )


def test_1b_axis_stops_at_500():
    figure = _manifest()["1B"]
    assert figure["y_scale"] == {"max": 500, "step": 100, "shared": "panels"}
    assert figure["own_scale"] is True


@pytest.mark.parametrize(
    "yearly,means,metric",
    [("1B", "1C", "initial"), ("1D", "1E", "other"), ("2B", "2C", "recompletion")],
)
def test_depth_pairs_split_yearly_values_from_their_means(yearly, means, metric):
    """Owner notes 2, 3 and 5: one figure of yearly values, one of 5 year means."""
    figures, rows = _manifest(), _counts()
    for number, kind, other in (
        (yearly, "annual", "trend"),
        (means, "trend", "annual"),
    ):
        fig = figures[number]
        assert fig["groups"] == [f"{metric}|{band}" for band in BANDS]
        root = ET.parse(YEARLY / fig["svg"]).getroot()
        assert root.findall(f".//{{*}}path[@class='{other}']") == []
        assert len(root.findall(f".//{{*}}path[@class='{kind}']")) == 4
        # Every hover reading matches the CSV cell of its band and year.
        field = "value" if kind == "annual" else "moving_average"
        for g in root.findall(".//{*}g[@data-series]"):
            band = g.get("data-label")
            for c in g.findall("{*}circle"):
                cell = rows[metric, band, int(c.get("data-year"))][field]
                text = c.findtext("{*}title")
                shown = re.search(r"(?:Annual value|Five year mean) ([0-9,.]+)\.", text)
                assert float(shown.group(1).replace(",", "")) == pytest.approx(
                    float(cell)
                )
    assert f"Figure {means}" in figures[yearly]["caption"]
    assert f"Figure {yearly}" in figures[means]["caption"]


def test_3b_and_3c_draw_annual_values_and_3f_carries_the_means():
    figures = _manifest()
    for number in ("3B", "3C"):
        root = ET.parse(YEARLY / figures[number]["svg"]).getroot()
        assert root.findall(".//{*}path[@class='trend']") == []
        assert len(root.findall(".//{*}path[@class='annual']")) == 4
        assert "Figure 3F" in figures[number]["caption"]
    means = figures["3F"]
    assert means["groups"] == [
        f"{cohort}_share|{band}"
        for cohort in ("exploratory", "development")
        for band in BANDS
    ]
    root = ET.parse(YEARLY / means["svg"]).getroot()
    assert root.findall(".//{*}path[@class='annual']") == []
    trends = root.findall(".//{*}path[@class='trend']")
    assert len(trends) == 8
    assert [bool(t.get("stroke-dasharray")) for t in trends] == [False] * 4 + [True] * 4


def test_3a_title_names_the_percentage():
    assert _manifest()["3A"]["title"].startswith(
        "Percentage of drilled wells with an initial completion approval"
    )


def test_3f_uses_four_categorical_colours_and_four_distinct_dashes():
    from worldenergydata.bsee.series import BAND_COLORS
    from worldenergydata.bsee.series.charts import MEASURE_COLORS

    root = ET.parse(YEARLY / _manifest()["3F"]["svg"]).getroot()
    trends = root.findall(".//{*}path[@class='trend']")
    keys = root.findall(".//{*}g[@data-legend]/{*}line")
    for lines in (trends, keys):
        strokes = [line.get("stroke") for line in lines]
        dashes = [line.get("stroke-dasharray") for line in lines]
        assert strokes == [*MEASURE_COLORS[:4], *MEASURE_COLORS[:4]]
        # The house categorical palette, not the depth-band blue ramp (the two
        # share one blue, so compare the ordered four).
        assert len(set(strokes[:4])) == 4
        assert strokes[:4] != [BAND_COLORS[band] for band in BANDS]
        assert dashes[:4] == [None] * 4
        assert None not in dashes[4:] and len(set(dashes[4:])) == 4
        assert len(set(zip(strokes, dashes))) == 8


def test_3f_legend_toggles_each_of_the_eight_series():
    page = (YEARLY / _manifest()["3F"]["interactive"]).read_text(encoding="utf-8")
    svg = ET.fromstring(re.search(r'<div class="plot">(.*?)</div>', page, re.S)[1])
    legends = svg.findall(".//{*}g[@data-legend]")
    groups = svg.findall(".//{*}g[@data-series]")
    assert len(legends) == len(groups) == 8
    labels = [g.get("data-label") for g in groups]
    assert [lg.findtext("{*}text") for lg in legends] == labels
    (script,) = re.findall(r"<script>(.*?)</script>", page, re.S)
    # Run the page's own script on a stand-in DOM, then click each legend entry
    # twice and record which series it hid and showed.
    dom = """
    const make = () => ({attrs: {}, handlers: {}, style: {},
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k]; },
      addEventListener(t, f) { this.handlers[t] = f; }});
    const LABELS = %s;
    const fakeGroups = LABELS.map(label => Object.assign(make(), {dataset: {label}}));
    const fakeLegends = LABELS.map(make);
    const selectElement = Object.assign(make(), {selectedIndex: 0,
      selectedOptions: [{textContent: '2005'}]});
    const svgElement = Object.assign(make(), {querySelectorAll(selector) {
      return selector === '[data-series]' ? fakeGroups
        : selector === '[data-legend]' ? fakeLegends : []; }});
    const table = {replaceChildren() {}, insertRow() { return {append() {},
      insertCell() { return {}; }}; }};
    const elements = {'#year': selectElement, 'svg': svgElement, '#readout': table,
      '#caption': {}};
    const document = {querySelector: s => elements[s], createElement: () => ({})};
    """ % json.dumps(
        labels
    )
    probe = """
    const log = [];
    for (const [i, legend] of fakeLegends.entries()) {
      legend.handlers.click();
      log.push([i, fakeGroups.map(g => g.style.display === 'none'), legend.attrs['aria-pressed']]);
      legend.handlers.click();
      log.push([i, fakeGroups.map(g => g.style.display === 'none'), legend.attrs['aria-pressed']]);
    }
    console.log(JSON.stringify({log, roles: fakeLegends.map(l => l.attrs.role)}));
    """
    result = subprocess.run(
        ["node", "-"],
        input=dom + script + probe,
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(result.stdout)
    assert out["roles"] == ["button"] * 8
    for step, (index, hidden, pressed) in enumerate(out["log"]):
        off = step % 2 == 0
        assert hidden == [off and j == index for j in range(8)]
        assert pressed == ("false" if off else "true")


def test_3f_caption_says_series_can_be_switched_off():
    assert "switch" in _manifest()["3F"]["caption"].lower()
    assert "interactive chart" in _manifest()["3F"]["caption"]


def test_3c_caption_never_mentions_means():
    figure = _manifest()["3C"]
    assert "mean" not in figure["caption"].lower()
    root = ET.parse(YEARLY / figure["svg"]).getroot()
    assert "mean" not in " ".join(root.itertext()).lower()


def test_3f_axis_ends_at_2025():
    figure = _manifest()["3F"]
    root = ET.parse(YEARLY / figure["svg"]).getroot()
    labels = [t.text for t in root.findall("{*}text")]
    years = [t for t in labels if t and t.isdigit() and len(t) == 4]
    assert years == ["2005", "2010", "2015", "2020", "2025"]
    assert "partial" not in labels
    page = (YEARLY / figure["interactive"]).read_text(encoding="utf-8")
    assert 'value="2026"' not in page


def test_3f_counts_the_means_left_out_by_blank_years():
    """Count, from the annual table, each 2009 to 2025 window with a blank year."""
    figure = _manifest()["3F"]
    rows = _counts()
    left_out = 0
    for group in figure["groups"]:
        metric, band = group.split("|")
        for year in range(2009, 2026):
            window = [rows[metric, band, y]["value"] for y in range(year - 4, year + 1)]
            left_out += "" in window
            # Every mean the table carries has five values behind it, and no other.
            assert (rows[metric, band, year]["moving_average"] == "") == ("" in window)
    assert figure["means_left_out"] == left_out
    assert (
        f"{left_out} five year means are left out because a year in their window "
        "is blank."
    ) in figure["caption"]
    assert "annual values blank" not in figure["caption"]


@pytest.mark.parametrize("number", ["E3", "E4"])
def test_appendix_markers_carry_their_csv_values_on_hover(number):
    """Owner general note: every chart interactive, the appendix panels included."""
    fig, rows = _manifest()[number], _counts()
    assert fig.get("hover") is True
    root = ET.parse(YEARLY / fig["svg"]).getroot()
    markers = [
        c for c in root.iter("{http://www.w3.org/2000/svg}circle") if c.get("data-year")
    ]
    # Each (legend label, band) pair names exactly one plotted group.
    keys = {(lab, g.split("|")[1]): g for lab, g in zip(fig["labels"], fig["groups"])}
    assert len(keys) == len(fig["groups"])
    expected = sum(
        1
        for key in fig["groups"]
        for (metric, band, _), row in rows.items()
        if f"{metric}|{band}" == key and row["value"] != ""
    )
    assert len(markers) == expected > 0
    for m in markers:
        text = m.findtext("{*}title")
        name_band, _ = text.split("), ", 1)
        name, band = name_band.rsplit(" (", 1)
        key = keys[name, band]
        cell = rows[(*key.split("|"), int(m.get("data-year")))]
        shown = float(
            re.search(r"Annual value ([0-9,.]+)\.", text).group(1).replace(",", "")
        )
        # Three decimals: within half a unit of the third place (0.3325 shows 0.333).
        assert abs(shown - float(cell["value"])) <= 5e-4 + 1e-12
