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


def kit_c2(value):
    """Reference copy of the kit's c2(): toFixed(2), then strip trailing zeros and a bare point."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (1.5, "1.5"),
        (2.0, "2"),
        (0.004, "0"),
        (12.345678, "12.35"),
        (270.0, "270"),
        (0.1, "0.1"),
    ],
)
def test_c2_matches_the_kit(value, text):
    assert _build().c2(value) == text == kit_c2(value)


def test_stack_geometry_round_trips_from_data_v():
    build = _build()
    values = [0.7083, 0.6118, 1.2571]
    rects = build.stack_rects(values, top=70, bottom=340, ymax=4.0)
    base = 0.0
    for (v_text, y, h), v in zip(rects, values):
        v_back = float(v_text)
        assert y == kit_c2(340 - 270 * (base + v_back) / 4.0)
        assert h == kit_c2(270 * v_back / 4.0)
        base += v_back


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
            assert rect.get("height") == kit_c2((bottom - top) * v / ymax), (
                i,
                series.get("data-band"),
            )
            assert re.fullmatch(r"-?\d+(\.\d{1,2})?", rect.get("y"))
            base[i] = o + v
            bars += 1
    assert bars == 36  # 12 years by 3 severity bands
