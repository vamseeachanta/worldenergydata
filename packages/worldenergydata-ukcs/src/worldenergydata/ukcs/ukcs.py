"""UKCS report workflow: offline CSV by default, explicit live NSTA opt-in.

Every input CSV (the offline file, or each retained NSTA cache file) is read
once by ``freeze_inputs`` before it is parsed (issue #1048). The recorded
``raw_sha256`` digests are those of the parsed bytes, and the inputs are
re-hashed after the facts are rendered. ``Ukcs.router`` stages the report and
the facts with ``build_artifacts`` and publishes both only after that check,
so a build whose input changed is refused and leaves earlier outputs unchanged.
"""

from __future__ import annotations

import io
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from worldenergydata.common.artifact_snapshot import build_artifacts, publish_artifacts
from worldenergydata.common.config_keys import refuse_unknown_keys
from worldenergydata.common.input_snapshot import freeze_inputs
from worldenergydata.production.unified.adapters.ukcs_adapter import UkcsAdapter
from worldenergydata.ukcs.production.field_production import UKCSFieldProductionLoader
from worldenergydata.ukcs.production.nsta_client import DEFAULT_BASE_URL, NSTAClient
from worldenergydata.ukcs.reference_chain import run_ukcs_reference_chain
from worldenergydata.ukcs.report import build_report_facts, render_report_html

# Identify the bundled example even when copied into an embedded workflow.
_FIXTURE_SHA256 = "91119a5aedd03da2c4c628f9ad0e235522c10a4eee54a34df59360f3759bd056"

# Top-level keys of the workflow file; the engine checks them before it
# merges configuration and command-line options (#2506).
TOP_LEVEL_KEYS = {
    "basename",
    "meta",
    "file_management",
    "default",
    "data",
    "report",
    "ukcs",
}
# ``csv`` reads ``input_path``; ``nsta_live`` reads the other four.
_DATA = {"source", "input_path", "cache_dir", "year", "max_records", "force_refresh"}
# The report section is echoed into the facts as ``input_echo``, so an
# unknown key used to appear in the written report (#2506).
_REPORT = {
    "field_name",
    "field_meta",
    "drilling_timeline",
    "start",
    "end",
    "oil_price_usd_bbl",
}


class _NstaFrameLoader:
    def __init__(self, raw):
        self.normalized = UKCSFieldProductionLoader().load(raw)

    def load_field_production(self, field_name):
        return self.normalized[
            self.normalized["field"] == field_name.upper().strip()
        ].copy()

    def load_all_production(self):
        return self.normalized.copy()


def _within_root(root, value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} requires an explicit path")
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"{name} must stay under the analysis input root")
    return path


def _frame(frozen, name):
    return pd.read_csv(io.BytesIO(frozen.bytes[name]))


class Ukcs:
    """Route UKCS chain execution and write only to configured result locations."""

    def router(self, cfg):
        analysis = cfg.get("Analysis", {})
        if not analysis.get("analysis_root_folder") or not analysis.get(
            "result_folder"
        ):
            raise ValueError("Analysis input root and result folder are required")
        self._validate(cfg)
        root = Path(analysis["analysis_root_folder"]).resolve()
        inputs, live = self._inputs(cfg["data"], root)

        def render(frozen, stage):
            facts = self._render_facts(cfg, frozen, live)
            stage.write("report", render_report_html(facts).encode("utf-8"))
            text = json.dumps(facts, indent=2, allow_nan=False) + "\n"
            stage.write("facts", text.encode("utf-8"))

        snapshot = build_artifacts(inputs, ("report", "facts"), render)
        output = Path(analysis["result_folder"])
        label = cfg.get("meta", {}).get("label", "ukcs_reference_report")
        report_path = output / f"{label}_report.html"
        facts_path = output / f"{label}_facts.json"
        publish_artifacts(snapshot, {"report": report_path, "facts": facts_path})
        cfg["ukcs"] = {
            "status": "completed",
            "report_html": str(report_path),
            "facts_json": str(facts_path),
        }
        return cfg

    def build_facts(self, cfg, *, input_root):
        """Run the existing chain with source evidence; do not write report files.

        Raises ``InputIntegrityError`` (a ``ValueError``) with reason
        ``changed`` when an input file changes while the facts are built.
        """
        self._validate(cfg)
        inputs, live = self._inputs(cfg["data"], Path(input_root).resolve())
        with freeze_inputs(inputs) as frozen:
            facts = self._render_facts(cfg, frozen, live)
        return facts

    def _inputs(self, data, root):
        """Name every input file; for live data, retrieve the caches first."""
        if data["source"] == "csv":
            path = _within_root(root, data.get("input_path"), "input_path")
            return {path.name: path}, None
        return self._live_caches(data, root)

    @staticmethod
    def _render_facts(cfg, frozen, live):
        """Render the facts from frozen input bytes only."""
        report = cfg["report"]
        if live is None:
            (name,) = frozen.bytes
            raw = _frame(frozen, name)
            fixture = (
                name == "sample_nsta_production.csv"
                and frozen.sha256[name] == _FIXTURE_SHA256
            )
            provenance = "fixture" if fixture else "supplied_csv"
            refreshed_at = None
            evidence = {"raw_sha256": dict(frozen.sha256)}
        else:
            limit = live["max_records_per_year"]
            frames = []
            for name, year in live["cache_years"].items():
                frame = _frame(frozen, name)
                columns = frame.columns.intersection(["Year", "PERIODYR"])
                if columns.empty or any(
                    not pd.to_numeric(frame[col], errors="coerce").eq(year).all()
                    for col in columns
                ):
                    raise ValueError(f"{name} must contain only reporting year {year}")
                frames.append(frame)
            raw = pd.concat(
                [frame.head(limit) if limit else frame for frame in frames],
                ignore_index=True,
            )
            refreshed_at = min(live["cache_refreshed_at"].values())
            evidence = {"raw_sha256": dict(frozen.sha256), **live}
            provenance = "nsta_live"
        chain = run_ukcs_reference_chain(
            adapter=UkcsAdapter(loader=_NstaFrameLoader(raw)),
            field_meta=report["field_meta"],
            field_name=report["field_name"],
            drilling_timeline=report["drilling_timeline"],
            start=report.get("start"),
            end=report.get("end"),
            oil_price_usd_bbl=float(report.get("oil_price_usd_bbl", 75.0)),
        )
        facts = build_report_facts(
            chain,
            provenance=provenance,
            source_url=DEFAULT_BASE_URL,
            supplied_filename=name if provenance == "supplied_csv" else None,
            licence="NSTA Open User Licence",
            refreshed_at=refreshed_at,
            input_echo=report,
        )
        facts["source"].update(evidence)
        return facts

    @staticmethod
    def _live_caches(data, root):
        cache_dir = _within_root(root, data.get("cache_dir"), "cache_dir")
        years = data.get("year")
        years = years if isinstance(years, list) else [years]
        if not years or any(
            type(y) is not int or not 1900 <= y <= datetime.now(timezone.utc).year
            for y in years
        ):
            raise ValueError("year requires a calendar year or nonempty list of years")
        if len(set(years)) != len(years):
            raise ValueError("year list must not contain duplicate years")
        limit = data.get("max_records")
        if limit is not None and (type(limit) is not int or limit <= 0):
            raise ValueError("max_records must be a positive integer")
        force_refresh = data.get("force_refresh", False)
        if type(force_refresh) is not bool:
            raise ValueError("force_refresh must be a boolean")
        client = NSTAClient(cache_dir=str(cache_dir))
        paths, timestamps, cache_years = {}, {}, {}
        for year in years:
            cache = cache_dir / f"nsta_production_{year}_monthly.csv"
            if not cache.resolve().is_relative_to(root):
                raise ValueError(
                    "NSTA cache file must stay under the analysis input root"
                )
            client.download(
                year, dataset="monthly", force_refresh=force_refresh, max_records=limit
            )
            if not cache.is_file():
                raise ValueError("Live provenance requires a retained NSTA cache file")
            # Parse the retained bytes, rather than trusting an in-memory return.
            paths[cache.name] = cache
            cache_years[cache.name] = year
            timestamps[cache.name] = datetime.fromtimestamp(
                cache.stat().st_mtime, timezone.utc
            ).isoformat()
        return (
            paths,
            {
                "cache_years": cache_years,
                "cache_refreshed_at": timestamps,
                "max_records_per_year": limit,
                "force_refresh": force_refresh,
                "coverage_note": "Selected-field observations from the requested year(s). "
                "A record cap may omit fields or months; complete UKCS coverage is not established.",
            },
        )

    @staticmethod
    def _validate(cfg):
        if not isinstance(cfg, dict) or cfg.get("basename") != "ukcs":
            raise ValueError("basename must be ukcs")
        data, report = cfg.get("data"), cfg.get("report")
        if isinstance(data, dict):
            refuse_unknown_keys(data, _DATA, "ukcs data")
        if isinstance(report, dict):
            refuse_unknown_keys(report, _REPORT, "ukcs report")
        if not isinstance(data, dict) or data.get("source") not in {"csv", "nsta_live"}:
            raise ValueError("data.source must be csv or nsta_live")
        if (
            not isinstance(report, dict)
            or not str(report.get("field_name", "")).strip()
        ):
            raise ValueError("report.field_name is required")
        field = report["field_name"]
        meta = report.get("field_meta", {})
        if (
            not isinstance(field, str)
            or not isinstance(meta, dict)
            or str(meta.get("field_name", "")).strip().casefold()
            != field.strip().casefold()
        ):
            raise ValueError("field_meta.field_name must match report.field_name")
        if "drilling_timeline" not in report:
            raise ValueError("report.drilling_timeline is required")
        price = report.get("oil_price_usd_bbl", 75.0)
        try:
            valid_price = (
                not isinstance(price, bool)
                and math.isfinite(float(price))
                and float(price) >= 0
            )
        except (TypeError, ValueError):
            valid_price = False
        if not valid_price:
            raise ValueError("oil price must be finite and nonnegative")
        label = cfg.get("meta", {}).get("label", "ukcs_reference_report")
        if not isinstance(label, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", label):
            raise ValueError("meta.label must be a filename without path components")
