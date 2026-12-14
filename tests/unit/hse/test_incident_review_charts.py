# ABOUTME: Geometry contract for the HSE incident review stacked bars against the ix_toggle kit.
# ABOUTME: Every bar's y and height must equal the kit's c2() recomputation from its data-v.

"""The kit restacks bars from ``data-v`` and writes coordinates through ``c2()``: two decimals,
trailing zeros and a bare point removed. A bar whose committed coordinates differ from that
recomputation by even 0.01 px fails the kit's "back" probe after a toggle off and on.
"""

import importlib.util
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE = ROOT / "examples/bsee/hse_incident_review"


def _build():
    spec = importlib.util.spec_from_file_location(
        "hse_review_build", EXAMPLE / "build.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load(name):
    spec = importlib.util.spec_from_file_location(
        f"hse_review_{name}", EXAMPLE / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def kit_c2(value):
    """Reference copy of the v2.2 kit's c2(): exact thousandth ties go to even, then toFixed(2), trimmed."""
    t = value * 1000
    if t == int(t) and abs(int(t)) % 10 == 5:
        h = int(t // 10)
        h += h % 2
        text = f"{h / 100:.2f}"
    else:
        text = f"{value:.2f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (1.5, "1.5"),
        (2.0, "2"),
        (0.004, "0"),
        (12.345678, "12.35"),
        (270.0, "270"),
        (0.1, "0.1"),
        (1.125, "1.12"),
        (0.375, "0.38"),
        (120.0, "120"),
    ],
)
def test_c2_matches_the_kit(value, text):
    assert _build().c2(value) == text == kit_c2(value)


def test_stack_geometry_round_trips_from_data_v():
    build = _build()
    values = [0.7083, 0.6118, 1.2571]
    rects = build.stack_rects(values, top=70, bottom=340, ymax=4.0)

    def y_of(v):
        return 340 - (340 - 70) * v / 4.0

    base = 0.0
    for (v_text, y, h), v in zip(rects, values):
        v_back = float(v_text)
        assert y == kit_c2(y_of(base + v_back))
        assert h == kit_c2(y_of(base) - y_of(base + v_back))
        base += v_back


@pytest.mark.parametrize(
    ("vmax", "top", "step"),
    [(3.186, 4, 1), (1.0, 1, 0.2), (0.26, 0.3, 0.1), (6, 6, 2), (0.0, 1, 0.2)],
)
def test_nice_matches_the_kit_axis(vmax, top, step):
    assert _build().nice(vmax) == pytest.approx((top, step))


def test_committed_figure_1_bars_match_the_kit_recomputation():
    fig = ET.fromstring((EXAMPLE / "output/figure-1.html").read_text(encoding="utf-8"))
    panel = next(g for g in fig.iter() if g.get("class") == "pn")
    top, bottom, ymax = (
        float(panel.get(k)) for k in ("data-top", "data-bottom", "data-ymax")
    )
    base = {}
    bars = 0
    for series in panel:
        if series.get("class") != "sr":
            continue
        for rect in series:
            if rect.get("class") != "b":
                continue
            i, v = rect.get("data-i"), float(rect.get("data-v"))
            o = base.get(i, 0.0)
            assert rect.get("y") == kit_c2(bottom - (bottom - top) * (o + v) / ymax), (
                i,
                series.get("data-band"),
            )
            low = bottom - (bottom - top) * o / ymax
            high = bottom - (bottom - top) * (o + v) / ymax
            assert rect.get("height") == kit_c2(low - high), (
                i,
                series.get("data-band"),
            )
            assert re.fullmatch(r"-?\d+(\.\d{1,2})?", rect.get("y"))
            base[i] = o + v
            bars += 1
    assert bars == 36  # 12 years by 3 severity bands


def test_committed_figure_2_has_three_aligned_panels():
    fig = ET.fromstring((EXAMPLE / "output/figure-2.html").read_text(encoding="utf-8"))
    bands = [g.get("data-band") for g in fig.iter() if g.get("class") == "sr"]
    assert bands == ["other_injury", "lost_time", "work_related_deaths"]
    rows = {
        g.get("data-band"): [r.get("y") for r in g if r.tag.endswith("rect")]
        for g in fig.iter()
        if g.get("class") == "sr"
    }
    assert rows["other_injury"] == rows["lost_time"] == rows["work_related_deaths"]
    assert len(rows["lost_time"]) == 7


def test_article_text_is_built_from_the_outputs_and_passes_the_register():
    article = _load("article")
    facts = article.facts(EXAMPLE / "output")
    text = article.body(
        facts, ["<figure></figure>", "<figure></figure>"], "abc123def456", None
    )
    note = article.post(facts)
    assert article.TITLE in text and article.TAGLINE in text
    assert "/tree/abc123def456/" in text
    for banned in article.BANNED:
        assert banned not in text and banned not in note
    assert f"{facts['totals']['lost_time_incidents']} lost-time" in text


def test_settlement_sentence_is_the_same_in_figure_and_article():
    assert _build().SETTLEMENT == _load("article").SETTLEMENT
