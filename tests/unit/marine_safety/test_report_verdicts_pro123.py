"""PRO-123: marine safety summaries do not read missing casualty counts as zero.

A missing fatality or injury count is not evidence of no casualties. The
summaries below must state how many incidents carry a count instead of
adding a missing count as 0. Synthetic incidents only.
"""

from __future__ import annotations

import re
from datetime import datetime

from worldenergydata.marine_safety.analysis.cause_report import CauseAnalysisReport
from worldenergydata.marine_safety.analysis.incidents.hatch_analysis import (
    HatchAnalyzer,
)
from worldenergydata.marine_safety.analysis.incidents.hatch_reports import (
    HatchReportGenerator,
)
from worldenergydata.marine_safety.analysis.incidents.hatch_statistics import (
    HatchStatistics,
)
from worldenergydata.marine_safety.constants import CauseCategory, SeverityLevel


def _incident(i: int, description: str = "hatch cover left open", **counts) -> dict:
    record = {
        "incident_id": f"INC-{i:03d}",
        "date": datetime(2024, 1, 1 + i),
        "cause_category": CauseCategory.HUMAN_ERROR,
        "severity": SeverityLevel.MODERATE,
        "description": description,
        "vessel_name": f"MV {i}",
    }
    record.update(counts)
    return record


def _strip_tags(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


# ---------------------------------------------------------------------------
# analysis/cause_report.py
# ---------------------------------------------------------------------------


def test_executive_summary_without_casualty_counts_does_not_report_zero():
    report = CauseAnalysisReport([_incident(1), _incident(2)])
    text = _strip_tags(report._generate_executive_summary())
    assert "0 fatalities" not in text
    assert "Fatalities 0" not in text
    assert "not reported" in text


def test_executive_summary_partial_counts_state_coverage():
    incidents = [
        _incident(1, fatalities=2, injuries=1),
        _incident(2, fatalities=None, injuries=None),
        _incident(3),
    ]
    text = _strip_tags(CauseAnalysisReport(incidents)._generate_executive_summary())
    assert "2 (1 of 3 incidents report a count)" in text


def test_hatch_section_casualties_and_row_limit_are_stated():
    incidents = [_incident(i) for i in range(12)]
    text = _strip_tags(CauseAnalysisReport(incidents)._generate_hatch_analysis())
    assert "Associated Fatalities: 0" not in text
    assert "Associated Fatalities: not reported" in text
    assert "10 of 12" in text


# ---------------------------------------------------------------------------
# analysis/incidents/hatch_statistics.py and hatch_reports.py
# ---------------------------------------------------------------------------


def test_consequence_statistics_do_not_add_missing_counts_as_zero():
    stats = HatchStatistics(HatchAnalyzer()).get_consequence_statistics(
        [
            _incident(1, fatalities=1),
            _incident(2, fatalities=None),
            _incident(3),
        ]
    )
    assert stats["total_fatalities"] == 1
    assert stats["fatalities_reported_incidents"] == 1
    assert stats["fatalities_not_reported_incidents"] == 2
    assert stats["total_injuries"] is None
    assert stats["injuries_not_reported_incidents"] == 3


class _AllHatch:
    def is_hatch_maloperation_incident(self, incident):
        return True


def test_summary_report_without_casualty_counts_is_not_zero():
    summary = HatchReportGenerator(detector=_AllHatch()).generate_summary_report(
        [_incident(1), _incident(2)]
    )
    assert summary["total_fatalities"] is None
    assert summary["total_injuries"] is None
    assert summary["fatalities_not_reported_incidents"] == 2
