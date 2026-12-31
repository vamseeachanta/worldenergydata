"""Public register integration and small, hand-checkable field forecasts."""

import csv
from dataclasses import replace
from datetime import datetime, timedelta
from io import StringIO
from math import exp, log
from pathlib import Path
from shutil import copyfile
from statistics import median

import numpy as np
import pytest

from worldenergydata.cost.calibration import field_register
from worldenergydata.cost.calibration.capex_estimator import fit_log_cost
from worldenergydata.cost.calibration.field_development import (
    backtest,
    forecast,
    score,
)
from worldenergydata.cost.calibration.field_register import (
    cost_basis,
    load_register,
    write_table,
)
from worldenergydata.cost.calibration.field_report import report


@pytest.fixture(scope="module")
def fields():
    return load_register()


def test_register_keeps_one_row_and_separate_money_years(fields):
    by_name = {p.name: p for p in fields}
    assert len(by_name) == len(fields) == 80
    assert sum(p.sanction is not None for p in fields) == 67
    assert sum(p.actual is not None for p in fields) == 3
    kraken = by_name["Kraken"]
    assert (kraken.sanction.year, kraken.actual.year) == (2013, 2017)
    assert kraken.cost == pytest.approx(3517.16713428)
    assert kraken.actual.usd_mm_2026 == pytest.approx(3130.45449267)
    assert kraken.host == "fpso"
    assert by_name["Ballymore"].host == "semi"
    assert by_name["Coral North FLNG"].host == "flng"
    assert by_name["Tamar (Phase 1)"].sanction.year == 2011
    assert by_name["Greater Enfield"].sanction.nominal == 1900
    assert by_name["Greater Enfield"].cost is not None
    assert by_name["Liza Phase 2"].basis == "gross"
    assert (
        cost_basis("Liza Phase 2", "gross lease capitalization for the Liza Unity FPSO")
        == "lease"
    )
    assert replace(kraken, basis="net").cost is None
    assert replace(kraken, basis="lease").cost is None
    assert by_name["Balder X / Balder Future"].cost is None
    for name in ("Mariner", "Kaskida", "Jubilee Phase 1", "West Nile Delta"):
        assert by_name[name].sanction and by_name[name].cost is None
        assert by_name[name].exclusion


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("operator net share of gross project cost", "net"),
        ("gross FPSO lease value", "lease"),
        ("gross project cost at FID, operator net share only", "net"),
        ("gross charter hire", "lease"),
        ("contract award", "unknown"),
        ("gross project cost at FID", "gross"),
    ],
)
def test_cost_basis_fails_closed(description, expected):
    assert cost_basis("Example", description) == expected


@pytest.fixture
def line(fields):
    # Distinct projects with log(C) = 1 + 0.1*log(depth) + 0.5*log(volume).
    example = next(p for p in fields if p.name == "Kraken")
    return [
        replace(
            example,
            name=f"field-{i}",
            depth_m=i,
            volume_mmboe=10 + (7 * i % 17),
            sanction=replace(
                example.sanction,
                usd_mm_2026=exp(1 + 0.1 * log(i) + 0.5 * log(10 + (7 * i % 17))),
            ),
        )
        for i in range(1, 17)
    ]


def test_hand_calculated_forecasts_and_ranges(line):
    result = forecast(line, 6, 20)
    assert result.concepts == ("new_host_fpso",)
    assert result.years == 4
    assert result.ranges["per_boe"].estimate == pytest.approx(
        20 * median(p.cost / p.volume_mmboe for p in line)
    )
    assert result.ranges["by_type"].estimate == median(p.cost for p in line)
    expected = exp(1 + 0.1 * log(6) + 0.5 * log(20))
    fit = result.ranges["regression"]
    assert (fit.lower, fit.estimate, fit.upper) == pytest.approx([expected] * 3)
    assert result == forecast(list(reversed(line)), 6, 20)


def test_no_extrapolation_or_fabricated_range(line):
    with pytest.raises(ValueError, match="depth_m.*volume_mmboe"):
        forecast(line, 0, 1e6)
    with pytest.raises(ValueError, match="volume_mmboe"):
        forecast(line, 8, float("nan"))
    with pytest.raises(ValueError, match="calibration"):
        forecast(line[:4], 2, 18)


def test_whole_project_removed_from_fit_ranking_and_calibration(line):
    target = line[6]
    original = backtest(line)[6]
    assert original.forecast is not None
    # A second version of this same project must never be a training peer.
    other = replace(
        target,
        concept="subsea_tieback",
        first_oil=2028,
        sanction=replace(target.sanction, usd_mm_2026=1e8),
    )
    changed = line[:6] + [other] + line[7:]
    assert backtest(changed)[6].forecast == original.forecast
    with pytest.raises(ValueError, match="duplicate"):
        backtest(line + [other])


def test_time_split_has_no_future_labels_or_schedule(line):
    target = replace(line[6], fid=2021, name="future")
    expected = forecast(line, target.depth_m, target.volume_mmboe)
    later = replace(line[3], fid=2020, name="later")
    trials = backtest(line + [later, target], cutoff=2020)
    assert [t.project.name for t in trials] == ["later", "future"]
    assert trials[1].forecast == expected
    started_later = [replace(p, first_oil=2022) for p in line]
    censored = backtest(started_later + [target], cutoff=2020)[0].forecast
    assert censored.years is None and censored.schedule_count == 0
    # An older FID with a later cost statement cannot enter the fit either.
    delayed = replace(later, fid=2018, sanction=replace(later.sanction, year=2021))
    assert backtest(line + [delayed, target], cutoff=2020)[0].forecast == expected


def test_scoring_counts_abstentions_and_uses_observed_denominator(line):
    trials = backtest(line)
    assert "depth_m" in trials[0].reason and trials[0].forecast is None
    held = trials[6]
    doubled = replace(
        held.project,
        sanction=replace(held.project.sanction, usd_mm_2026=2 * held.project.cost),
    )
    metrics = score([trials[0], replace(held, project=doubled)])
    assert (metrics["scored"], metrics["total"]) == (1, 2)
    assert metrics["regression"]["median_ape"] == pytest.approx(0.5)
    assert metrics["regression"]["coverage"] == 0
    assert metrics["regression"]["failures"] == 1
    assert metrics["nearest"] == metrics["frequency"] == (1, 1)
    assert score([])["regression"]["coverage"] is None


def test_report_reproduces_register_insights_and_both_holdouts(fields):
    text = report(fields)
    assert "USD/boe" in text and "Jubilee Phase 1" in text and "Kraken" in text
    assert "Tiebacks" in text and "Over $5bn" in text
    assert "BM-C-33" in text and "depth_m" in text
    assert "2020+" in text and "Whole project" in text
    assert "Continual improvement" in text
    assert (
        "| Whole project | 17/21 | 17.1% / 88.2% | 22.0% / 82.4% | 19.9% / 82.4%"
        in text
    )
    assert "| 2020+ | 3/5 | 55.2% / 33.3% | 59.6% / 33.3% | 20.3% / 66.7%" in text
    assert text == Path("docs/modules/cost/FIELD_DEVELOPMENT.md").read_text(
        encoding="utf-8"
    )


def test_table_exports_sources_unknowns_and_gross_only_labels(fields):
    output = StringIO()
    write_table(fields, output)
    rows = {r["name"]: r for r in csv.DictReader(StringIO(output.getvalue()))}
    assert len(rows) == len(fields)
    assert rows["Kaskida"]["model_cost_usd_mm_2026"] == ""
    assert rows["Kaskida"]["sanction_nominal"] == "5000.0"
    assert rows["Kraken"]["actual_year"] == "2017"
    assert rows["Kraken"]["source_url"].startswith("https://")
    assert rows["Kraken"]["volume_mmboe"] == "137.0"
    assert rows["Bonga North"]["basis"] == "unknown"
    assert rows["Gorgon (incl. Jansz-Io)"]["volume_mmboe"] == ""


def test_three_neighbour_vote_beats_nearest_and_frequency_is_independent(line):
    # The three closest projects vote spar, tieback, tieback. The larger
    # training population consists mainly of FPSOs. The type median must use
    # the vote, while unseen types cannot appear in the predictions.
    line[6] = replace(line[6], concept="new_host_spar")
    line[7] = replace(line[7], concept="subsea_tieback", volume_mmboe=24)
    line[8] = replace(line[8], concept="subsea_tieback", volume_mmboe=25)
    result = forecast(line, 7, 25)
    assert result.concepts == ("subsea_tieback", "new_host_spar", "new_host_fpso")
    assert result.frequency == ("new_host_fpso", "subsea_tieback", "new_host_spar")
    assert result.ranges["by_type"].estimate == median([line[7].cost, line[8].cost])


def test_baseline_calibration_uses_only_inner_in_range_residuals(line):
    errors = []
    for held in line:
        peers = [p for p in line if p != held]
        volumes = [p.volume_mmboe for p in peers]
        if 1 < held.depth_m < 16 and min(volumes) <= held.volume_mmboe <= max(volumes):
            center = median(p.cost / p.volume_mmboe for p in peers)
            errors.append(abs(log(held.cost / (center * held.volume_mmboe))))
    assert len(errors) == 12
    # ceil(0.8 * (12 + 1)) is 11, counting from one.
    factor = exp(sorted(errors)[10])
    result = forecast(line, 8, 15)
    assert result.calibration_count == 12
    estimate = result.ranges["per_boe"]
    assert estimate.upper == pytest.approx(estimate.estimate * factor)
    assert estimate.lower == pytest.approx(estimate.estimate / factor)


def test_optional_register_integers(tmp_path, monkeypatch):
    source = field_register.CURATED
    filename = field_register.SANCTIONED_CSV
    with (source / filename).open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    by_name = {row["PROJECT"]: row for row in rows}
    by_name["Bonga North"]["FID_YEAR"] = ""
    by_name["Kraken"].update(FIRST_OIL_YEAR="2017.0", WELL_COUNT="25.0")
    for row in rows:
        row["PEAK_PRODUCTION_BOEPD"] = ""
    with (tmp_path / filename).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for sidecar in (field_register.TIMESERIES_CSV, "sanctioned_project_cost_years.csv"):
        copyfile(source / sidecar, tmp_path / sidecar)
    monkeypatch.setattr(field_register, "CURATED", tmp_path)
    loaded = {p.name: p for p in load_register()}
    assert all(p.peak_boepd is None for p in loaded.values())
    assert loaded["Bonga North"].fid is loaded["Bonga North"].lead_years is None
    assert (loaded["Kraken"].lead_years, loaded["Kraken"].wells) == (4, 25)


def test_missing_fid_never_enters_time_split(fields):
    undated = [replace(p, fid=None) for p in fields]
    assert backtest(undated, cutoff=np.int32(2020)) == []
    with pytest.raises(ValueError, match="no comparable"):
        forecast(undated, 1500, 300, cutoff=2020)
    assert "fits on 0 projects" in report(undated)
    assert len(backtest(undated)) == 21


@pytest.mark.parametrize("only_fpso", [False, True])
def test_report_without_start_dates(fields, only_fpso):
    rows = [
        (
            replace(p, first_oil=None)
            if not only_fpso or p.concept == "new_host_fpso"
            else p
        )
        for p in fields
    ]
    text = report(rows)
    assert "No schedule evidence is available for `new_host_fpso`" in text
    assert ("The median was" in text) == only_fpso
    status = "was" if only_fpso else "is unavailable"
    for label in ("Whole project", "2020+"):
        assert f"- {label} median absolute schedule error {status}" in text
    assert "16.64 USD/boe" in text


def test_no_project_evidence():
    text = report([])
    assert "No schedule evidence" in text
    assert "No comparable forecasts" in text
    assert "Ballymore" not in text


def test_zero_sanction_preserves_amounts_without_percentage(fields):
    rows = [
        (
            replace(
                p,
                sanction=replace(p.sanction, usd_mm_2026=0, nominal=0),
                exclusion="no positive USD sanction",
            )
            if p.name == "Kraken"
            else p
        )
        for p in fields
    ]
    assert "| Kraken | 0 (2013) | 3,130 (2017) | — |" in report(rows)


def test_claims_follow_evidence(fields):
    rows = [
        replace(p, depth_m=None) if p.name == "Ballymore" else p
        for p in fields
        if not p.name.startswith(("Jubilee", "Kraken", "Balder"))
    ]
    text = report(rows)
    assert "No tiebacks were scored" in text
    assert not any(
        name in text for name in ("Ballymore", "Jubilee", "Kraken", "Balder")
    )


def test_atlanta_approval_precedes_charter_option(fields):
    project = next(p for p in fields if p.name.startswith("Atlanta "))
    assert project.basis == "inferred gross"
    assert project.sanction.nominal == 1200 and project.cost is not None
    assert project.volume_mmboe is None
    assert sum(p.cost is not None for p in fields) == 49
    assert sum(p.exclusion == "different stage or programme" for p in fields) == 4
    assert cost_basis(project.name, "gross FPSO charter hire") == "lease"


INVALID_NUMBERS = (
    True,
    np.nan,
    np.bool_(True),
    np.ma.masked,
    np.inf,
    None,
    np.timedelta64(6, "D"),
    timedelta(days=6),
    np.datetime64("2020-01-01"),
    datetime(2020, 1, 1),
    6 + 0j,
    np.complex128(6),
    "bad",
)


def test_forecast_inputs_and_time_cutoff(line):
    for value in INVALID_NUMBERS:
        with pytest.raises(ValueError, match="depth_m"):
            forecast(line, value, 20)
        with pytest.raises(ValueError, match="volume_mmboe"):
            forecast(line, 6, value)
        with pytest.raises(ValueError, match="cutoff"):
            forecast(line, 6, 20, cutoff=value)
        with pytest.raises(ValueError, match="cutoff"):
            backtest(line, cutoff=value)
    assert forecast(line, np.int32(6), np.int32(20), cutoff=np.int32(2020)) == forecast(
        line, 6, 20
    )


def test_log_fit_rejects_invalid_data_before_coercion():
    features = np.arange(3, dtype=np.int32).reshape(-1, 1)
    for value in INVALID_NUMBERS:
        with pytest.raises(ValueError, match="amount"):
            fit_log_cost(features, [1, value, 3])
        with pytest.raises(ValueError, match="feature"):
            fit_log_cost(np.array([[1], [value], [3]], dtype=object), [1, 2, 3])
        with pytest.raises(ValueError, match="degree"):
            fit_log_cost(features, [1, 2, 3], degree=value)


def test_invalid_dates_and_amounts_cannot_reach_a_report(line):
    for bad in INVALID_NUMBERS:
        with pytest.raises(ValueError, match="actual"):
            report([replace(line[0], actual=replace(line[0].actual, usd_mm_2026=bad))])
        if bad is None:  # Missing dates are allowed.
            continue
        with pytest.raises(ValueError, match="fid"):
            backtest([replace(line[0], fid=bad)], cutoff=2020)
        with pytest.raises(ValueError, match="first_oil"):
            _ = replace(line[0], first_oil=bad).lead_years


@pytest.mark.parametrize("key", ["fid", "first_oil"])
def test_missing_year_does_not_hide_an_invalid_other_year(line, key):
    undated = replace(line[0], fid=None, first_oil=None)
    assert replace(undated, **{key: np.int32(2017)}).lead_years is None
    for bad in INVALID_NUMBERS:
        if bad is not None:
            with pytest.raises(ValueError, match=key):
                _ = replace(undated, **{key: bad}).lead_years


def test_blank_measurement_columns_and_invalid_register_number(monkeypatch):
    rows = field_register.build_projects(
        field_register.CURATED / field_register.SANCTIONED_CSV,
        field_register.CURATED / field_register.TIMESERIES_CSV,
        field_register.CURATED / "sanctioned_project_cost_years.csv",
    )
    monkeypatch.setattr(field_register, "build_projects", lambda *args: rows)
    for row in rows:
        row.update(FIRST_OIL_YEAR="", WATER_DEPTH_M="", WELL_COUNT="")
    text = report(load_register())
    assert "No forecast is available" in text
    assert "No schedule evidence" in text
    for invalid in ("NaN", "inf", "bad", "1j", "True"):
        rows[0]["WATER_DEPTH_M"] = invalid
        with pytest.raises(ValueError):
            load_register()
