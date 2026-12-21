"""A failed or empty download must not look like a complete refresh (#1337).

The tables are synthetic and nothing is downloaded.
"""

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.vessel_fleet.collectors.baker_hughes_collector import (
    BakerHughesCollector,
)
from worldenergydata.vessel_fleet.collectors.boem_collector import BOEMCollector

SCRIPT = (
    Path(__file__).resolve().parents[3]
    / "scripts/vessel_fleet/enrich_from_government.py"
)
SOURCES = {
    "platforms": "boem/platform_structures.parquet",
    "north_america": "baker_hughes/na_rig_count.parquet",
    "international": "baker_hughes/international_rig_count.parquet",
}


@pytest.fixture
def run(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("enrich_from_government", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script, "_DATA_DIR", tmp_path)

    def _run(**outcomes):
        def download(name):
            def _download(self):
                outcome = outcomes.get(name, pd.DataFrame({"rows": [1, 2]}))
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

            return _download

        monkeypatch.setattr(
            BOEMCollector, "download_platform_structures", download("platforms")
        )
        monkeypatch.setattr(
            BakerHughesCollector, "download_na_rig_count", download("north_america")
        )
        monkeypatch.setattr(
            BakerHughesCollector,
            "download_international_rig_count",
            download("international"),
        )
        status = script.main()
        saved = {n for n, path in SOURCES.items() if (tmp_path / path).exists()}
        return status, saved

    return _run


def test_complete_refresh_succeeds(run):
    assert run() == (0, set(SOURCES))


@pytest.mark.parametrize("name", SOURCES)
@pytest.mark.parametrize(
    "outcome", [pd.DataFrame(), OSError("synthetic")], ids=["empty", "raises"]
)
def test_one_failed_source_fails_the_run_and_keeps_the_rest(run, caplog, name, outcome):
    assert run(**{name: outcome}) == (1, set(SOURCES) - {name})
    assert "1 of 3 sources were not refreshed" in caplog.text


def test_all_sources_failing_is_not_a_success(run):
    assert run(**{name: pd.DataFrame() for name in SOURCES}) == (1, set())


def test_both_rig_downloads_failing_leave_only_platforms(run):
    assert run(north_america=pd.DataFrame(), international=pd.DataFrame()) == (
        1,
        {"platforms"},
    )


@pytest.mark.parametrize(
    "method", ["download_na_rig_count", "download_international_rig_count"]
)
def test_collector_logs_a_failed_download_and_returns_no_rows(
    monkeypatch, caplog, method
):
    collector = BakerHughesCollector()

    def fail(url):
        raise OSError("synthetic outage")

    monkeypatch.setattr(collector, "get_bytes", fail)
    assert getattr(collector, method)().empty
    assert "synthetic outage" in caplog.text


@pytest.mark.parametrize(
    "failing",
    [
        None,
        "collect_drilling_fleet.py",
        "collect_construction_fleet.py",
        "enrich_from_registries.py",
        "enrich_from_government.py",
        "fuse_and_deduplicate.py",
    ],
)
def test_pipeline_reports_a_failed_step_and_runs_the_rest(monkeypatch, failing):
    spec = importlib.util.spec_from_file_location(
        "run_full_pipeline", SCRIPT.with_name("run_full_pipeline.py")
    )
    pipeline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pipeline)
    steps = []

    def step(name, args=None):
        steps.append(name)
        return name != failing

    monkeypatch.setattr(pipeline, "_run_step", step)
    monkeypatch.setattr("sys.argv", ["run_full_pipeline.py"])
    assert pipeline.main() == (0 if failing is None else 1)
    assert len(steps) == 5
