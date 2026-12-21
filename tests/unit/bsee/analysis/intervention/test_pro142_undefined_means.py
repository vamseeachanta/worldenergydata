"""PRO-142 rule 3: a mean or ratio with nothing to average is not 0.

Hand calculation (synthetic enriched WAR rows):
    Two drilling records, no intervention record, no DRILLING_DAYS, no BH_TOTAL_MD,
    no WELL_STATUS.
    Drilling-to-intervention ratio = 2 / 0: undefined (main stored 0.0, and the insight
    text then read "ratio of 0.0" while drilling dominated).
    Mean drilling days and mean/max total MD over 0 wells: undefined (main 0.0).
    Completion rate over 0 statuses: undefined (main 0.0).
"""

import pandas as pd

from worldenergydata.bsee.analysis.intervention.comprehensive_analyzer import (
    ComprehensiveActivityAnalyzer,
)
from worldenergydata.bsee.analysis.intervention.insight_generator import (
    InsightGenerator,
)


def test_undefined_means_and_ratio_are_none():
    df = pd.DataFrame(
        {"ACTIVITY_CATEGORY": ["drilling", "drilling"], "API_WELL_NUMBER": ["A", "B"]}
    )
    results = ComprehensiveActivityAnalyzer(df).analyze()
    assert results["cross_activity"]["drilling_count"] == 2
    assert results["cross_activity"]["ratio"] is None
    assert results["drilling_efficiency"]["mean_drilling_days"] is None
    assert results["well_depth"]["mean_total_md"] is None
    assert results["well_depth"]["max_total_md"] is None
    assert results["well_lifecycle"]["completion_rate"] is None
    findings = InsightGenerator(results).generate()["key_findings"]
    assert findings[0] == (
        "Drilling dominates activity (2 drilling vs 0 intervention records); "
        "the drilling-to-intervention ratio is not defined with no intervention records."
    )
