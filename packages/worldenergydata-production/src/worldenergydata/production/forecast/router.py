"""Engine router for offline production forecast workflows."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from worldenergydata.common.config_keys import refuse_unknown_keys
from worldenergydata.production.forecast.decline import ArpsDeclineCurve

# Top-level keys of the workflow file; the engine checks them before it
# merges configuration and command-line options (#2506).
TOP_LEVEL_KEYS = {
    "basename",
    "meta",
    "file_management",
    "default",
    "analysis",
    "cases",
    "production_forecast",
}
_ANALYSIS = {"type", "flag"}
_CASE = {"id", "model", "file", "economic_limit", "forecast_months"}


class ProductionForecast:
    """Run production forecasting workflows from engine YAML configuration."""

    module_name = "production_forecast"

    def router(self, cfg: dict[str, Any]) -> dict[str, Any]:
        """Run configured production forecast cases."""
        # A misspelled key was accepted without a message (#2506).
        refuse_unknown_keys(
            cfg.get("analysis"), _ANALYSIS, "production_forecast analysis"
        )
        for index, case in enumerate(cfg.get("cases") or []):
            refuse_unknown_keys(case, _CASE, f"production_forecast cases[{index}]")
        analysis_type = cfg.get("analysis", {}).get("type", "arps")
        if analysis_type != "arps":
            raise ValueError(f"Unsupported production forecast type: {analysis_type}")

        cfg.setdefault(self.module_name, {})
        cfg[self.module_name].update({"analysis": cfg.get("analysis", {}).copy()})
        outputs = self._run_arps(cfg)
        cfg[self.module_name]["status"] = "completed"
        cfg[self.module_name]["outputs"] = outputs
        return cfg

    def _run_arps(self, cfg: dict[str, Any]) -> dict[str, str]:
        adc = ArpsDeclineCurve()
        input_root = self._input_root(cfg)
        result_rows = []
        summary_cases = {}
        forecast_frames = []

        for case in cfg["cases"]:
            production = pd.read_csv(input_root / case["file"])
            result = adc.fit(
                production,
                model=case["model"],
                economic_limit=float(case["economic_limit"]),
                months=int(case["forecast_months"]),
            )
            row = {
                "case_id": case["id"],
                "model": result.model,
                "qi": result.qi,
                "Di": result.Di,
                "b": result.b,
                "r_squared": result.r_squared,
                "eur_bbl": result.eur_bbl,
            }
            result_rows.append(row)
            summary_cases[case["id"]] = row
            # forecast_months set the length of a table that was then discarded,
            # so the option changed nothing (#2506); the table is now written.
            forecast = result.forecast_df.copy()
            forecast.insert(0, "case_id", case["id"])
            forecast_frames.append(forecast)

        label = cfg.get("meta", {}).get("label", "production_forecast_arps")
        result_folder = self._result_folder(cfg)
        cases_path = result_folder / f"{label}_cases.csv"
        summary_path = result_folder / f"{label}_summary.json"
        forecast_path = result_folder / f"{label}_forecast.csv"

        pd.DataFrame(result_rows).to_csv(cases_path, index=False)
        if forecast_frames:
            pd.concat(forecast_frames, ignore_index=True).to_csv(
                forecast_path, index=False
            )
        summary = {
            "case_count": len(result_rows),
            "cases": summary_cases,
        }
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

        return {
            "cases_csv": str(cases_path),
            "summary_json": str(summary_path),
            "forecast_csv": str(forecast_path),
        }

    def _input_root(self, cfg: dict[str, Any]) -> Path:
        return Path(cfg["Analysis"]["analysis_root_folder"])

    def _result_folder(self, cfg: dict[str, Any]) -> Path:
        result_folder = Path(cfg["Analysis"]["result_folder"])
        result_folder.mkdir(parents=True, exist_ok=True)
        return result_folder
