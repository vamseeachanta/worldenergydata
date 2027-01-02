"""Reconcile the drilling feasibility memo with the public INCINV snapshot."""

import csv
import json
from decimal import Decimal
from pathlib import Path

from worldenergydata.bsee.analysis.intervention_hse.patterns import MIN_CELL_SIZE

REPORTS = Path(__file__).resolve().parents[3] / "reports/hse"
MEMO = REPORTS / "drilling-hse-patterns-2026-10-22.md"
STATS = REPORTS / "drilling-hse-patterns-2026-10-22-stats.json"


def test_drilling_population_and_cell_limits():
    source = REPORTS / "drilling-hse-patterns-2026-07-05.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    stats = json.loads(STATS.read_text(encoding="utf-8"))
    assert data["status"] == "evaluated"
    assert stats["source"] == source.name
    manifest = json.loads(
        (REPORTS / "incinv-manifest.json").read_text(encoding="utf-8")
    )
    assert data["source"] == manifest
    assert data["source_file"] == "mv_acc_investigations.txt"
    raw = next(f for f in manifest["files"] if f["file"] == data["source_file"])
    assert stats["investigation_text_sha256"] == raw["sha256"]
    assert "source_sha256" not in stats
    assert stats["downloaded_at"] == raw["downloaded_at"]
    assert stats["incinv_records"] == data["incinv_total_records"] == 2027
    with (REPORTS / "drilling-phase-values.csv").open(encoding="utf-8") as stream:
        phases = {k: int(v) for k, v in list(csv.reader(stream))[1:]}
    assert phases == data["drill_subactivity_distribution"]
    assert sum(phases.values()) == stats["drill_records"] == data["drill_total"] == 85
    codes = {"well_control", "drilling_operations", "well_completion"}
    assert stats["observed_subactivities"] == {
        k: phases[k] for k in codes & phases.keys()
    }
    assert "well_completion" not in phases
    assert (
        sum(stats["observed_subactivities"].values()) == stats["selected_records"] == 74
    )
    assert phases["drilling_operations"] < 2 * MIN_CELL_SIZE
    with (REPORTS / "drilling-year-values.csv").open(encoding="utf-8") as stream:
        years = {k: int(v) for k, v in list(csv.reader(stream))[1:]}
    assert years == data["drill_by_year"]
    assert sum(years.values()) == stats["drill_records"]
    assert sum(years[str(y)] for y in range(2017, 2025)) < MIN_CELL_SIZE


def test_drilling_reports_explain_investigation_coverage():
    for path in (MEMO, MEMO.with_suffix(".html")):
        report = path.read_text(encoding="utf-8")
        assert "BSEE investigates only some incidents" in report
        assert "FY2007" not in report


def test_drilling_memo_withholds_inference():
    memo = MEMO.read_text(encoding="utf-8")
    stats = json.loads(STATS.read_text(encoding="utf-8"), parse_float=Decimal)
    assert STATS.name in memo
    assert f"Data as of: {stats['downloaded_at'][:10]}" in memo
    for code, count in stats["observed_subactivities"].items():
        assert f"| `{code}` | {count} |" in memo
        assert count >= MIN_CELL_SIZE
    assert f"{stats['selected_records']} candidate records" in memo
    assert stats["minimum_cell"] == MIN_CELL_SIZE
    assert stats["war_join"] == "not_evaluated"
    assert set(stats["patterns"]) == {"d1", "d2", "d3", "d4"}
    assert stats["p_threshold"] == Decimal("0.05") / len(stats["patterns"])
    assert f"p < {stats['p_threshold']}" in memo
    for key, result in stats["patterns"].items():
        assert f"| {key} |" in memo
        assert result["status"] == "not_testable"
        assert result["p_value"] is None
        assert result["reason"] in memo


def test_html_explains_each_untestable_comparison():
    page = MEMO.with_suffix(".html").read_text(encoding="utf-8")
    stats = json.loads(STATS.read_text(encoding="utf-8"))
    assert f"{stats['selected_records']} candidate records" in page
    assert stats["downloaded_at"][:10] in page
    assert Path(stats["source"]).with_suffix(".html").name in page
    for result in stats["patterns"].values():
        assert result["reason"] in page
