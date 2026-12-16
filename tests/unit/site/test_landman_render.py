"""Run the embedded poster and Explorer renderers offline against the same lease."""

import json
import subprocess
from pathlib import Path

import pytest

from tests.unit.site import test_explorer_economics_render as atlas

page = atlas.page
LIFECYCLE = Path(__file__).resolve().parents[3] / "reports/lower_tertiary/lifecycle"


@pytest.mark.parametrize("page", [atlas.PAGES[1]], indirect=True)
def test_landman_renderer_in_poster_and_generated_explorer(page):
    # Build the Explorer with a synthetic roster, preserving the public notice.
    explorer = page.read_text(encoding="utf-8")
    poster = (LIFECYCLE / "big_foot_lifecycle.html").read_text(encoding="utf-8")
    renderer = (LIFECYCLE / "landman.js").read_text(encoding="utf-8")
    assert renderer in poster and renderer in explorer
    panel = json.loads((LIFECYCLE / "_explorer.json").read_text())["fields"][
        "big_foot"
    ]["landman"]
    field = {"id": "big_foot", "landman": panel}
    script = (
        """
        const target = {}, PHASES = [], crumb = () => {}, esc = String, rb = String;
        const $ = () => target;
        const loadHfVisualization = () => {}, show = html => { output = html; };
        let output;
    """
        + explorer[explorer.index(renderer) : explorer.index("function renderWells(")]
    )
    script += (
        """
        const field = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
        renderField({}, field);
        const FIELD = field;
    """
        + poster[
            poster.index("if (FIELD.landman)") : poster.index(
                '$("f-metrics").innerHTML'
            )
        ]
        + """
        const panel = renderLandman(field.landman);
        require("node:assert")(target.innerHTML.includes(panel) && output.includes(panel));
        const row = field.landman.leases[0];
        row.expiration_date = "2023-01-01";
        row.working_interest = [{name: "<A & B>", group: "2", aliquot: "3", gwi_pct: 0}];
        console.log(JSON.stringify([output, renderLandman(field.landman)]));
    """
    )
    result = subprocess.run(
        ["node", "-e", script],
        input=json.dumps(field),
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    html, synthetic = json.loads(result.stdout)
    for value in (
        "G16942",
        "WR029",
        "PROD",
        "1996-09-01",
        "No actual date reported",
        "Expected 2006-08-31",
        "ME Bigfoot, LLC",
        "12.5%",
        panel["bsee_retrieved"],
    ):
        assert value in html
    assert "issues/959" not in html
    assert "not been reconciled" not in html
    assert "percentages and legal entities can differ" not in html
    assert "Actual 2023-01-01" in synthetic and "Expected 2006-08-31" in synthetic
    assert "&lt;A &amp; B&gt;" in synthetic
    assert "group 2" in synthetic and "aliquot 3" in synthetic and "0%" in synthetic


@pytest.mark.parametrize("has_partners", [True, False])
@pytest.mark.parametrize("retrieved", ["2026-01-01", None])
def test_field_and_lease_interests_explain_separate_scopes(has_partners, retrieved):
    panel = {
        "operator": "Synthetic operator",
        "blocks": ["AA101"],
        "working_interest": (
            [{"name": "Field partner", "wi": 62.5}] if has_partners else []
        ),
        "bsee_retrieved": retrieved,
        "leases": [
            {
                "lease_num": "G00001",
                "working_interest": [{"name": "Lease owner", "gwi_pct": 62.86}],
            }
        ],
    }
    renderer = (LIFECYCLE / "landman.js").read_text(encoding="utf-8")
    result = subprocess.run(
        [
            "node",
            "-e",
            renderer
            + '\nconst panel = JSON.parse(require("node:fs").readFileSync(0, "utf8"));'
            + "console.log(renderLandman(panel));",
        ],
        input=json.dumps(panel),
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    html = result.stdout
    assert "Lease owner" in html and "62.86%" in html
    if has_partners:
        assert "Field partner 62.5%" in html
    if has_partners and retrieved:
        assert "its ownership date is not supplied" in html
        assert "not been reconciled" not in html
        assert (
            "BSEE lease-owner assignments below are reported separately "
            "for each lease, retrieved 2026-01-01" in html
        )
        assert "percentages and legal entities can differ" not in html
    else:
        assert "not been reconciled" not in html
