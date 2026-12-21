"""
Marine Safety Analysis Module

This package provides comprehensive statistical analysis capabilities for marine
safety incident data including cause analysis, trend identification,
cross-tabulation studies, and cross-source incident correlation.
"""

from .cause_statistics import (
    CauseStatistics,
    CrossTabulation,
    FrequencyDistribution,
    StatisticalSummary,
    TemporalTrend,
)
from .incidents.hatch_maloperation_analysis import HatchMaloperationAnalyzer

# Correlation subpackage requires rapidfuzz (optional dependency).
# Use lazy imports so the rest of the analysis module remains usable without it.
try:
    from .correlation import (
        DeduplicationMetrics,
        DeduplicationResult,
        IncidentDeduplicator,
        IncidentMatcher,
        MatchConfig,
        MatchResult,
        MatchType,
    )

    _HAS_CORRELATION = True
except ImportError:
    _HAS_CORRELATION = False

# The cause report imports plotly, so it loads on first use. Both names were
# exported here before the module flatten and the old path
# worldenergydata.modules.marine_safety.analysis still declares them (#2453).
_LAZY_EXPORTS = {
    "CauseAnalysisReport": ".cause_report",
    "ReportFilters": ".cause_report",
}


def __getattr__(name):
    if name in _LAZY_EXPORTS:
        from importlib import import_module

        value = getattr(import_module(_LAZY_EXPORTS[name], __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    # Cause Statistics
    "CauseStatistics",
    "FrequencyDistribution",
    "TemporalTrend",
    "CrossTabulation",
    "StatisticalSummary",
    # Cause report
    "CauseAnalysisReport",
    "ReportFilters",
    # Incident Analysis
    "HatchMaloperationAnalyzer",
]

if _HAS_CORRELATION:
    __all__ += [
        # Cross-Source Correlation
        "IncidentMatcher",
        "MatchConfig",
        "MatchResult",
        "MatchType",
        "IncidentDeduplicator",
        "DeduplicationResult",
        "DeduplicationMetrics",
    ]
