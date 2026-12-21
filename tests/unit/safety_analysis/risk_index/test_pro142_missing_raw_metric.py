"""PRO-142 rule 3: a missing raw risk metric is reported as missing, not as 0.

Hand calculation (synthetic, two activities):
    A has no tri_carcinogen_lbs value; B has 5,000 lb. Percentile rank needs a value,
    so A's chronic subscore is the configured default 5.5 (config/analysis/risk_index/
    risk_config.yaml, default_missing_score). The score is unchanged (5.5), but main
    reported A's raw metric as tri_carcinogen_lbs = 0.0 lb, which reads as a measured zero.
    The raw metric is None and the subscore is listed as imputed.
"""

import numpy as np
import pandas as pd

from worldenergydata.safety_analysis.risk_index.scorer import RiskScorer


def _row(code, tri):
    return {
        "activity_code": code,
        "activity_name": code,
        "total_incidents": 50,
        "fatalities": 5,
        "injuries": 10,
        "fatality_rate": 0.10,
        "injury_rate": 0.20,
        "tri_carcinogen_lbs": tri,
        "inc_rate": 0.15,
        "confidence": "medium",
        "sources": ["osha"],
        "weighted_incident_count": 10.0,
    }


def test_missing_tri_is_none_and_imputed():
    df = pd.DataFrame([_row("A", np.nan), _row("B", 5000.0)])
    scores = {s.activity_code: s for s in RiskScorer().score(df).scores}
    chronic = scores["A"].chronic
    assert chronic.raw_metrics["tri_carcinogen_lbs"] is None
    assert chronic.score == 5.5
    assert chronic.imputed == ["tri_carcinogen_lbs"]
    assert scores["B"].chronic.raw_metrics["tri_carcinogen_lbs"] == 5000.0
    assert scores["B"].chronic.imputed == []
