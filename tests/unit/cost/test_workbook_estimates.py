"""Synthetic estimator evidence stays separate from workbook assumptions."""

import json
from dataclasses import asdict

import numpy as np
import pytest

from worldenergydata.cost.calibration.capex_estimator import CapexEstimator
from worldenergydata.cost.workbook_reconciliation import (
    integration,
    render_report,
    write_outputs,
)

from .test_capex_estimator import corpus, policy
from .test_capex_estimator_dataset import DAY, snapshot


@pytest.fixture
def result():
    return dict(
        inventory={"workbooks": {}},
        projects=[],
        comparisons=[],
        upstream={"estimator": {"status": "NOT_EVALUATED", "reason": "unavailable"}},
        v30_status="NOT_EVALUATED",
        v50_status="NOT_EVALUATED",
    )


def test_backtests_show_first_middle_and_last_holdouts(result):
    model = CapexEstimator(corpus()[:-1], policy(), DAY)
    estimate = model.predict(snapshot("target<&"))
    result["estimates"] = [asdict(estimate)]
    html = render_report(result)
    assert "target&lt;&amp;" in html and "target<&" not in html
    assert "USD million" in html and "total_project" in html
    assert estimate.model_hash in html and DAY.isoformat() in html
    result.pop("estimates")
    integration.attach_estimator(result, model, [snapshot("target<&")])
    assert result["upstream"]["estimator"]["status"] == "modeled"
    assert result["estimates"] == [asdict(estimate)]
    # exp(1 + x/10) for x = 1, 8, 15, rounded to one decimal.
    for project, cost in (("p01", "3.0"), ("p08", "6.0"), ("p15", "12.2")):
        assert (
            f"<td>{project}</td><td>modeled</td><td>{cost}</td><td>{cost}</td>" in html
        )


def test_estimator_outputs_keep_failed_folds_and_missing_features(result, tmp_path):
    model = CapexEstimator(corpus()[:3], policy(), DAY)
    targets = [snapshot(), snapshot("empty", features={})]
    integration.attach_estimator(result, model, targets)
    write_outputs(result, tmp_path)
    saved = json.loads((tmp_path / "fdas_reconciliation.json").read_text())
    failed, empty = saved["estimates"]
    assert failed["estimate"] is None and len(failed["backtests"]) == 3
    assert empty["backtests"] == [] and saved["comparisons"] == []
    assert saved["upstream"]["estimator"]["status"] == "NOT_EVALUATED"
    html = (tmp_path / "fdas_reconciliation.html").read_text()
    assert html == render_report(saved)
    assert "insufficient calibration projects" in html and empty["reason"] in html
    assert "unavailable" not in html and "<td>0.0</td>" not in html


def test_estimator_rejects_invalid_requests_without_partial_updates(result):
    model = CapexEstimator([], policy(), DAY)
    for bad in (
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.int32(1),
        np.timedelta64(1, "D"),
        np.datetime64("NaT"),
        1j,
        "bad",
    ):
        for args in (
            (bad, model, [snapshot()]),
            (result, bad, [snapshot()]),
            (result, model, bad),
            (result, model, [snapshot(), bad]),
        ):
            with pytest.raises(ValueError):
                integration.attach_estimator(*args)
    for targets in ([], [snapshot(), snapshot()]):
        with pytest.raises(ValueError):
            integration.attach_estimator(result, model, targets)
    assert "estimates" not in result


def test_modeled_costs_require_finite_numbers(result):
    estimate = asdict(CapexEstimator(corpus(), policy(), DAY).predict(snapshot()))
    result["estimates"] = [estimate]
    for bad in (None, True, np.nan, "oops"):
        estimate["backtests"][-1]["observed"] = bad
        with pytest.raises(ValueError):
            render_report(result)
    estimate["backtests"][-1]["observed"] = np.int32(7)
    assert "<td>7.0</td>" in render_report(result)
