"""Engine router for the offline disclosure benchmarking report."""

from datetime import date
from pathlib import Path
from typing import Any

from worldenergydata.common.config_keys import refuse_unknown_keys
from worldenergydata.cost.reporting.benchmark_report import write_report

# Top-level keys of the workflow file; the engine checks them before it
# merges configuration and command-line options (#2506).
TOP_LEVEL_KEYS = {
    "basename",
    "meta",
    "file_management",
    "default",
    "analysis",
    "report",
    "cost",
}


class CostWorkflow:
    """Generate the existing report from explicit workflow configuration."""

    def router(self, cfg: dict[str, Any]) -> dict[str, Any]:
        """Write both artifacts and mark completion only after successful writes."""
        # A misspelled key, or analysis.flag: false, was accepted and changed
        # nothing (#2506).
        refuse_unknown_keys(cfg.get("analysis"), {"type", "flag"}, "cost analysis")
        refuse_unknown_keys(cfg.get("report"), {"report_date"}, "cost report")
        if cfg["analysis"].get("flag", True) is False:
            raise ValueError(
                "cost analysis.flag is false, but the benchmark report is the only "
                "step of this workflow; remove the key or set it true"
            )
        analysis_type = cfg["analysis"]["type"]
        if analysis_type != "disclosure_benchmark":
            raise ValueError(f"Unsupported cost analysis type: {analysis_type}")

        report_date = cfg["report"]["report_date"]
        if isinstance(report_date, date):
            report_date = report_date.isoformat()
        result_folder = Path(cfg["Analysis"]["result_folder"])
        outputs = write_report(result_folder, report_date)
        cfg["cost"] = {
            "status": "completed",
            "outputs": {key: str(path) for key, path in outputs.items()},
        }
        return cfg
