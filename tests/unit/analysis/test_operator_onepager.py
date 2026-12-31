"""Per-operator one-pager from the small-operator screen (issue #1128).

Uses the fixed synthetic OGOR-A sample ``fixtures/ogor_small_sample.csv`` and
the policy of ``test_small_operator_screen_ogor``. Hand values for operator
00002 (calendar days 31, 29 and 31 for January to March 2024):

* Oil at 2024-03: wells ...002 and ...003 at 310 bbl / 31 d = 10 bopd each,
  well ...004 at 0, well ...006 at 100 / 31 = 3.23 bopd -> 23.2 bopd from
  4 reporting wells, 3 above zero.
* Oil 2024-01 to 2024-03: 930 + 580 + 720 = 2,230 bbl.
* Peers in the same fields: well ...001 of operator 00001 only; its rates
  are 10, 5 and 2 bopd, which are the peer medians by month.
* Idle: well ...004, 10 bopd in 2024-01, then 2 zero months.

Golden files are in ``fixtures/onepager/``. To refresh them after an
intended change, run this module with ``WED_UPDATE_GOLDEN=1`` and review the
diff.
"""

import inspect
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from worldenergydata.analysis.small_operator_screen import onepager
from worldenergydata.analysis.small_operator_screen.ogor_input import (
    read_ogor_csv,
    screen_data_from_ogor,
)
from worldenergydata.analysis.small_operator_screen.screen import run_screen
from worldenergydata.bsee.data.sources.bin.ogor_production_loader import (
    OGOR_COLUMN_NAMES,
)

from .test_small_operator_screen import inputs, well
from .test_small_operator_screen_ogor import FIXTURE, WELL_DATES, config

GOLDEN = Path(__file__).parent / "fixtures" / "onepager"
# Promotional words a factual engineering page should not use.
MARKETING = (
    "unlock",
    "maximi",
    "boost",
    "guarantee",
    "game-chang",
    "world-class",
    "cutting-edge",
    "seamless",
    "revolution",
    "opportunit",
    "upside",
    "proven",
    "best-in-class",
    "leverage",
)


def _page(operator_no="00002", data=None, policy=None, sources=None):
    data = data or screen_data_from_ogor(
        read_ogor_csv(FIXTURE), "2024-03", well_first_production_dates=WELL_DATES
    )
    result = run_screen(data, policy or config())
    result["input_sha256"] = "0" * 64
    return onepager.build_page(
        data,
        result,
        operator_no,
        sources if sources is not None else [onepager.file_source(FIXTURE)],
        retrieved=None,
    )


def test_only_well_production_enters_totals_and_trends():
    data = inputs()
    data["wells"][0] = well("a", [10] * 3)
    for key, owner in (("own", "op-a"), ("peer", "op-b")):
        lease = well(key, [100] * 3, owner)
        data["wells"].append({**lease, "production_basis": "lease"})
    page = _page("op-a", data, sources=[])
    assert page["summary"]["oil_bopd_at_cutoff"] == 10
    assert page["summary"]["oil_bbl_window"] == 910
    assert page["summary"]["wells_reporting_at_cutoff"] == 1
    assert page["trend"]["peer_wells"] == 2
    assert all(row["operator_bopd"] == 10 for row in page["trend"]["rows"])


@pytest.mark.parametrize(
    "lease_field,fields,display",
    [
        ("f-a", [("f-a", 2)], "f-a (2 wells)"),
        ("f-b", [("f-a", 1), ("f-b", 1)], "f-a (1 well), f-b (1 well)"),
    ],
)
def test_lease_basis_well_stays_in_inventory_but_not_in_totals(
    lease_field, fields, display
):
    """Two operator wells: one well-basis at 10 bopd, one lease-basis at 100.

    Both count in the inventory; only the well-basis one feeds the totals:
    10 bopd at cutoff and 10 x (31 + 29 + 31) = 910 bbl.
    """
    data = inputs()
    data["registry"][0]["well_count_total"] = 2
    data["wells"][0] = well("a", [10] * 3)
    lease = well("lease", [100] * 3, field=lease_field)
    data["wells"].append({**lease, "production_basis": "lease"})
    page = _page("op-a", data, sources=[])
    summary = page["summary"]
    assert summary["wells_in_extract"] == 2
    assert summary["fields"] == fields
    assert display in onepager.render_markdown(page)
    assert display in onepager.render_html(page)
    assert page["trend"]["fields"] == ["f-a"]
    assert summary["wells_screened"] == 1
    assert summary["wells_excluded"] == 1
    assert summary["oil_bopd_at_cutoff"] == 10
    assert summary["oil_bbl_window"] == 910


@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        float("nan"),
        float("inf"),
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2024, 1, 1),
        np.datetime64("2024-01-01"),
        1 + 0j,
        " ",
    ],
)
def test_invalid_page_inputs_are_rejected(value):
    data = inputs()
    result = run_screen(data, config())
    args = dict(data=data, result=result, operator_no="op-a", sources=[])
    for name in ("top", "retrieved", *args):
        with pytest.raises((TypeError, ValueError), match=name):
            onepager.build_page(**{**args, name: value})

    data["wells"][0].update(production_basis="lease", field_key=value)
    with pytest.raises(ValueError, match="field_key"):
        _page("op-a", data, sources=[])


def test_page_limits_and_missing_fields():
    data = inputs()
    for record in data["wells"]:
        record["field_key"] = None
    result = run_screen(data, config())
    for top in (np.int32(1), np.int32(5)):
        page = onepager.build_page(data, result, "op-b", [], top=top)
        assert page["summary"]["fields"] == [(onepager.GAP, 2)]
        assert page["trend"]["fields"] == []
    for top in (True, None, 0, 6, 1.5, "1"):
        with pytest.raises((TypeError, ValueError), match="top"):
            onepager.build_page(data, result, "op-b", [], top=top)


def test_page_requires_screen_inputs_and_valid_source_metadata():
    data = inputs()
    args = dict(
        data=data, result=run_screen(data, config()), operator_no="op-a", sources=[]
    )
    for name in args:
        with pytest.raises((TypeError, ValueError), match=name):
            onepager.build_page(**{**args, name: None})
    with pytest.raises(TypeError, match="sources"):
        onepager.build_page(**{**args, "sources": ["file"]})
    with pytest.raises(ValueError, match="retrieved"):
        onepager.build_page(**args, retrieved="2024-02-30")
    assert (
        onepager.build_page(**args, retrieved="2024-02-29")["retrieved"] == "2024-02-29"
    )


@pytest.mark.parametrize("volume", [-310, float("nan"), float("inf"), True, "310"])
def test_missing_vintage_does_not_bypass_volume_checks(volume):
    data = inputs()
    extra = well("extra", [0] * 3, vintage=None)
    extra["production"][-1]["oil_bbl"] = volume
    data["wells"].append(extra)
    with pytest.raises((TypeError, ValueError), match="oil_bbl"):
        _page("op-a", data, sources=[])


def test_duplicate_month_on_excluded_well_is_rejected():
    data = inputs()
    record = well("a", [0, 0, 10], vintage=None)
    record["production"].append(record["production"][-1].copy())
    data["wells"][0] = record
    with pytest.raises(ValueError, match="duplicate production month"):
        _page("op-a", data, sources=[])


@pytest.mark.parametrize("key", ["field_key", "first_production_year"])
def test_missing_metadata_preserves_production(key):
    data = inputs()
    data["wells"][0] = well("a", [10] * 3)
    del data["wells"][0][key]
    page = _page("op-a", data, sources=[])
    assert page["summary"]["wells_excluded"] == 1
    assert page["summary"]["oil_bopd_at_cutoff"] == 10
    assert page["summary"]["oil_bbl_window"] == 910
    data["wells"][0]["production"][-1]["oil_bbl"] = 0
    assert _page("op-a", data, sources=[])["idle"][0]["zero_months"] == 1
    _page("op-b", data, sources=[])  # missing metadata on another operator


def test_idle_duration_is_separate_from_failed_prior_rate():
    data, policy = inputs(), config()
    data["wells"][0] = well("a", [2, 0, 0])
    policy["min_prior_rate_bopd"] = 5
    policy["thresholds"]["idle"] = 2
    page = _page("op-a", data, policy, sources=[])
    assert not page["candidates"][0]["signals"]["idle"]["triggered"]
    assert "2 ≥ 2; prior 2.0 < 5.0 bopd" in onepager.render_markdown(page)
    assert "2 ≥ 2; prior 2.0 &lt; 5.0 bopd" in onepager.render_html(page)


@pytest.mark.parametrize(
    "index,reason", [(1, "zero at cutoff, duration unknown"), (2, "cutoff oil unknown")]
)
def test_idle_reason_reflects_missing_production(index, reason):
    data = inputs()
    data["wells"][0] = well("a", [10, 10, 0])
    data["wells"][0]["production"][index]["oil_bbl"] = None
    page = _page("op-a", data, sources=[])
    for text in (onepager.render_markdown(page), onepager.render_html(page)):
        assert reason in text
        assert "not idle at cutoff" not in text


def test_zero_weight_trigger_still_counts_in_summary():
    data, policy = inputs(), config()
    data["wells"][0] = well("a", [1] * 3)
    data["wells"].pop()
    policy["min_peers"] = 1
    policy["weights"]["underperformance"] = 0
    page = _page("op-a", data, policy, sources=[])
    assert not page["candidates"][0]["candidate"]
    assert "| Wells at or over a threshold | 1 |" in onepager.render_markdown(page)


def test_zero_deficit_equals_zero_threshold_without_triggering():
    data, policy = inputs(), config()
    data["wells"][0] = well("a", [10] * 3)
    data["wells"].pop()
    policy["min_peers"] = 1
    policy["thresholds"]["underperformance"] = 0
    page = _page("op-a", data, policy, sources=[])
    assert page["summary"]["candidate_wells"] == 0
    for text in (onepager.render_markdown(page), onepager.render_html(page)):
        assert "0.00 = 0.00" in text and "positive excess required" in text


def test_window_counts_missing_months_only_for_well_basis_production():
    data = inputs()
    # One blank, one absent month, one reported zero. April is past the cutoff.
    data["wells"][0]["production"] = [
        {"month": "2024-01", "oil_bbl": None},
        {"month": "2024-03", "oil_bbl": 0},
        {"month": "2024-04", "oil_bbl": 31},
    ]
    data["wells"].append({**well("lease", [10] * 3), "production_basis": "lease"})
    page = _page("op-a", data, sources=[])
    for text in (onepager.render_markdown(page), onepager.render_html(page)):
        assert "0 bbl (2 of 3 well-months missing)" in text
        assert "0.0 bopd from 1 reporting well, 0 above zero" in text


def test_cutoff_and_trend_disclose_the_same_missing_wells():
    data = inputs()
    data["wells"][1]["production"][-1]["oil_bbl"] = None
    page = _page("op-b", data, sources=[])
    markdown = onepager.render_markdown(page)
    for text in (markdown, onepager.render_html(page)):
        assert "10.0 bopd from 1 reporting well, 1 above zero, 1 missing" in text
        assert "1,510 bbl (1 of 6 well-months missing)" in text
    assert "| Operator wells missing | 0 | 0 | 1 |" in markdown


def test_all_blank_oil_stays_unknown_in_every_month():
    data = inputs()
    for row in data["wells"][0]["production"]:
        row["oil_bbl"] = None
    page = _page("op-a", data, sources=[])
    markdown = onepager.render_markdown(page)
    for text in (markdown, onepager.render_html(page)):
        assert "not captured (3 of 3 well-months missing)" in text
        assert "not captured (1 well without data)" in text


def test_missing_trend_has_no_blank_month_cells():
    data = inputs()
    data["wells"][0]["production"] = []
    page = _page("op-a", data, sources=[])
    expected = "| Operator total, bopd | not captured | not captured | not captured |"
    assert expected in onepager.render_markdown(page)


def test_window_coverage_includes_months_before_the_displayed_trend():
    policy = config()
    policy["history_months"] = 13
    page = _page("op-a", inputs(), policy, sources=[])
    for text in (onepager.render_markdown(page), onepager.render_html(page)):
        assert "Oil, 2023-03 to 2024-03" in text
        assert "517 bbl (10 of 13 well-months missing)" in text
    assert len(page["trend"]["rows"]) == 12


def test_summary_figures_match_hand_calculation():
    page = _page()
    summary = page["summary"]
    assert page["operator_name"] == "OPERATOR BETA SYNTHETIC"
    assert summary["wells_in_extract"] == 4
    assert summary["wells_screened"] == 3
    assert summary["wells_excluded"] == 1
    assert summary["candidate_wells"] == 1
    assert summary["fields"] == [("BSEE:XX001", 3), ("BSEE:XX002", 1)]
    assert summary["oil_bopd_at_cutoff"] == pytest.approx(20 + 100 / 31)
    assert summary["wells_reporting_at_cutoff"] == 4
    assert summary["wells_producing_at_cutoff"] == 3
    assert summary["oil_bbl_window"] == 2230
    assert summary["rank"] == 2


def test_trend_compares_operator_with_other_operators_in_same_fields():
    trend = _page()["trend"]
    assert trend["fields"] == ["BSEE:XX001", "BSEE:XX002"]
    assert trend["peer_wells"] == 1 and trend["peer_operators"] == 1
    assert [row["peer_median_bopd"] for row in trend["rows"]] == [10, 5, 2]
    assert [row["operator_bopd"] for row in trend["rows"]][:2] == [30, 20]


def test_idle_wells_and_candidate_inputs():
    page = _page()
    assert page["idle"] == [
        {
            "well_key": "608000000004",
            "field_key": "BSEE:XX002",
            "last_positive_month": "2024-01",
            "prior_rate_bopd": 10,
            "zero_months": 2,
            "gap_before_zeros": False,
            "signal": "triggered",
        }
    ]
    assert [row["well_key"] for row in page["candidates"]] == [
        "608000000004",
        "608000000002",
        "608000000003",
    ]
    text = onepager.render_markdown(page)
    assert "2 ≥ 1; prior 10.0 bopd" in text
    assert "0.00 < 0.40; 10.0 vs 6.0, n=2" in text


def _gap_data(rows):
    """Operator 00007, one field: (api, month, product, volume) rows."""
    frame = []
    for api, month, product, volume in rows:
        row = dict.fromkeys(OGOR_COLUMN_NAMES, "")
        row.update(
            API_WELL_NUMBER=api,
            COMPLETION_NAME="S01",
            PRODUCTION_DATE=month,
            PRODUCT_CODE=product,
            MON_O_PROD_VOL=volume,
            OPERATOR_NUM="00007",
            SORT_NAME="OPERATOR GAP SYNTHETIC",
            BOEM_FIELD="XX009",
            FIRST_PROD_DATE="20200101",
        )
        frame.append(row)
    return screen_data_from_ogor(
        pd.DataFrame(frame),
        "2024-03",
        well_first_production_dates={row[0]: "20200101" for row in rows},
    )


def test_reporting_gap_before_zero_run_is_unknown_not_no_production():
    # 310 bbl in January, no February report, zero in March.
    data = _gap_data(
        [
            ("608000000071", "202401", "O", "310"),
            ("608000000071", "202403", "U", "0"),
        ]
    )
    page = _page("00007", data=data)
    (row,) = page["idle"]
    assert row["last_positive_month"] == "2024-01"
    assert row["prior_rate_bopd"] == 10
    assert row["zero_months"] is None and row["gap_before_zeros"]
    assert row["signal"] == "not evaluated"  # screen cannot count the run
    text = onepager.render_markdown(page)
    assert "not captured: unreported or blank month before the zeros" in text
    assert "no earlier production" not in text and "below threshold" not in text


def test_blank_cutoff_volume_is_listed_as_unknown():
    data = _gap_data(
        [
            ("608000000072", "202401", "O", "310"),
            ("608000000072", "202403", "O", ""),
        ]
    )
    page = _page("00007", data=data)
    assert page["idle"] == [] and page["unreported"] == ["608000000072"]
    assert "blank volume for 2024-03 (unknown, not zero): 608000000072" in (
        onepager.render_markdown(page)
    )


def test_every_registry_operator_renders_and_unknown_is_rejected():
    data = screen_data_from_ogor(read_ogor_csv(FIXTURE), "2024-03")
    for row in data["registry"]:
        page = _page(row["operator_no"], data=data)
        assert f"Operator {row['operator_no']}" in onepager.render_html(page)
    with pytest.raises(KeyError, match="not in the registry"):
        _page("99999", data=data)


def test_unscored_operator_is_not_ranked_or_counted():
    frame = read_ogor_csv(FIXTURE)
    page = _page(data=screen_data_from_ogor(frame, "2024-03"))
    assert page["summary"]["rank"] is None
    assert page["summary"]["operators_ranked"] == 0
    for render in (onepager.render_markdown, onepager.render_html):
        assert "not ranked: no evaluated wells" in render(page)

    # Only the idle well supplies a score. Its operator ranks first of one.
    data = screen_data_from_ogor(
        frame, "2024-03", well_first_production_dates={"608000000004": "20200101"}
    )
    assert "1 of 1 (score 2.00" in onepager.render_markdown(_page(data=data))


def test_operator_outside_size_band_is_shown_not_ranked():
    policy = config()
    policy["max_operator_wells"] = 3  # operator 00002 supplies 4 wells
    page = _page(policy=policy)
    assert page["summary"]["rank"] is None
    assert "not ranked: outside the 1–3 well size band" in onepager.render_markdown(
        page
    )


def test_cannot_tell_section_is_mandatory():
    for render in (onepager.render_html, onepager.render_markdown):
        assert list(inspect.signature(render).parameters) == ["page"]
    page = _page()
    page["limits"] = []
    for text in (onepager.render_html(page), onepager.render_markdown(page)):
        assert "What this data cannot tell you" in text
        for statement in onepager.CANNOT_TELL:
            assert statement in text.replace("&#x27;", "'")


def test_missing_values_render_as_explicit_gap_not_dash():
    page = _page("00001")
    html, markdown = onepager.render_html(page), onepager.render_markdown(page)
    for text in (html, markdown):
        assert "—" not in text and "None" not in text and "nan" not in text
        assert "Retrieved: not captured" in text
    page["summary"]["oil_bbl_window"] = None
    assert "| Oil, 2024-01 to 2024-03 | not captured |" in (
        onepager.render_markdown(page)
    )


def test_plain_language_self_contained_and_sourced():
    page = _page()
    html = onepager.render_html(page)
    lowered = (html + onepager.render_markdown(page)).lower()
    assert not [word for word in MARKETING if word in lowered]
    assert "<script" not in html and "<link" not in html and "<img" not in html
    assert not re.search(r"""(src|href)=["']?https?:""", html)
    assert onepager.OGOR_URL in html
    assert (
        "ogor_small_sample.csv: 19 rows, production months 2024-01 to 2024-04" in html
    )
    assert onepager.file_source(FIXTURE)["sha256"] in html
    assert "Screen cutoff 2024-03, lookback 3 months" in html


@pytest.mark.parametrize("suffix", ["md", "html"])
def test_golden_file(suffix):
    page = _page()
    text = (onepager.render_markdown if suffix == "md" else onepager.render_html)(page)
    path = GOLDEN / f"operator-00002.{suffix}"
    if os.environ.get("WED_UPDATE_GOLDEN") == "1":
        path.write_text(text, encoding="utf-8")
    assert text == path.read_text(encoding="utf-8")


def _stress_data():
    """Synthetic worst case: 24 wells, 8 fields, 12 months, 10 idle wells."""
    rows = []
    months = [f"2023{month:02d}" for month in range(4, 13)] + [
        "202401",
        "202402",
        "202403",
    ]
    for number in range(24):
        operator = "00009" if number < 16 else f"001{number:02d}"
        for index, month in enumerate(months):
            volume = 3100 - 40 * index * (number % 5)
            if number < 10 and index >= 9:
                volume = 0
            row = dict.fromkeys(OGOR_COLUMN_NAMES, "")
            row.update(
                API_WELL_NUMBER=f"6080000{number:05d}",
                COMPLETION_NAME="S01",
                PRODUCTION_DATE=month,
                PRODUCT_CODE="O",
                MON_O_PROD_VOL=str(volume),
                OPERATOR_NUM=operator,
                SORT_NAME=f"OPERATOR {operator} SYNTHETIC LONG NAME AS REPORTED",
                BOEM_FIELD=f"XX{number % 8:03d}",
                FIRST_PROD_DATE=f"{2010 + number % 10}0101",
            )
            rows.append(row)
    return screen_data_from_ogor(
        pd.DataFrame(rows),
        "2024-03",
        well_first_production_dates={
            f"6080000{n:05d}": f"{2010 + n % 10}0101" for n in range(24)
        },
    )


def _stress_policy():
    policy = config()
    policy["history_months"] = 12
    policy["max_operator_wells"] = 50
    policy["min_peers"] = 1
    return policy


def test_stress_case_holds_display_limits():
    page = _page("00009", data=_stress_data(), policy=_stress_policy())
    assert len(page["idle"]) == 10 and len(page["candidates"]) == 5
    text = onepager.render_markdown(page)
    assert "5 more idle wells are not shown." in text
    assert "and 4 more" in text  # fields beyond the first four


@pytest.mark.skipif(onepager.find_chrome() is None, reason="needs Chrome/Chromium")
@pytest.mark.parametrize("case", ["fixture", "stress"])
def test_html_prints_to_exactly_one_page(tmp_path, case):
    if case == "fixture":
        page = _page()
    else:
        sources = [
            {
                "file": f"ogora20{year}.csv",
                "sha256": "f" * 64,
                "rows": 60,
                "first_month": f"20{year}-01",
                "last_month": f"20{year}-12",
            }
            for year in range(10, 27)
        ]
        page = _page(
            "00009", data=_stress_data(), policy=_stress_policy(), sources=sources
        )
    html = tmp_path / "page.html"
    html.write_text(onepager.render_html(page), encoding="utf-8")
    assert onepager.render_pdf(html, tmp_path / "page.pdf") == 1


def test_command_line_writes_markdown_and_html(tmp_path):
    policy = tmp_path / "policy.json"
    policy.write_text('{"config": ' + __import__("json").dumps(config()) + "}")
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "worldenergydata.analysis.small_operator_screen.onepager",
            "--input",
            str(policy),
            "--ogor-csv",
            str(FIXTURE),
            "--operator",
            "00001",
            "--out-dir",
            str(tmp_path / "out"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    html = (tmp_path / "out" / "operator-00001.html").read_text()
    assert "OPERATOR ALPHA SYNTHETIC" in html
    assert (tmp_path / "out" / "operator-00001.md").exists()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux Unix-domain socket limit")
def test_print_under_long_runner_temp_path(tmp_path, monkeypatch):
    """Exercise Chrome's temporary socket constraint without requiring Chrome."""
    root = tmp_path / ("runner-" + "x" * 80)
    root.mkdir()
    monkeypatch.setenv("TMPDIR", str(root))
    monkeypatch.setattr(onepager.tempfile, "tempdir", str(root))
    printer = tmp_path / "print-stub"
    printer.write_text(
        f"#!{sys.executable}\n"
        """
import os
import sys
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas

def option(prefix):
    return next(arg.split("=", 1)[1] for arg in sys.argv if arg.startswith(prefix))

profile = Path(option("--user-data-dir="))
scratch = Path(os.environ["TMPDIR"])
assert scratch.resolve().is_relative_to(profile.parent)
assert "--no-pdf-header-footer" in sys.argv
directory = scratch / ".com.google.Chrome.scoped_dir.123456"
directory.mkdir()
socket_path = directory / "SingletonSocket"
assert len(os.fsencode(socket_path)) < 108
socket_path.touch()
pdf = Canvas(option("--print-to-pdf="))
pdf.drawString(20, 20, "Synthetic print")
pdf.showPage()
pdf.save()
""",
        encoding="utf-8",
    )
    printer.chmod(0o700)
    html = tmp_path / "page.html"
    html.write_text("Synthetic", encoding="utf-8")
    assert onepager.render_pdf(html, tmp_path / "page.pdf", str(printer)) == 1
    assert os.environ["TMPDIR"] == str(root)
