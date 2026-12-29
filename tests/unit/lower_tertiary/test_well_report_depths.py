"""Build the actual HTML in isolation with nullable extractor output."""

import json
import math
import runpy
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(params=["field_deepdive", "julia_economics"])
def report(request, tmp_path, monkeypatch):
    script = f"build_{request.param}_report.py"
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts" / script, scripts)
    (tmp_path / "reports/gtm").mkdir(parents=True)
    data = Path("reports/lower_tertiary/data")
    (tmp_path / data).mkdir(parents=True)
    julia = request.param == "julia_economics"
    for path in (ROOT / data).glob("*.json"):
        if path.name.startswith(("julia_", "all_fields_")):
            shutil.copy(path, tmp_path / data)

    # The standalone reproduction file is untracked. Its NPV is also in the portfolio.
    portfolio = json.loads((tmp_path / data / "all_fields_economics.json").read_text())
    (tmp_path / data / "julia_v30_reproduction.json").write_text(
        json.dumps({"results": portfolio["portfolio"]})
    )

    def build(depths, *, displacement=0, omit=None, water_depth=7335):
        path = (
            tmp_path / data / ("julia_wells.json" if julia else "all_fields_wells.json")
        )
        source = path.read_text()
        records = json.loads(source)
        field = records if julia else records["julia"]
        summary = field["summary"] if julia else field
        summary["water_depth_ft"] = water_depth
        field["wells"] = field["wells"][: len(depths)]
        for i, (well, (md, tvd)) in enumerate(zip(field["wells"], depths)):
            well.update(
                well_name=f"Bore{i}", md_ft=md, tvd_ft=tvd, horiz_disp_ft=displacement
            )
            well.pop(omit, None)
        # Inject scalars after decoding so NumPy types reach the real renderers.
        loads = json.loads
        with monkeypatch.context() as patch:
            patch.setattr(json, "loads", lambda s: records if s == source else loads(s))
            result = runpy.run_path(str(scripts / script))
        traces = (
            json.loads(result["_traj3d_json"]()) if julia else result["TRACES"]["julia"]
        )
        return result["html"], traces

    return build


@pytest.mark.parametrize("first_tvd", [21000, None])
def test_missing_tvd_keeps_drilling_rows_only(report, first_tvd):
    html, traces = report([(27335, first_tvd), (25000, None)])
    assert "Bore1 drilling" in html
    assert "Bore1 MD" not in html
    assert [t["z"][-1] for t in traces if t["mode"] == "lines"] == (
        [-21000] if first_tvd else []
    )
    if first_tvd:
        assert "Bore0 MD 27335 TVD 21000" in html
    else:
        assert not traces


def test_missing_md_is_unknown_in_labels_and_tooltips(report):
    html, traces = report([(None, 20000)])
    assert "Bore0 MD unknown TVD 20000" in html
    assert "MD 0" not in html
    if "traj3d" in html:
        assert "· MD unknown</text>" in html
        assert "MD unknown / TVD 20000 ft" in traces[0]["hovertemplate"]


BAD_DEPTHS = [
    float("nan"),
    float("inf"),
    float("-inf"),
    None,
    True,
    np.bool_(True),
    np.ma.masked,
    np.timedelta64(1, "ns"),
    np.timedelta64(1, "D"),
    np.datetime64("2020-02-01"),
    timedelta(days=1),
    datetime(2020, 2, 1),
    1j,
    "20000 ft",
    "20000",
    -1,
]


@pytest.mark.parametrize("bad", BAD_DEPTHS)
def test_invalid_measurements_are_never_drawn(report, bad):
    html, traces = report([(bad, 20000), (25000, bad)], displacement=bad)
    assert "Bore0 MD unknown TVD 20000" in html
    assert "Bore1 drilling" in html and "Bore1 MD" not in html
    assert 'cx="540"' in html
    assert '="nan"' not in html and '="inf"' not in html
    lines = [t for t in traces if t["mode"] == "lines"]
    assert [t["z"] for t in lines] == [[0, -7335, -20000]]
    assert lines[0]["x"] == [520, 520, 520]
    assert lines[0]["y"] == [0, 0, 0]
    if "traj3d" in html:
        assert "· MD unknown</text>" in html
        assert "MD unknown / TVD 20000 ft" in lines[0]["hovertemplate"]


def test_numpy_depths_keep_measured_offsets(report):
    html, traces = report(
        [(np.int32(25000), np.int32(20000))],
        displacement=np.int32(15000),
        water_depth=np.int32(7335),
    )
    assert "Bore0 MD 25000 TVD 20000" in html
    assert 'cx="1010"' in html
    trace = traces[0]
    assert trace["z"] == [0, -7335, -20000]
    assert math.dist([trace[a][0] for a in "xy"], [trace[a][-1] for a in "xy"]) == (
        pytest.approx(15000)
    )


@pytest.mark.parametrize("bad", BAD_DEPTHS)
def test_invalid_water_depth_is_refused(report, bad):
    with pytest.raises(ValueError, match="water_depth_ft"):
        report([(27335, 21000)], water_depth=bad)


@pytest.mark.parametrize("column", ["md_ft", "tvd_ft", "horiz_disp_ft"])
def test_absent_depth_column_keeps_drilling_rows(report, column):
    html, traces = report([(0, 20000), (25000, 0)], omit=column)
    assert "Bore0 drilling" in html and "Bore1 drilling" in html
    assert "Bore1 MD" not in html
    if column == "tvd_ft":
        assert not traces
        assert "Bore0 MD" not in html
    else:
        md = "unknown" if column == "md_ft" else "0"
        assert f"Bore0 MD {md} TVD 20000" in html
        assert traces[0]["x"] == [520, 520, 520]
        assert traces[0]["z"][-1] == -20000


def test_published_deepdive_plots_only_measured_bores():
    fields = json.loads(
        (ROOT / "reports/lower_tertiary/data/all_fields_wells.json").read_text()
    )
    html = (
        ROOT / "reports/gtm/2026-06-17-lower-tertiary-field-deepdive.html"
    ).read_text()
    traces = json.loads(html.split("const TR=")[1].split(";")[0])
    assert '="nan"' not in html and "MD nan" not in html
    for field, data in fields.items():
        expected = [
            -w["tvd_ft"]
            for w in data["wells"]
            if w.get("tvd_ft") and math.isfinite(w["tvd_ft"]) and w["tvd_ft"] > 0
        ]
        assert [t["z"][-1] for t in traces[field]] == expected
        assert all(
            math.isfinite(x) for t in traces[field] for axis in "xyz" for x in t[axis]
        )
