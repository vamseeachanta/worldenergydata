"""Public register integration and small, hand-checkable field forecasts."""

import csv
from dataclasses import replace
from io import StringIO
from math import exp, log
from pathlib import Path
from statistics import median

import pytest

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
