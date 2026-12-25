"""Unused and misspelled workflow and command inputs (PRO-103, worldenergydata #2506).

Each case ran without a message on main: a misspelled key fell back to a
default, a switch changed nothing, or a command option was accepted and not
used. Each must now be refused with a message that names the key or option.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pandas as pd
import pytest
import yaml
from typer.testing import CliRunner

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = yaml.safe_load((ROOT / "docs/registry/workflows.yaml").read_text())


def _row(workflow_id):
    return next(r for r in REGISTRY["workflows"] if r["id"] == workflow_id)


def _run(tmp_path, workflow_id, change):
    """Run a registry example from a copy, as test_durable_workflows does."""
    from worldenergydata.engine import engine

    row = _row(workflow_id)
    source = ROOT / Path(row["input"]).parent
    inputs = [p.relative_to(ROOT) for p in source.iterdir() if p.is_file()]
    inputs.extend(Path(p) for p in row.get("data_source", {}).get("fixtures", []))
    for rel in dict.fromkeys(inputs):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)
    input_path = tmp_path / row["input"]
    cfg = yaml.safe_load(input_path.read_text())
    change(cfg)
    input_path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return engine(inputfile=str(input_path)), input_path.parent


def _set(path, value):
    def change(cfg):
        target = cfg
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return change


def _rename(section, old, new):
    def change(cfg):
        block = cfg[section] if section else cfg
        block[new] = block.pop(old)

    return change


REFUSED = {
    # The NPV fell back to the 0.10 default discount rate.
    "fieldecon cashflow.discount_rat": (
        "fieldecon-field-npv",
        _rename("cashflow", "discount_rate", "discount_rat"),
        "discount_rat",
    ),
    # The sensitivity matrix fell back to the 0.10 default and annual periods.
    "fieldecon top-level cashflw": (
        "fieldecon-npv-sensitivity",
        _rename(None, "cashflow", "cashflw"),
        "cashflw",
    ),
    # Review of #2508: a capitalised or hyphenated section was exempt as an engine key.
    "fieldecon top-level Cashflow": (
        "fieldecon-npv-sensitivity",
        _rename(None, "cashflow", "Cashflow"),
        "Cashflow",
    ),
    "fieldecon top-level cash-flow": (
        "fieldecon-npv-sensitivity",
        _rename(None, "cashflow", "cash-flow"),
        "cash-flow",
    ),
    "fieldecon sensitivity.oil_prices": (
        "fieldecon-npv-sensitivity",
        _set(("sensitivity", "oil_prices"), 70.0),
        "oil_prices",
    ),
    "production_forecast cases[0].economic_limt": (
        "production-forecast-arps",
        _set(("cases", 0, "economic_limt"), 50),
        "economic_limt",
    ),
    # The benchmark report was written with flag false.
    "cost analysis.flag false": (
        "cost-disclosure-benchmark",
        _set(("analysis", "flag"), False),
        "analysis.flag",
    ),
    "cost report.report_dat": (
        "cost-disclosure-benchmark",
        _set(("report", "report_dat"), "2026-10-21"),
        "report_dat",
    ),
    # The field summary was written with enabled false.
    "sodir analysis.enabled false": (
        "sodir-field-summary",
        _set(("analysis", "enabled"), False),
        "analysis.enabled",
    ),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_workflow_input_is_refused(case, tmp_path):
    workflow_id, change, name = REFUSED[case]
    with pytest.raises(ValueError, match=name.split(".")[-1]):
        _run(tmp_path, workflow_id, change)


def test_forecast_months_sets_the_written_forecast(tmp_path):
    # forecast_months set the length of a table that was then discarded.
    _, folder = _run(
        tmp_path, "production-forecast-arps", _set(("cases", 0, "forecast_months"), 6)
    )
    forecast = pd.read_csv(folder / "outputs" / "production_forecast_arps_forecast.csv")
    lengths = forecast.groupby("case_id").size().to_dict()
    assert lengths == {"exponential": 6, "hyperbolic": 24}


def test_example_workflows_still_run(tmp_path):
    for workflow_id in (
        "fieldecon-field-npv",
        "production-forecast-arps",
        "cost-disclosure-benchmark",
    ):
        cfg, _ = _run(tmp_path / workflow_id, workflow_id, lambda cfg: None)
        assert cfg is not None


COMMANDS = {
    # --type and --region looked like filters of a result that was never made.
    "marine-safety analyze --type": (
        ["marine-safety", "analyze", "--type", "collision"],
        "--type",
    ),
    "marine-safety scrape maib --start-year": (
        ["marine-safety", "scrape", "maib", "--start-year", "2020"],
        "--start-year",
    ),
    "marine-safety scrape ntsb --output": (
        ["marine-safety", "scrape", "ntsb", "--output", "x.json"],
        "--output",
    ),
    "metocean fetch ndbc --params": (
        ["metocean", "fetch", "ndbc", "41001", "--params", "all"],
        "--params",
    ),
    "metocean fetch coops --datum": (
        ["metocean", "fetch", "coops", "8761724", "--datum", "NAVD"],
        "--datum",
    ),
    "metocean fetch open-meteo --params": (
        ["metocean", "fetch", "open-meteo", "28.5,-88.5", "--params", "wave"],
        "--params",
    ),
    "vessel-hull-models list --type": (
        ["vessel-hull-models", "list", "--type", "crane_vessel"],
        "--type",
    ),
    "marine-safety db migrate --target-version": (
        ["marine-safety", "db", "migrate", "--target-version", "5"],
        "--target-version",
    ),
}


@pytest.mark.parametrize("case", sorted(COMMANDS))
def test_unused_command_option_is_refused(case):
    from worldenergydata.cli.main import app

    args, flag = COMMANDS[case]
    result = CliRunner().invoke(app, args, env={"NO_COLOR": "1", "COLUMNS": "200"})
    assert result.exit_code == 2, result.output
    # Rich may colour and wrap the message inside a box; compare the words.
    text = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    text = " ".join(re.sub(r"[│╭╮╰╯─]", " ", text).split())
    assert f"{flag} is not used" in text, text
