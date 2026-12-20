"""PRO-123: safety analysis reports show missing results as such.

A metric that is absent or NaN must not read as 0, '0.0%' or 'nan', and a
summary that leaves incidents out must say how many. Synthetic inputs only.
"""

from __future__ import annotations

import math

import pandas as pd

from worldenergydata.safety_analysis.core.models import CorrelationResult
from worldenergydata.safety_analysis.reports.classification_report import (
    ClassificationReport,
)
from worldenergydata.safety_analysis.reports.correlation_report import (
    CorrelationReport,
)
from worldenergydata.safety_analysis.reports.incident_report import IncidentReport


def _stats(report) -> dict[str, str]:
    return {stat.label: stat.value for stat in report.summary_stats}


# ---------------------------------------------------------------------------
# reports/classification_report.py
# ---------------------------------------------------------------------------


def test_missing_accuracy_is_not_reported_as_zero_percent():
    report = ClassificationReport.from_evaluation({"confusion_matrix": [[1]]})
    assert _stats(report)["Accuracy"] != "0.0%"
    assert _stats(report)["Accuracy"] == "NOT_EVALUATED"


def test_nan_and_missing_weighted_metrics_are_not_nan_or_zero():
    report = ClassificationReport.from_evaluation(
        {
            "accuracy": float("nan"),
            "classification_report": {"weighted avg": {"f1-score": 0.8}},
        }
    )
    stats = _stats(report)
    assert stats["Accuracy"] == "NOT_EVALUATED"
    assert stats["Weighted F1"] == "0.800"
    assert stats["Weighted Precision"] == "NOT_EVALUATED"
    assert stats["Weighted Recall"] == "NOT_EVALUATED"


def test_missing_per_class_metric_is_not_drawn_as_zero_bar():
    report = ClassificationReport.from_evaluation(
        {
            "accuracy": 0.9,
            "class_labels": ["a"],
            "classification_report": {"a": {"precision": 0.7}},
        }
    )
    figure = next(s.figure for s in report.sections if s.title == "Per-Class Metrics")
    recall = next(trace for trace in figure.data if trace.name == "Recall")
    assert list(recall.y) == [None]


# ---------------------------------------------------------------------------
# reports/incident_report.py
# ---------------------------------------------------------------------------


def test_severity_cards_state_incidents_without_recorded_severity():
    df = pd.DataFrame(
        {
            "asset_id": ["A", "B", "C", "D"],
            "occurred_at": pd.to_datetime(
                ["2024-01-05", "2024-01-10", "2024-01-15", "2024-01-20"]
            ),
            "actual_severity": ["minor", None, "severe", None],
        }
    )
    stats = _stats(IncidentReport.from_dataframe(df))
    assert stats["Total Incidents"] == "4"
    shown = sum(
        int(value.replace(",", ""))
        for label, value in stats.items()
        if label in {"Minor", "Severe"}
    )
    assert shown == 2
    # Since #2511 the incidents without a severity are a group of their own;
    # the card names it instead of leaving them out or printing "Nan".
    assert stats["Severity Not Recorded"] == "2"
    assert "Nan" not in stats
    assert (
        sum(int(v.replace(",", "")) for k, v in stats.items() if k != "Total Incidents")
        == 4
    )


# ---------------------------------------------------------------------------
# reports/correlation_report.py
# ---------------------------------------------------------------------------


def test_nan_peak_correlation_is_not_reported_as_strongest_or_nan():
    results = [
        CorrelationResult(
            asset_id="NAN",
            lag_values=[0],
            correlation_values=[math.nan],
            peak_correlation=math.nan,
            peak_lag=0,
        ),
        CorrelationResult(
            asset_id="OK",
            lag_values=[0, 1],
            correlation_values=[0.2, 0.6],
            peak_correlation=0.6,
            peak_lag=1,
        ),
    ]
    report = CorrelationReport.from_results(results)
    stats = _stats(report)
    assert stats["Strongest Correlation"] == "0.600"
    assert stats["Best Lag"] == "1"
    descriptions = [s.description for s in report.sections]
    assert not any("nan" in d.lower() for d in descriptions)
    assert any("NOT_EVALUATED" in d for d in descriptions)
