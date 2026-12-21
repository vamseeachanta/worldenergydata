"""PRO-123: the FFS case-study narrative does not print a verdict category that
the workflow never evaluates as a zero count. Example defects only; offline."""

from pathlib import Path

import pandas as pd

from worldenergydata.pipeline_safety.workflow import PipelineSafetyWorkflow


def _report() -> pd.DataFrame:
    root = Path(__file__).resolve().parents[3]
    incidents = pd.read_csv(root / "examples/workflows/pipeline-safety-ffs/defects.csv")
    return PipelineSafetyWorkflow().generate_report(incidents)


def test_unevaluated_monitor_category_is_not_printed_as_zero():
    narrative = PipelineSafetyWorkflow().case_study_narrative(_report())
    assert "Monitor : 0" not in narrative
    assert "Monitor : NOT_EVALUATED" in narrative
