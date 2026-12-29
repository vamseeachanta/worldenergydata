"""Build the actual HTML in isolation with nullable extractor output."""

import json
import runpy
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(params=["field_deepdive", "julia_economics"])
def report(request, tmp_path):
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

    def build(depths):
        path = (
            tmp_path / data / ("julia_wells.json" if julia else "all_fields_wells.json")
        )
        records = json.loads(path.read_text())
        field = records if julia else records["julia"]
        field["wells"] = field["wells"][: len(depths)]
        for i, (well, (md, tvd)) in enumerate(zip(field["wells"], depths)):
            well.update(well_name=f"Bore{i}", md_ft=md, tvd_ft=tvd)
        path.write_text(json.dumps(records))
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
