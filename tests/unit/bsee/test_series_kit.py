"""Series-kit rules checked with independent annual values and rendered artifacts."""

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd
import pytest

from worldenergydata.bsee.series import BAND_COLORS, BANDS, depth_band, with_trends
from worldenergydata.bsee.series.charts import (
    assign_scales,
    interactive,
    make_figure,
    render,
    scale,
    write_figures,
)


def test_calendar_windows_count_zero_and_recover_after_a_gap():
    # 2018 has no row. The first full window after it is 2019 through 2023.
    annual = {
        2011: 0,
        2012: 2,
        2013: 4,
        2014: 6,
        2015: 8,
        2016: None,
        2017: 10,
        2019: 10,
        2020: 8,
        2021: 6,
        2022: 4,
        2023: 2,
        2024: 80,
    }
    rows = [
        dict(group="rate", year=y, value=v, partial=int(y == 2024))
        for y, v in reversed(annual.items())
    ]
    rows += [dict(group="other", year=y, value=5, partial=0) for y in range(2011, 2016)]
    result = with_trends(rows).set_index(["group", "year"])
    means = result.loc["rate", "moving_average"]
    assert means.dropna().to_dict() == {2015: 4, 2023: 6}
    assert result.loc[("other", 2015), "moving_average"] == 5
    assert pd.isna(result.loc[("rate", 2016), "value"])
    assert result.loc[("rate", 2024), "value"] == 80


def test_missing_value_suppresses_exactly_its_five_windows():
    values = [1, 1, 1, 1, 1, None, 2, 2, 2, 2, 2]
    result = with_trends(
        [dict(group="count", year=2000 + i, value=v) for i, v in enumerate(values)]
    )
    assert result.set_index("year").moving_average.dropna().to_dict() == {
        2004: 1,
        2010: 2,
    }


def test_depth_band_uses_inclusive_lower_bound_and_series_palette():
    bands = ("Under 100 m", "100 to 500 m", "500 to 1,500 m", "1,500 m and deeper")
    assert tuple(BANDS) == bands
    assert [BAND_COLORS[b] for b in bands] == [
        "#6588a6",
        "#427298",
        "#245476",
        "#102e46",
    ]
    depths = [0, 99.999, 100, 499.999, 500, 1499.999, 1500, 4000]
    assert [depth_band(d) for d in depths] == [b for b in bands for _ in range(2)]


@pytest.fixture
def completion_figure(tmp_path):
    group = "count|All water depths"
    # The source marks 2017 unavailable and supplies no row at all for 2023.
    rows = [dict(group=group, year=2017, value=50, availability="unavailable")]
    rows += [
        dict(group=group, year=year, value=value)
        for year, value in enumerate([0, 1, 2, 3, 4], 2018)
    ]
    rows.append(dict(group=group, year=2024, value=15, partial=0))
    annual = with_trends(rows, partial_year="2024")
    figure = make_figure(
        "1A",
        "Well completions",
        "Count (completions per year)",
        "count",
        [(group, "Completions")],
        "The 2024 data end on 30 September.",
    )
    write_figures(
        tmp_path,
        [figure],
        annual.to_dict("records"),
        xlabel="Completion year",
        partial_label="partial through September",
        previous=("Permitting and drilling", "../drilling.html"),
        next_part=("Production", "../production.html"),
    )
    return tmp_path


def test_interactive_values_and_gaps_match_svg(completion_figure):
    svg = (completion_figure / "figure-1a.svg").read_text(encoding="utf-8")
    page = (completion_figure / "figure-1a.html").read_text(encoding="utf-8")
    assert svg.strip() in page
    assert "Completion year" in svg and "Completion year<select" in page
    assert "30 September" in svg
    assert "partial through September" in svg and "partial through September" in page
    with (completion_figure / "annual_trends.csv").open(
        encoding="utf-8", newline=""
    ) as f:
        table = {int(row["year"]): row for row in csv.DictReader(f)}
    assert table[2017]["value"] == table[2017]["moving_average"] == ""
    assert table[2024]["partial"] == "1" and table[2024]["moving_average"] == ""
    assert 'href="../drilling.html"' in page and "Permitting and drilling" in page
    assert 'href="../production.html"' in page and "Production" in page
    (series,) = json.loads(re.search(r"^const series = (.+);$", page, re.M).group(1))
    assert [row[0] for row in series] == list(range(2017, 2025))
    assert [row[1] for row in series] == [None, 0, 1, 2, 3, 4, None, 15]
    assert [row[2] for row in series] == [None, None, None, None, None, 2, None, None]
    assert series[0][4] == series[-2][4] == "unavailable"
    assert [row[0] for row in series if row[3]] == [2024]
    root = ET.fromstring(svg)
    dots = {int(dot.get("data-year")): dot for dot in root.findall(".//{*}circle")}
    # The single legend row leaves a 275 px plot from y=420 to y=145.
    assert set(dots) == {2018, 2019, 2020, 2021, 2022, 2024}
    ticks = root.findall("{*}text[@text-anchor='end']")
    assert [t.text for t in ticks] == [
        "0",
        "5",
        "10",
        "15",
        "partial through September",
    ]
    for year, expected_y in {
        2018: 420,
        2019: 401.67,
        2020: 383.33,
        2021: 365,
        2022: 346.67,
        2024: 145,
    }.items():
        dot = dots[year]
        assert float(dot.get("cy")) == pytest.approx(expected_y, abs=0.005)
        _, value, mean, partial, *_ = series[year - 2017]
        title = dot.findtext("{*}title")
        assert f"Annual value {value:g}." in title
        expected = "unavailable" if mean is None else f"{mean:g}"
        assert f"Five year mean {expected}." in title
        assert (dot.get("fill") == "white") == partial
    assert root.find(".//{*}path[@class='annual']").get("d").count("M") == 2


@pytest.fixture
def appendix_data():
    figure = make_figure(
        "E", "Rates by depth", "Share (%)", "share", [(b, "Rate") for b in BANDS], ""
    )
    figure.update(role="appendix", layout="4x1_shared_x", panel_by="depth_band")
    del figure["interactive"]
    rows = [
        dict(
            group=band,
            band=band,
            year=year,
            value=value,
            moving_average=None,
            partial=int(year == 2026),
        )
        for band in BANDS
        for year, value in [(2025, 2.3456), (2026, 79)]
    ]
    return figure, rows


def test_appendix_honors_partial_cutoff(tmp_path, appendix_data):
    fig, rows = appendix_data
    cutoff = "partial through 23 November"
    write_figures(
        tmp_path,
        [fig],
        rows,
        xlabel="Approval year",
        partial_label=cutoff,
    )
    svg = ET.parse(tmp_path / fig["svg"])
    panels = svg.findall(".//{*}g[@class='panel']")
    assert panels[-1].find(f"{{*}}text[.='{cutoff}']") is not None
    assert panels[0].findall("{*}circle")[-1].get("fill") == "white"


def test_appendix_honors_coordinate_precision(tmp_path, appendix_data):
    fig, rows = appendix_data
    write_figures(tmp_path, [fig], rows, xlabel="Approval year", coordinate_decimals=4)
    svg = ET.parse(tmp_path / fig["svg"])
    panels = svg.findall(".//{*}g[@class='panel']")
    # First panel ranges from y=174 to 296 on the 0..80 axis.
    first_y = f"{296 - 122 * 2.3456 / 80:.4f}"
    assert panels[0].find("{*}circle").get("cy") == first_y
    assert f"M82.0000,{first_y} " in panels[0].find("{*}path").get("d")


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"coordinate_decimals": -1}, "coordinate_decimals"),
        ({"dashed_groups": [BANDS[0]]}, "dashed_groups"),
        ({"previous": ("Permits", "../permits/")}, "part link"),
        ({"next_part": ("Production", "../production/")}, "part link"),
    ],
)
def test_appendix_rejects_unsupported_options(
    tmp_path, appendix_data, options, message
):
    fig, rows = appendix_data
    with pytest.raises(ValueError, match=message):
        write_figures(tmp_path, [fig], rows, xlabel="Approval year", **options)


def test_appendix_rejects_window_definitions(tmp_path, appendix_data):
    fig, rows = appendix_data
    fig["windows"] = {
        "solid": {"label": "Observed", "definition": "through 2026"},
        "dashed": {"label": "Mature", "definition": "through 2025"},
    }
    with pytest.raises(ValueError, match="windows"):
        write_figures(tmp_path, [fig], rows, xlabel="Approval year")


@pytest.mark.parametrize("band", [None, "", "shallow", 42])
def test_appendix_rejects_invalid_band_on_any_row(tmp_path, appendix_data, band):
    fig, rows = appendix_data
    if band is None:
        del rows[1]["band"]
    else:
        rows[1]["band"] = band
    with pytest.raises(ValueError, match="depth band"):
        write_figures(tmp_path, [fig], rows, xlabel="Approval year")


def test_appendix_requires_four_bands(tmp_path, appendix_data):
    fig, rows = appendix_data
    fig["groups"].pop()
    fig["labels"].pop()
    with pytest.raises(ValueError, match="four.*bands"):
        write_figures(tmp_path, [fig], rows, xlabel="Approval year")


def test_appendix_requires_a_label_for_every_group(tmp_path, appendix_data):
    fig, rows = appendix_data
    fig["groups"].append("unlabelled")
    rows.append(dict(rows[0], group="unlabelled", band="wrong"))
    with pytest.raises(ValueError, match="label"):
        write_figures(tmp_path, [fig], rows, xlabel="Approval year")


def test_appendix_rejects_duplicate_band_and_label(tmp_path, appendix_data):
    fig, rows = appendix_data
    fig["groups"].append("duplicate")
    fig["labels"].append("Rate")
    rows.extend(dict(row, group="duplicate") for row in rows[:2])
    with pytest.raises(ValueError, match="Duplicate.*band.*label"):
        write_figures(tmp_path, [fig], rows, xlabel="Approval year")


def test_generated_appendix_passes_strict_checker(tmp_path, appendix_data):
    fig, rows = appendix_data
    write_figures(tmp_path, [fig], rows, xlabel="Approval year")
    result = _run_overlay_checker(tmp_path / "figures.json")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "(1 figures)" in result.stdout
    # Negative control: the gate must read the generated panel geometry.
    svg_path = tmp_path / fig["svg"]
    svg = ET.parse(svg_path)
    svg.find(".//{*}g[@class='panel']/{*}text[@text-anchor='end']").text = "99"
    svg.write(svg_path, encoding="utf-8")
    rejected = _run_overlay_checker(tmp_path / "figures.json")
    assert rejected.returncode == 1, rejected.stdout + rejected.stderr


def _run_overlay_checker(manifest):
    checker = os.environ.get("BSEE_CHART_CHECKER")
    source = None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if not checker:
        fleet = next(
            (
                parent / "fleet-ops"
                for parent in Path(__file__).resolve().parents
                if (parent / "fleet-ops" / ".git").exists()
            ),
            None,
        )
        if fleet is None:
            pytest.skip("Set BSEE_CHART_CHECKER to the merged fleet-ops chart checker")
        ref = "origin/intake/ledger:intake/well-series/check_chart_standard.py"
        source = subprocess.check_output(
            ["git", "-C", str(fleet), "show", ref],
            encoding="utf-8",
            creationflags=flags,
        )
        checker = "-"
    return subprocess.run(
        [sys.executable, "-I", checker, "--require-overlay", str(manifest)],
        input=source,
        capture_output=True,
        encoding="utf-8",
        creationflags=flags,
    )


def test_svg_passes_overlay_checker(paired_figures):
    manifest = paired_figures / "figures.json"
    assert len(json.loads(manifest.read_text(encoding="utf-8"))) == 2
    result = _run_overlay_checker(manifest)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "(2 figures)" in result.stdout


@pytest.mark.parametrize(
    ("annual", "mean"),
    [
        ([(2018, 2), (2019, 2), (2021, 2), (2022, 2)], 2),
        ([(2018, 2), (2019, 2), (2020, None), (2021, 2), (2022, 2)], 2),
        ([(2018, 0), (2019, 1), (2020, 2), (2021, 3), (2022, 4)], 3),
    ],
    ids=["omitted-year", "blank-value", "wrong-mean"],
)
def test_csv_replay_rejects_invalid_trailing_mean(tmp_path, annual, mean):
    # The last case has five observed years with true mean (0+1+2+3+4)/5 = 2.
    csv_path = tmp_path / "annual_trends.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("group", "year", "value", "moving_average"))
        writer.writerows(("events", y, v, mean if y == 2022 else "") for y, v in annual)
    figure = make_figure(
        "1",
        "Annual completions",
        "Completions per year",
        "completions",
        [("events", "Completions")],
        "Completion year.",
    )
    with pytest.raises(ValueError, match="moving_average.*events.*2022"):
        write_figures(tmp_path, [figure], xlabel="Completion year")


@pytest.mark.parametrize(
    ("peak", "top", "step"),
    [
        (21.69, 25, 5),
        (579, 600, 200),
        (6.92, 8, 2),
        (1.42, 1.5, 0.5),
        (7.69, 8, 2),
        (29, 30, 10),
        (0, 1, 0.2),
    ],
)
def test_smallest_covering_scale(peak, top, step):
    assert scale(peak) == (top, step)


@pytest.mark.parametrize(
    ("second", "shared", "second_top"),
    [(7.5, True, 25), (7.4999, False, 8)],
)
def test_pooling_uses_thirty_percent_of_rounded_top(second, shared, second_top):
    figs = [
        make_figure(key, key, "Share (%)", "share", [(key, key)], "")
        for key in ("A", "B")
    ]
    assign_scales(figs, {"A": 21.69, "B": second})
    assert [f["y_scale"]["max"] for f in figs] == [25, second_top]
    expected = "measure:share" if shared else "panels"
    assert [f["y_scale"]["shared"] for f in figs] == [expected, expected]


@pytest.fixture
def paired_figures(tmp_path):
    # The partial-year peak sets the pooled top to 25. The depth peak of 7.5
    # lands exactly on its sharing threshold. Only one annual cell is blank.
    groups = ["observed", "within", *BANDS]
    rows = [dict(group=g, year=y, value=7.5) for g in groups for y in range(2020, 2026)]
    for row in rows:
        if (row["group"], row["year"]) == ("within", 2021):
            row["value"] = None
        if (row["group"], row["year"]) == ("observed", 2025):
            row["value"] = 21.69
    annual = with_trends(rows, partial_year=2025)
    figures = [
        make_figure(
            "1A",
            "Event shares",
            "Share (%)",
            "share",
            [("observed", "Observed by file date"), ("within", "Within five years")],
            "The dashed line uses the shorter window",
            window_definitions={
                "observed": "through October 2025",
                "within": "through the fifth anniversary",
            },
        ),
        make_figure(
            "1B",
            "Shares by depth",
            "Share (%)",
            "share",
            [(b, b) for b in BANDS],
            "The 2025 record ends in October.",
            by_depth=True,
        ),
    ]
    write_figures(
        tmp_path,
        figures,
        annual.to_dict("records"),
        xlabel="Event year",
        partial_label="Partial through October",
    )
    return tmp_path


def test_paired_windows_match_rendered_styles_and_selected_blanks(paired_figures):
    first, depth = json.loads(
        (paired_figures / "figures.json").read_text(encoding="utf-8")
    )
    assert first["blank_cells"] == ["2021 Within five years"]
    assert depth["blank_cells"] == []
    assert "windows" not in depth
    assert first["windows"] == {
        "solid": {
            "label": "Observed by file date",
            "definition": "through October 2025",
        },
        "dashed": {
            "label": "Within five years",
            "definition": "through the fifth anniversary",
        },
    }
    for entry in (first, depth):
        assert entry["y_scale"] == {"max": 25, "step": 5, "shared": "measure:share"}
    svg = ET.parse(paired_figures / first["svg"])
    visible = " ".join(n.text or "" for n in svg.findall(".//{*}text"))
    for phrase in (
        "2021 Within five years",
        "through October 2025",
        "through the fifth anniversary",
    ):
        assert phrase in first["caption"] and phrase in visible
    groups = svg.findall(".//{*}g[@data-series]")
    assert [g.get("data-label") for g in groups] == [
        "Observed by file date",
        "Within five years",
    ]
    # Only the full record has five complete consecutive years for a trend.
    paths = [g.findall("{*}path") for g in groups]
    assert [len(p) for p in paths] == [2, 1]
    for group_paths, dashed in zip(paths, (False, True)):
        assert all(("stroke-dasharray" in p.attrib) == dashed for p in group_paths)
    assert first["caption"].startswith(
        "The dashed line uses the shorter window. Observed by file date (solid)"
    )


@pytest.mark.parametrize(("value", "blanks"), [(None, ["2022 Count"]), (0, [])])
def test_blank_declaration_follows_annual_value(tmp_path, value, blanks):
    rows = [
        dict(group="count", year=2022, value=value),
        dict(group="elsewhere", year=2022, value=None),
    ]
    figure = make_figure(
        "1", "Annual event count", "Events", "events", [("count", "Count")], ""
    )
    write_figures(
        tmp_path, [figure], with_trends(rows).to_dict("records"), xlabel="Event year"
    )
    (entry,) = json.loads((tmp_path / "figures.json").read_text(encoding="utf-8"))
    assert entry["blank_cells"] == blanks


def test_coordinate_precision_applies_only_to_geometry(tmp_path):
    # Chart height is 275 px above baseline 420; 1.010001 on a 0..3 scale
    # plots at 327.416575 px. Paths and circles must agree at the chosen precision.
    rows = [
        dict(group="g", year=2020, value=1.010001),
        dict(group="g", year=2021, value=2.9),
    ]
    fig = make_figure(
        "1", "Annual event share", "Share (%)", "share", [("g", "Share")], ""
    )
    write_figures(
        tmp_path,
        [fig],
        with_trends(rows).to_dict("records"),
        xlabel="Year",
        coordinate_decimals=1,
    )
    svg = ET.parse(tmp_path / "figure-1.svg")
    assert float(svg.find(".//{*}circle").get("cy")) == 327.4
    assert "327.4" in svg.find(".//{*}path[@class='annual']").get("d")
    html = (tmp_path / "figure-1.html").read_text(encoding="utf-8")
    assert (
        json.loads(re.search(r"^const series = (.+);$", html, re.M)[1])[0][0][1]
        == 1.010001
    )


def test_window_style_conflict_is_rejected(tmp_path):
    rows = [dict(group=g, year=2025, value=1) for g in ("a", "b")]
    fig = make_figure(
        "1",
        "Timing",
        "Count",
        "count",
        [("a", "Full record"), ("b", "First year")],
        "Observed in 2025.",
        window_definitions={"a": "through 2025", "b": "within one year"},
    )
    with pytest.raises(ValueError, match="Solid window"):
        write_figures(
            tmp_path,
            [fig],
            with_trends(rows).to_dict("records"),
            xlabel="Year",
            dashed_groups=["a"],
        )


def test_svg_bytes_ignore_subpixel_noise(tmp_path):
    fig = make_figure("1", "Annual counts", "Events", "count", [("g", "Count")], "")
    for name, value in (("a", 0.3), ("b", 0.1 + 0.2)):
        rows = [
            dict(group="g", year=2020, value=value),
            dict(group="g", year=2021, value=1),
        ]
        write_figures(
            tmp_path / name, [fig], with_trends(rows).to_dict("records"), xlabel="Year"
        )
    assert (tmp_path / "a/figure-1.svg").read_bytes() == (
        tmp_path / "b/figure-1.svg"
    ).read_bytes()
    with (tmp_path / "b/annual_trends.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        assert next(csv.DictReader(stream))["value"] == "0.30000000000000004"


@pytest.mark.parametrize(
    ("high", "peer", "maxima"),
    [("25.000000000000001", "1", [30, 1]), ("21.69", "7.4999999999999999", [25, 8])],
)
def test_csv_decimal_precision_at_scale_and_pool_boundaries(
    tmp_path, high, peer, maxima
):
    # Both strings round onto a decision boundary in binary64. The first case
    # needs the next covering top; the second peer falls below 30% of 25.
    (tmp_path / "annual_trends.csv").write_text(
        f"group,year,value,moving_average\na,2024,{high},\nb,2024,{peer},\n",
        encoding="utf-8",
    )
    figs = [
        make_figure(
            key, f"Share for cohort {key}", "Share (%)", "share", [(key, key)], ""
        )
        for key in ("a", "b")
    ]
    write_figures(tmp_path, figs, xlabel="Year")
    manifest = json.loads((tmp_path / "figures.json").read_text(encoding="utf-8"))
    assert [entry["y_scale"]["max"] for entry in manifest] == maxima
    assert all(entry["y_scale"]["shared"] == "panels" for entry in manifest)


@pytest.mark.parametrize(
    ("value", "display", "axis_top"),
    [
        (0.00005, "0.00005", "0.00005"),
        (0.5, "0.5", "0.5"),
        (12345.6, "12,345.6", "15,000"),
        (1234567, "1,234,567", "1,500,000"),
        (-0.0, "0", "1"),
    ],
)
def test_fixed_point_labels_and_readout(tmp_path, value, display, axis_top):
    rows = [dict(group="g", year=y, value=value) for y in range(2020, 2025)]
    fig = make_figure("1", "Annual event rate", "Events", "rate", [("g", "Rate")], "")
    write_figures(tmp_path, [fig], with_trends(rows).to_dict("records"), xlabel="Year")
    svg = ET.parse(tmp_path / "figure-1.svg")
    texts = svg.findall(".//{*}text") + svg.findall(".//{*}title")
    assert all(
        unicodedata.category(c) != "Pd" and c != "\N{MINUS SIGN}"
        for t in texts
        for chunk in t.itertext()
        for c in chunk
    )
    assert svg.findall(".//{*}text[@text-anchor='end']")[-1].text == axis_top
    assert svg.findtext(".//{*}circle[@data-year='2024']/{*}title") == (
        f"Rate, 2024. Annual value {display}. Five year mean {display}."
    )
    page = (tmp_path / "figure-1.html").read_text(encoding="utf-8")
    (series,) = json.loads(re.search(r"^const series = (.+);$", page, re.M)[1])
    assert series[0][5:] == [display, None]
    assert series[-1][5:] == [display, display]


@pytest.mark.parametrize(
    ("peaks", "expected"),
    [
        (
            (100, 35, 10),
            [
                (
                    100,
                    20,
                    "measure:share",
                    "Y maximum 100, against 100 in Figure B, 10 in Figure C.",
                ),
                (
                    100,
                    20,
                    "measure:share",
                    "Y maximum 100, against 100 in Figure A, 10 in Figure C.",
                ),
                (
                    10,
                    2,
                    "panels",
                    "Y maximum 10, against 100 in Figure A, 100 in Figure B.",
                ),
            ],
        ),
        (
            (100, 25, 20),
            [
                (
                    100,
                    20,
                    "panels",
                    "Y maximum 100, against 25 in Figure B, 20 in Figure C.",
                ),
                (
                    25,
                    5,
                    "panels",
                    "Y maximum 25, against 100 in Figure A, 20 in Figure C.",
                ),
                (
                    20,
                    5,
                    "panels",
                    "Y maximum 20, against 100 in Figure A, 25 in Figure B.",
                ),
            ],
        ),
    ],
)
def test_three_figure_scales_and_notes(peaks, expected):
    figs = [make_figure(k, k, "Share (%)", "share", [(k, k)], "") for k in "ABC"]
    assign_scales(figs, dict(zip("ABC", peaks)))
    for fig, (top, step, scope, note) in zip(figs, expected):
        assert fig["y_scale"] == {"max": top, "step": step, "shared": scope}
        assert fig["scale_note"] == note


@pytest.mark.parametrize("measure", ["", "  ", None])
def test_figure_rejects_missing_measure(measure):
    with pytest.raises(ValueError, match="measure"):
        make_figure("1", "Count", "Events", measure, [("g", "Count")], "")


@pytest.mark.parametrize("measure", ["", "  ", None])
def test_assign_scales_rejects_missing_measure(measure):
    # Lower-level callers may supply their own figure dictionaries.
    with pytest.raises(ValueError, match="measure"):
        assign_scales([{"measure": measure, "groups": ["g"]}], {"g": 1})


def cohort_figure():
    fig = make_figure("4", "Cohort", "Share (%)", "share", [("all", "All")], "")
    fig["empty_denominator_label"] = "No wells first drilled"
    return fig


@pytest.mark.parametrize("direct", [render, interactive])
@pytest.mark.parametrize(
    ("value", "reason", "error"),
    [
        (0, "No wells first drilled", r"Figure 4.*2021.*denominator"),
        (None, "   ", "empty_denominator_label"),
    ],
)
def test_direct_renderer_validates_denominator(direct, value, reason, error):
    fig = cohort_figure()
    fig["empty_denominator_label"] = reason
    assign_scales([fig], {"all": 1})
    row = dict(
        value=value,
        moving_average=None,
        partial=False,
        availability="verified",
        denominator=0,
    )
    args = [fig, {"all": {2021: row}}]
    if direct is interactive:
        args.insert(1, "<svg/>")
    with pytest.raises(ValueError, match=error):
        direct(*args, xlabel="Spud year")


@pytest.mark.parametrize("labeled", [False, True])
@pytest.mark.parametrize("value", [0, 8.5])
def test_zero_denominator_cannot_plot_a_value(tmp_path, labeled, value):
    fig = cohort_figure()
    if not labeled:
        del fig["empty_denominator_label"]
    rows = [
        dict(
            group="all", year=2021, value=value, moving_average=None, denominator="0.0"
        )
    ]
    with pytest.raises(ValueError, match=r"Figure 4.*2021.*denominator"):
        write_figures(tmp_path, [fig], rows, xlabel="Spud year")


@pytest.mark.parametrize(
    "denominator",
    [False, True, "false", "garbage", "   ", -1, "-0.1", "NaN", "Infinity", pd.NA],
)
def test_invalid_cohort_denominator(tmp_path, denominator):
    rows = [
        dict(
            group="all",
            year=2021,
            value=None,
            moving_average=None,
            denominator=denominator,
        )
    ]
    with pytest.raises(ValueError, match=r"Figure 4.*2021.*denominator"):
        write_figures(tmp_path, [cohort_figure()], rows, xlabel="Spud year")


@pytest.mark.parametrize("key", ["empty_denominator_label", "xlabel"])
@pytest.mark.parametrize("label", [None, "", "  "])
def test_blank_figure_label_is_rejected(tmp_path, key, label):
    fig = cohort_figure()
    fig[key] = label
    rows = [dict(group="all", year=2021, value=None, moving_average=None)]
    with pytest.raises(ValueError, match=key):
        write_figures(tmp_path, [fig], rows, xlabel="Spud year")


@pytest.mark.parametrize("empty", [1, 2])
@pytest.mark.parametrize("unavailable", [0, 1, 2])
def test_cohort_coverage_counts_and_wording(tmp_path, empty, unavailable):
    rows = [
        dict(
            group="all",
            year=2020 + i,
            value=None,
            denominator=0,
            availability="verified",
        )
        for i in range(empty)
    ]
    rows.extend(
        dict(
            group="all",
            year=2020 + empty + i,
            value=None,
            denominator=5,
            availability="unavailable",
        )
        for i in range(unavailable)
    )
    write_figures(
        tmp_path,
        [cohort_figure()],
        with_trends(rows).to_dict("records"),
        xlabel="Spud year",
    )
    (fig,) = json.loads((tmp_path / "figures.json").read_bytes())
    assert fig["blank_cells"] == [f"{row['year']} All" for row in rows]
    assert fig["empty_denominator_cells"] == empty
    assert fig.get("unavailable_cells", 0) == unavailable
    assert (
        f"{empty} annual value{'s' if empty > 1 else ''} blank." in fig["coverage_note"]
    )
    if unavailable:
        noun = "observation" if unavailable == 1 else "observations"
        assert f"{unavailable} annual series {noun}." in fig["coverage_note"]


def test_missing_csv_fields_are_blank_on_write_and_replay(tmp_path):
    rows = [
        dict(group="all", year=2020, value=30, detail="complete"),
        dict(group="all", year=2021, value=None, denominator=0),
        dict(
            group="all",
            year=2022,
            value=None,
            denominator=5,
            availability="unavailable",
        ),
    ]
    fig = cohort_figure()
    write_figures(
        tmp_path, [fig], with_trends(rows).to_dict("records"), xlabel="Spud year"
    )
    with (tmp_path / fig["csv"]).open(encoding="utf-8", newline="") as stream:
        observed, empty, missing = csv.DictReader(stream)
    assert observed["denominator"] == empty["detail"] == missing["detail"] == ""
    assert empty["value"] == empty["moving_average"] == missing["value"] == ""
    page = (tmp_path / fig["interactive"]).read_bytes()
    write_figures(tmp_path, [fig], xlabel="Spud year")
    assert (tmp_path / fig["interactive"]).read_bytes() == page
    svg = ET.parse(tmp_path / fig["svg"])
    assert [c.get("data-year") for c in svg.findall(".//{*}circle")] == ["2020"]


def test_empty_cohort_readout_executes_the_generated_page(tmp_path):
    fig = cohort_figure()
    rows = [
        dict(group="all", year=2021, value=None, moving_average=None, denominator=0)
    ]
    write_figures(tmp_path, [fig], rows, xlabel="Spud year")
    page = (tmp_path / fig["interactive"]).read_text(encoding="utf-8")
    (script,) = re.findall(r"<script>(.*?)</script>", page, re.S)
    # Exercise the page's startup and actual year-table update on a one-row DOM.
    dom = """
    const cells = [];
    const selectElement = {selectedIndex: 0, selectedOptions: [{textContent: '2021'}],
                           addEventListener() {}};
    const svgElement = {setAttribute() {}, addEventListener() {},
      querySelectorAll(selector) {
        return selector === '[data-series]' ? [{style: {}, dataset: {label: 'All'}}] : [];
      }};
    const table = {replaceChildren() {}, insertRow() { return {append() {},
      insertCell() { const cell = {}; cells.push(cell); return cell; }}; }};
    const elements = {'#year': selectElement, 'svg': svgElement, '#readout': table, '#caption': {}};
    const document = {querySelector: selector => elements[selector], createElement: () => ({})};
    """
    result = subprocess.run(
        ["node", "-"],
        input=dom
        + script
        + "\nconsole.log(JSON.stringify(cells.map(cell => cell.textContent)));",
        capture_output=True,
        text=True,
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert json.loads(result.stdout) == [
        "No wells first drilled",
        "No complete five year window",
    ]


def test_mixed_axes_and_empty_cohorts_with_static_depth_panels(tmp_path):
    # The appendix peak of 79 requires four intervals of 20, shared with the
    # main peak of 30. Omitted source cells and zero wells have distinct causes.
    main = make_figure("1", "Cohort", "Share (%)", "share", [("all", "All")], "")
    main.update(
        xlabel="First spud year", empty_denominator_label="No wells first drilled"
    )
    panels = make_figure(
        "E", "Rates by band", "Share (%)", "share", [(b, "Rate") for b in BANDS], ""
    )
    panels.update(role="appendix", panel_by="depth_band", layout="4x1_shared_x")
    del panels["interactive"]
    rows = [
        dict(group="all", year=2020, value=30),
        dict(
            group="all",
            year=2021,
            value=None,
            availability="verified",
            denominator=0,
        ),
        dict(
            group="all",
            year=2022,
            value=None,
            availability="unavailable",
            denominator=5,
        ),
    ]
    for band in BANDS:
        for year in range(2020, 2023):
            if not (band == BANDS[0] and year == 2021):
                rows.append(dict(group=band, band=band, year=year, value=79))
    write_figures(
        tmp_path,
        [main, panels],
        with_trends(rows).to_dict("records"),
        xlabel="Approval year",
    )
    main, panels = json.loads((tmp_path / "figures.json").read_bytes())
    assert (
        main["y_scale"]
        == panels["y_scale"]
        == {"max": 80, "step": 20, "shared": "measure:share"}
    )
    page = (tmp_path / main["interactive"]).read_text(encoding="utf-8")
    series = json.loads(re.search(r"^const series = (.+);$", page, re.M)[1])[0]
    assert "First spud year" in page and "Approval year" not in page
    assert main["blank_cells"] == ["2021 All", "2022 All"]
    assert series[1][1] is None and series[1][5] == "No wells first drilled"
    assert series[2][5] is None
    assert "zero denominator" in main["coverage_note"]
    assert "Source records are unavailable for 1" in main["coverage_note"]
    assert panels["blank_cells"] == [f"2021 Rate ({BANDS[0]})"]
    assert "interactive year table" not in panels["coverage_note"]
    svg = ET.parse(tmp_path / panels["svg"])
    assert len(svg.findall(".//{*}g[@class='panel']")) == 4
    assert "Approval year" in " ".join(svg.getroot().itertext())
    assert not (tmp_path / "figure-e.html").exists()


# Bar figures and per-figure line options. The digests below were captured from
# the kit before bar figures existed: a line figure set must stay byte-identical.
LINE_DIGESTS = {
    "appendix": {
        "annual_trends.csv": (
            "59b1966fa8a86507ef02ed80652ff567967793ef142dfe6f4b6498603dc5871f"
        ),
        "figure-1a.html": (
            "36669fe57ea47d89d78153d8272f70e6b31f41a7cc8cc95146960ab8eeb94405"
        ),
        "figure-1a.svg": (
            "f894a65dc348381a60ce3a039babfa94157e8ddbe5ae45413a6bd5503d91b0f0"
        ),
        "figure-1b.html": (
            "266db8a67dc834306f7d5bc8a8450e2ae6cb5f8642c0666b12e2cc1facdadfb0"
        ),
        "figure-1b.svg": (
            "c6c649faf809cf1c562478b5fd5a3d5fb9abd3a607faee42ec7cb39e2229303b"
        ),
        "figure-e1.svg": (
            "e44c77c66b5742f2f79f20ef79ab129786718a36bd19be3c812748bd58e96740"
        ),
        "figures.json": (
            "b91e8e8a7386855f0671186a572e5f92077656014222ff738d46a88f413b26d4"
        ),
    },
    "completion": {
        "annual_trends.csv": (
            "4b26162a201cce13d9649861f00b5473d9171b00e317b7543f770de9965319bd"
        ),
        "figure-1a.html": (
            "05de57e75d2455d006ded9c06aa86d69a6ca49808991baecb2c0c8f238a53a8c"
        ),
        "figure-1a.svg": (
            "811adeee13ff144520d67f96c0b55f44f870f4c04332f3b99a96b73ea8972269"
        ),
        "figures.json": (
            "bf2291c1c271d64035633561ec596f8cd261d2d3e40e5079cb03679620572ed7"
        ),
    },
    "paired": {
        "annual_trends.csv": (
            "c47c6fe63a60fb27751a2eea129be117fdd6e462fd64a1aae76e9862b08c15fc"
        ),
        "figure-1a.html": (
            "f620c2334e2e07b566941b4acb0824d7eaf6335e5d7bcb37dc7c0b0b9a2a13e5"
        ),
        "figure-1a.svg": (
            "2ab6862a724deb7d72a660b8fe5810b1fe231d430d66395b9ed734ab08341653"
        ),
        "figure-1b.html": (
            "d87e751007d5a0a9559f1392efea3142797dadf044c147b758d9b03b21ebd6c3"
        ),
        "figure-1b.svg": (
            "6c1d853d229d500f8c624894ad1f9f91ef29765f5faae019a84797e43d697340"
        ),
        "figures.json": (
            "87c66e9c0400991e108030c4282e23776cf91caaad610c7779882e0ab5780a04"
        ),
    },
}


def _digests(directory):
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(Path(directory).iterdir())
    }


def _appendix_line_set(tmp_path):
    rows = [
        dict(group=f"d|{band}", band=band, year=year, value=index * 5 + year % 4)
        for index, band in enumerate(BANDS)
        for year in range(2015, 2025)
    ]
    rows += [dict(group="a", year=y, value=10 + y % 3) for y in range(2015, 2025)]
    figures = [
        make_figure("1A", "Count", "Count per year", "count", [("a", "A")], "Note"),
        make_figure(
            "1B",
            "Count by depth",
            "Count per year",
            "count",
            [(f"d|{band}", band) for band in BANDS],
            "Note.",
            by_depth=True,
        ),
        make_figure(
            "E1",
            "Count panels",
            "Count per year",
            "count",
            [(f"d|{band}", "Count") for band in BANDS],
            "Note.",
        ),
    ]
    figures[2].update(role="appendix", layout="4x1_shared_x", panel_by="depth_band")
    del figures[2]["interactive"]
    write_figures(
        tmp_path,
        figures,
        with_trends(rows, partial_year=2024).to_dict("records"),
        xlabel="Year",
    )
    return tmp_path


def test_completion_line_figure_bytes_are_unchanged(completion_figure):
    assert _digests(completion_figure) == LINE_DIGESTS["completion"]


def test_paired_line_figure_bytes_are_unchanged(paired_figures):
    assert _digests(paired_figures) == LINE_DIGESTS["paired"]


def test_overlay_and_appendix_bytes_are_unchanged(tmp_path):
    assert _digests(_appendix_line_set(tmp_path)) == LINE_DIGESTS["appendix"]


def _bar_rows(values, first=2020, partial_year=None):
    rows = [
        dict(group=group, year=first + i, value=value)
        for group, series in values.items()
        for i, value in enumerate(series)
    ]
    return with_trends(rows, partial_year=partial_year).to_dict("records")


def _axis_frame(root):
    """Pixel rows of the zero and top gridlines, read from the y tick labels."""
    ticks = [
        (Decimal(t.text.replace(",", "")), float(t.get("y")) - 5)
        for t in root.findall("{*}text[@text-anchor='end']")
        if re.fullmatch(r"[\d,.]+", t.text or "")
    ]
    (zero,) = [y for value, y in ticks if value == 0]
    return zero, min(y for _, y in ticks), max(value for value, _ in ticks)


def _bars(root):
    bars = defaultdict(list)
    for group in root.findall(".//{*}g[@data-series]"):
        for rect in group.findall("{*}rect"):
            bars[int(rect.get("data-year"))].append((group.get("data-label"), rect))
    return bars


def _box(rect):
    return tuple(float(rect.get(k)) for k in ("x", "y", "width", "height"))


STACK = {"a": [30, 10, 0, 25, 5], "b": [40, 20, 15, 0, 2]}


@pytest.fixture
def stacked(tmp_path):
    figure = make_figure(
        "1D",
        "Stacked counts",
        "Count per year",
        "count",
        [("a", "Alpha"), ("b", "Beta")],
        "Note.",
        kind="stacked_bar",
    )
    write_figures(
        tmp_path,
        [figure],
        _bar_rows(STACK, partial_year=2024),
        xlabel="Year",
    )
    return tmp_path


def test_stacked_bar_draws_one_rect_per_segment_per_year(stacked):
    (fig,) = json.loads((stacked / "figures.json").read_bytes())
    assert (fig["kind"], fig["trend"]) == ("stacked_bar", "none")
    # The largest bar total is 70; the largest segment alone (40) would give 40.
    assert fig["y_scale"] == {"max": 80, "step": 20, "shared": "panels"}
    root = ET.parse(stacked / fig["svg"]).getroot()
    zero, top, maximum = _axis_frame(root)
    assert maximum == 80
    units = 80 / (zero - top)
    bars = _bars(root)
    assert sorted(bars) == list(range(2020, 2025))
    for i, year in enumerate(range(2020, 2025)):
        assert [name for name, _ in bars[year]] == ["Alpha", "Beta"]
        (ax, ay, aw, ah), (bx, by, bw, bh) = (_box(r) for _, r in bars[year])
        assert ay + ah == pytest.approx(zero, abs=0.01)
        assert by + bh == pytest.approx(ay, abs=0.02)
        assert (ax, aw) == (bx, bw)
        assert 68 <= ax and ax + aw <= 764 and top - 0.01 <= by
        assert ah * units == pytest.approx(STACK["a"][i], abs=0.01)
        assert (ah + bh) * units == pytest.approx(
            STACK["a"][i] + STACK["b"][i], abs=0.02
        )
        for _, rect in bars[year]:
            assert (rect.get("fill") == "white") == (year == 2024)
    alpha_2020 = bars[2020][0][1].findtext("{*}title")
    assert alpha_2020 == "Alpha, 2020. Value 30 of bar total 70 (42.9%)."
    assert bars[2024][1][1].findtext("{*}title").startswith("Beta, 2024 (partial).")
    assert "partial" in "".join(root.itertext())


def test_stacked_bar_page_reads_out_segments_and_total(stacked):
    svg = (stacked / "figure-1d.svg").read_text(encoding="utf-8")
    page = (stacked / "figure-1d.html").read_text(encoding="utf-8")
    assert svg.strip() in page
    data = json.loads(re.search(r"^const bars = (.+);$", page, re.M)[1])
    assert data["totals"][0] == "70"
    assert data["series"][0][0] == [2020, 30, False, "30", "42.9"]
    assert data["series"][1][-1] == [2024, 2, True, "2", "28.6"]
    assert "Bar total" in page and "Share of bar total (%)" in page


def test_grouped_bars_sit_side_by_side_and_do_not_add(tmp_path):
    values = {"m": [30, 86, 10], "r": [20, 50, 5]}
    figure = make_figure(
        "E6",
        "Flags",
        "Count per year",
        "count",
        [("m", "Modify"), ("r", "Again")],
        "Note.",
        kind="grouped_bar",
    )
    write_figures(tmp_path, [figure], _bar_rows(values), xlabel="Year")
    (fig,) = json.loads((tmp_path / "figures.json").read_bytes())
    # The tallest single bar is 86. The sum of 136 is never drawn.
    assert fig["y_scale"]["max"] == 100
    root = ET.parse(tmp_path / fig["svg"]).getroot()
    zero, top, _ = _axis_frame(root)
    for i, (year, pair) in enumerate(sorted(_bars(root).items())):
        (mx, my, mw, mh), (rx, ry, rw, rh) = (_box(r) for _, r in pair)
        assert mx + mw <= rx and 68 <= mx and rx + rw <= 764
        assert my + mh == pytest.approx(zero, abs=0.01)
        assert ry + rh == pytest.approx(zero, abs=0.01)
        assert mh * 100 / (zero - top) == pytest.approx(values["m"][i], abs=0.01)
    page = (tmp_path / fig["interactive"]).read_text(encoding="utf-8")
    assert "Bar total" not in page
    assert (
        json.loads(re.search(r"^const bars = (.+);$", page, re.M)[1])["totals"] is None
    )


def test_a_blank_segment_leaves_its_whole_bar_out(tmp_path):
    figure = make_figure(
        "1D",
        "Stacked",
        "Count",
        "count",
        [("a", "A"), ("b", "B")],
        "",
        kind="stacked_bar",
    )
    values = {"a": [1, None, 2], "b": [3, 4, 5]}
    write_figures(tmp_path, [figure], _bar_rows(values), xlabel="Y")
    (fig,) = json.loads((tmp_path / "figures.json").read_bytes())
    assert fig["blank_cells"] == ["2021 A"]
    assert "Blank annual values: 2021 A." in fig["caption"]
    bars = _bars(ET.parse(tmp_path / fig["svg"]).getroot())
    # A partial stack would understate the total, so 2021 draws no segment at all.
    assert sorted(bars) == [2020, 2022]
    page = (tmp_path / fig["interactive"]).read_text(encoding="utf-8")
    data = json.loads(re.search(r"^const bars = (.+);$", page, re.M)[1])
    assert data["totals"] == ["4", None, "7"]


def test_unknown_figure_kind_is_rejected():
    with pytest.raises(ValueError, match="kind"):
        make_figure("1", "T", "Y", "count", [("a", "A")], "", kind="pie")


def test_stacked_bar_pools_on_its_bar_total(tmp_path):
    line = make_figure("1A", "Line", "Count", "count", [("a", "A")], "")
    bars = make_figure(
        "1D", "Bars", "Count", "count", [("a", "A"), ("b", "B")], "", kind="stacked_bar"
    )
    values = {"a": [400, 300, 350], "b": [257, 100, 0]}
    write_figures(tmp_path, [line, bars], _bar_rows(values), xlabel="Year")
    line, bars = json.loads((tmp_path / "figures.json").read_bytes())
    assert (
        line["y_scale"]
        == bars["y_scale"]
        == {
            "max": 800,
            "step": 200,
            "shared": "measure:count",
        }
    )


def test_line_without_means_draws_annual_values_only(tmp_path):
    rows = _bar_rows({"a": [5, 6, 7, 8, 9, 10, 11]})
    figure = make_figure(
        "3C", "Shares", "Share (%)", "share", [("a", "A")], "", means=False
    )
    write_figures(tmp_path, [figure], rows, xlabel="Year")
    (fig,) = json.loads((tmp_path / "figures.json").read_bytes())
    assert (fig["means"], fig["trend"]) == (False, "none")
    root = ET.parse(tmp_path / fig["svg"]).getroot()
    assert root.findall(".//{*}path[@class='trend']") == []
    assert len(root.findall(".//{*}path[@class='annual']")) == 1
    text = " ".join(root.itertext())
    assert "Markers and thin lines show annual values." in text
    assert "mean" not in text.lower()
    page = (tmp_path / fig["interactive"]).read_text(encoding="utf-8")
    assert "5 year mean" not in page
    assert "No complete five year window" not in page


def test_trend_only_figure_draws_band_coloured_means(tmp_path):
    rows = _bar_rows({"e": [1, 2, 3, 4, 5, 6, None], "d": [9, 9, 9, 9, 9, 9, 9]})
    figure = make_figure(
        "3F",
        "Means",
        "Share (%)",
        "share",
        [("e", "Exploratory, Under 100 m"), ("d", "Development, Under 100 m")],
        "",
        annual=False,
        bands=[BANDS[0], BANDS[0]],
        dashed=["d"],
    )
    write_figures(tmp_path, [figure], rows, xlabel="Year")
    (fig,) = json.loads((tmp_path / "figures.json").read_bytes())
    assert fig["annual"] is False and fig["trend"] == "moving_average_5y_trailing"
    assert fig["series_by"] == "depth_band" and fig["bands"] == [BANDS[0]] * 2
    root = ET.parse(tmp_path / fig["svg"]).getroot()
    assert root.findall(".//{*}path[@class='annual']") == []
    trends = root.findall(".//{*}path[@class='trend']")
    assert len(trends) == 2
    assert "Thick lines show the 5 year trailing mean." in "".join(root.itertext())
    # Without annual lines to set them apart, means keep the full band colour.
    assert trends[0].get("stroke") == trends[1].get("stroke") == BAND_COLORS[BANDS[0]]
    assert trends[0].get("stroke-dasharray") is None
    assert trends[1].get("stroke-dasharray") == "9 6"
    # Hover targets carry the mean and draw nothing.
    targets = root.findall(".//{*}g[@data-series]/{*}circle")
    assert targets and all(c.get("fill-opacity") == "0" for c in targets)
    assert {int(c.get("data-year")) for c in targets} == {2024, 2025, 2026}
    assert [int(c.get("data-year")) for c in targets[:2]] == [2024, 2025]
    # The blank annual value is kept in the manifest, not listed under a chart
    # that draws no annual values.
    assert fig["blank_cells"] == ["2026 Exploratory, Under 100 m"]
    assert "Blank annual values" not in fig["caption"]
    assert targets[0].findtext("{*}title") == (
        "Exploratory, Under 100 m, 2024. Five year mean 3."
    )


def test_own_scale_leaves_pooling_but_stays_in_the_notes():
    figs = [make_figure(k, k, "Count", "count", [(k, k)], "") for k in "AC"]
    figs.insert(
        1, make_figure("B", "B", "Count", "count", [("B", "B")], "", own_scale=True)
    )
    assign_scales(figs, {"A": 751, "B": 429, "C": 667})
    assert [f["y_scale"] for f in figs] == [
        {"max": 800, "step": 200, "shared": "measure:count"},
        {"max": 500, "step": 100, "shared": "panels"},
        {"max": 800, "step": 200, "shared": "measure:count"},
    ]
    assert figs[1]["own_scale"] is True
    assert (
        figs[0]["scale_note"]
        == "Y maximum 800, against 500 in Figure B, 800 in Figure C."
    )


def test_explicit_colours_and_dash_patterns_reach_lines_and_legend(tmp_path):
    rows = _bar_rows({"e": [1, 2, 3, 4, 5, 6], "d": [9, 9, 9, 9, 9, 9]})
    figure = make_figure(
        "3F",
        "Means",
        "Share (%)",
        "share",
        [("e", "Exploratory"), ("d", "Development")],
        "",
        annual=False,
        colors=["#245476", "#245476"],
        dashed={"d": "1 7"},
    )
    write_figures(tmp_path, [figure], rows, xlabel="Year")
    (fig,) = json.loads((tmp_path / "figures.json").read_bytes())
    assert fig["colors"] == ["#245476", "#245476"] and fig["dashed"] == {"d": "1 7"}
    root = ET.parse(tmp_path / fig["svg"]).getroot()
    trends = root.findall(".//{*}path[@class='trend']")
    keys = root.findall(".//{*}g[@data-legend]/{*}line")
    for line in (trends, keys):
        assert [x.get("stroke") for x in line] == ["#245476", "#245476"]
        assert [x.get("stroke-dasharray") for x in line] == [None, "1 7"]


@pytest.mark.parametrize(
    "options",
    [
        dict(colors=["blue"]),
        dict(colors=["#245476", "#245476"]),
        dict(dashed={"a": " "}),
        dict(dashed={"z": "2 2"}),
    ],
)
def test_invalid_colours_or_dash_patterns_are_rejected(options):
    with pytest.raises(ValueError):
        make_figure("1", "T", "Y", "count", [("a", "A")], "", **options)


def test_caption_of_a_figure_without_means_never_mentions_means(tmp_path):
    rows = [dict(group="a", year=y, value=5, denominator=10) for y in range(2018, 2025)]
    rows[2].update(value=None, denominator=0)
    figure = make_figure(
        "3C", "Shares", "Share (%)", "share", [("a", "A")], "", means=False
    )
    write_figures(tmp_path, [figure], with_trends(rows).to_dict("records"), xlabel="Y")
    (fig,) = json.loads((tmp_path / "figures.json").read_bytes())
    assert "The chart omits those points. " in fig["coverage_note"]
    assert "mean" not in fig["caption"].lower()
    svg = (tmp_path / fig["svg"]).read_text(encoding="utf-8")
    assert "mean" not in " ".join(ET.fromstring(svg).itertext()).lower()


@pytest.fixture
def trend_only(tmp_path):
    # 2018 is blank, so the 2020, 2021 and 2022 windows lack a year. 2025 is partial.
    values = {"e": [1, 2, None, 4, 5, 6, 7, 8, 9, 10], "d": [9] * 10}
    figure = make_figure(
        "3F",
        "Means",
        "Share (%)",
        "share",
        [("e", "Exploratory"), ("d", "Development")],
        "",
        annual=False,
    )
    write_figures(
        tmp_path,
        [figure],
        _bar_rows(values, first=2016, partial_year=2025),
        xlabel="Year",
    )
    return tmp_path


def test_trend_only_axis_ends_at_the_last_complete_year(trend_only):
    (fig,) = json.loads((trend_only / "figures.json").read_bytes())
    root = ET.parse(trend_only / fig["svg"]).getroot()
    text = [t.text for t in root.findall("{*}text")]
    assert [t for t in text if t and t.isdigit() and len(t) == 4] == [
        "2016",
        "2020",
        "2024",
    ]
    assert "partial" not in " ".join(root.itertext())
    page = (trend_only / fig["interactive"]).read_text(encoding="utf-8")
    assert 'value="2025"' not in page and 'value="2024"' in page


def test_trend_only_caption_counts_means_left_out(trend_only):
    (fig,) = json.loads((trend_only / "figures.json").read_bytes())
    assert fig["means_left_out"] == 3
    assert fig["coverage_note"] == (
        "3 five year means are left out because a year in their window is blank. "
        "The interactive year table identifies the affected series."
    )
    assert "annual" not in fig["caption"]


def test_adjacent_scale_notes_state_own_scale_and_neighbouring_shares():
    figs = [make_figure(k, k, "Count", "count", [(k, k)], "") for k in "ABCD"]
    figs[1] = make_figure("B", "B", "Count", "count", [("B", "B")], "", own_scale=True)
    figs.append(make_figure("E", "E", "Rate", "rate", [("E", "E")], ""))
    assign_scales(
        figs, {"A": 751, "B": 429, "C": 667, "D": 700, "E": 1}, notes="adjacent"
    )
    assert [f.get("scale_note") for f in figs] == [
        "Y maximum 800.",
        "Y maximum 500.",
        "Y maximum 800, shared with Figure D.",
        "Y maximum 800, shared with Figure C.",
        None,
    ]


def test_scale_note_style_is_validated():
    figs = [make_figure("A", "A", "Count", "count", [("A", "A")], "")]
    with pytest.raises(ValueError, match="notes"):
        assign_scales(figs, {"A": 1}, notes="nearby")
