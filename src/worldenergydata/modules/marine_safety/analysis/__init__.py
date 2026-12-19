"""
Marine Safety Analysis Module

This package provides comprehensive statistical analysis capabilities for marine
safety incident data including cause analysis, trend identification, and
cross-tabulation studies.

Note: this file is not executed. The redirect in worldenergydata._compat
serves ``worldenergydata.modules.marine_safety.analysis`` as
``worldenergydata.marine_safety.analysis``, which must provide every name in
``__all__`` below. tests/unit/test_modules_compat.py checks all 14 names that
the old marine safety paths declare.
"""

from worldenergydata.marine_safety.analysis.cause_report import (
    CauseAnalysisReport,
    ReportFilters,
)
from worldenergydata.marine_safety.analysis.cause_statistics import (
    CauseStatistics,
    CrossTabulation,
    FrequencyDistribution,
    StatisticalSummary,
    TemporalTrend,
)

from .incidents.hatch_maloperation_analysis import HatchMaloperationAnalyzer

__all__ = [
    "CauseAnalysisReport",
    "CauseStatistics",
    "CrossTabulation",
    "FrequencyDistribution",
    "HatchMaloperationAnalyzer",
    "ReportFilters",
    "StatisticalSummary",
    "TemporalTrend",
]
