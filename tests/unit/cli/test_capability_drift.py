"""Bounded capability drift checks for issue #354.

Tests are static/non-networked: they parse YAML, CLI source, and Markdown only.
Only static registry metadata is imported; no command families or network calls.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

_REPO = Path(__file__).resolve().parents[3]
_MANIFEST = _REPO / "module-manifest.yaml"
_SCHEDULER_CONFIG = _REPO / "config" / "scheduler" / "scheduler_config.yml"
_MODULE_INDEX = _REPO / "MODULE_INDEX.md"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_manifest() -> dict:
    with _MANIFEST.open() as f:
        return yaml.safe_load(f)


def _load_scheduler_config() -> dict:
    with _SCHEDULER_CONFIG.open() as f:
        return yaml.safe_load(f) or {}


def _cli_registered_names() -> set[str]:
    """Read public family names without importing their implementations."""
    from worldenergydata.cli.registry import COMMAND_FAMILIES

    return set(COMMAND_FAMILIES)


def _info_table_names() -> set[str]:
    """Read the distinct, explicit info-table row order."""
    from worldenergydata.cli.registry import INFO_ROW_ORDER

    return set(INFO_ROW_ORDER)


def _scheduler_job_flags(jobs: list[dict]) -> dict[str, bool]:
    """Map each job name to its enabled flag, refusing duplicate names.

    The scheduler's ``get_job_config()`` returns the first job with a name, so a
    later duplicate must not silently replace it in this map.
    """
    names = [j["name"] for j in jobs]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise ValueError(f"Duplicate scheduler job names: {duplicates}")
    return {j["name"]: j.get("enabled", True) is True for j in jobs}


def _index_section(title: str) -> str:
    text = _MODULE_INDEX.read_text()
    section = re.search(
        rf"^## {re.escape(title)}.*?(?=^## |\Z)", text, re.DOTALL | re.MULTILINE
    )
    return section.group() if section else ""


def _table_rows(section: str) -> list[list[str]]:
    """Return the cells of every Markdown table row whose header starts with Module."""
    rows, in_table = [], False
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            in_table = False
            continue
        cells = [c.strip().strip("`") for c in stripped.strip("|").split("|")]
        if cells and cells[0].lower() == "module":
            in_table = True
        elif in_table and not set(cells[0]) <= set("-: "):
            rows.append(cells)
    return rows


def _module_index_scheduler_rows() -> dict[str, tuple[str, bool]]:
    """Map each job in the MODULE_INDEX.md scheduler table to (owning module, enabled)."""
    rows = {}
    for cells in _table_rows(_index_section("Scheduler Status")):
        module, job, enabled = cells[0], cells[1], cells[2].lower()
        assert enabled in {"yes", "no"}, f"Enabled cell for {job} must be yes or no"
        rows[job] = (module, enabled == "yes")
    return rows


def _module_index_modules() -> set[str]:
    """Module names in the first column of every Module table in MODULE_INDEX.md."""
    return {cells[0] for cells in _table_rows(_MODULE_INDEX.read_text())}


def _source_packages() -> set[str]:
    """Top-level worldenergydata subpackages that hold Python code."""
    bases = [_REPO / "src" / "worldenergydata"]
    bases += sorted((_REPO / "packages").glob("*/src/worldenergydata"))
    names = set()
    for base in bases:
        for child in base.iterdir():
            if (
                child.is_dir()
                and child.name.isidentifier()
                and not child.name.startswith(("_", "."))
                and any(child.rglob("*.py"))
            ):
                names.add(child.name)
    return names


# Manifest rows that name a data module under data/modules/ rather than a package.
_DATASET_ONLY_MANIFEST_IDS = {"frontier_basins"}


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestManifestSchemaComplete:
    """Every manifest module must carry the four new required fields."""

    REQUIRED_FIELDS = {
        "in_scheduler",
        "public_cli",
        "catalog_status",
        "capability_source",
    }

    def test_all_modules_have_required_fields(self):
        data = _load_manifest()
        modules = data.get("modules", [])
        assert modules, "module-manifest.yaml has no modules"
        missing = {}
        for m in modules:
            absent = self.REQUIRED_FIELDS - set(m.keys())
            if absent:
                missing[m.get("id", "unknown")] = absent
        assert not missing, f"Modules missing required schema fields: {missing}"

    def test_catalog_status_values_are_valid(self):
        valid = {
            "full",
            "sample",
            "empty",
            "runtime_fetched",
            "reference_data",
            "not_applicable",
            "unknown",
        }
        data = _load_manifest()
        bad = {
            m["id"]: m["catalog_status"]
            for m in data.get("modules", [])
            if m.get("catalog_status") not in valid
        }
        assert not bad, f"Invalid catalog_status values: {bad}"

    def test_capability_source_values_are_valid(self):
        valid = {"manifest", "source_tree", "catalog_only", "back_compat"}
        data = _load_manifest()
        bad = {
            m["id"]: m["capability_source"]
            for m in data.get("modules", [])
            if m.get("capability_source") not in valid
        }
        assert not bad, f"Invalid capability_source values: {bad}"


class TestSchedulerIndexMatchesConfig:
    """MODULE_INDEX.md scheduler table must match scheduler_config.yml."""

    def test_index_lists_every_job_with_its_enabled_flag(self):
        cfg_jobs = _scheduler_job_flags(_load_scheduler_config().get("jobs", []))
        index_rows = _module_index_scheduler_rows()
        assert set(index_rows) == set(cfg_jobs), (
            "MODULE_INDEX.md scheduler table and scheduler_config.yml list "
            f"different jobs: {set(index_rows) ^ set(cfg_jobs)}"
        )
        wrong = {
            job: (index_rows[job][1], enabled)
            for job, enabled in cfg_jobs.items()
            if index_rows[job][1] != enabled
        }
        assert not wrong, f"Enabled flag differs (index, config): {wrong}"

    def test_omitted_enabled_defaults_to_enabled(self):
        job = "spain_cores_refresh"
        assert _scheduler_job_flags([{"name": job}]) == {job: True}

    @pytest.mark.parametrize("job", ["spain_cores_refresh", "eia_us_refresh"])
    def test_duplicate_job_names_are_refused(self, job):
        # The scheduler uses the first (disabled) entry; a dict would keep the last.
        with pytest.raises(ValueError, match=job):
            _scheduler_job_flags([{"name": job, "enabled": False}, {"name": job}])

    def test_eia_refresh_uses_eia_ingestion_and_bulk_clients(self):
        assert _module_index_scheduler_rows()["eia_us_refresh"][0] == "eia"

    def test_scheduler_owners_are_packages(self):
        owners = {module for module, _ in _module_index_scheduler_rows().values()}
        not_packages = owners - _source_packages()
        assert (
            not not_packages
        ), f"Scheduler table names owners that are not packages: {not_packages}"

    def test_manifest_scheduler_matches_config(self):
        enabled_owners = {
            module
            for module, enabled in _module_index_scheduler_rows().values()
            if enabled
        }
        data = _load_manifest()
        manifest_ids = {m["id"] for m in data.get("modules", [])}
        manifest_wired = {
            m["id"] for m in data.get("modules", []) if m.get("in_scheduler") is True
        }
        expected = enabled_owners & manifest_ids
        assert manifest_wired == expected, (
            "module-manifest.yaml in_scheduler must be true exactly for modules that "
            f"own an enabled job: claimed {sorted(manifest_wired - expected)}, "
            f"missing {sorted(expected - manifest_wired)}"
        )


class TestIndexCoversSourcePackages:
    """Every source package is in MODULE_INDEX.md, and every indexed name is a package."""

    def test_drilling_cost_comparison_is_undiscounted(self):
        rows = {row[0]: row[1] for row in _table_rows(_index_section("Modules added"))}
        package = (
            _REPO / "packages/worldenergydata-drilling/src/worldenergydata/drilling"
        )
        for text in (
            rows["drilling"],
            (package / "batch_economics/__init__.py").read_text(),
        ):
            assert "undiscounted campaign cost comparison" in text
            assert "NPV" not in text

    def test_international_sources_includes_bounded_observations(self):
        rows = {row[0]: row[1] for row in _table_rows(_index_section("Modules added"))}
        purpose = rows["international_sources"]
        assert "metadata" in purpose and "monthly production observations" in purpose
        assert "not qualified inputs for the economics module" in purpose
        assert "metadata only" not in purpose

    def test_every_source_package_is_indexed(self):
        missing = _source_packages() - _module_index_modules()
        assert not missing, f"Source packages not in MODULE_INDEX.md: {sorted(missing)}"

    def test_every_indexed_module_is_a_package(self):
        not_packages = _module_index_modules() - _source_packages()
        assert (
            not not_packages
        ), f"MODULE_INDEX.md lists names that are not packages: {sorted(not_packages)}"

    def test_manifest_ids_are_indexed_packages(self):
        ids = {m["id"] for m in _load_manifest().get("modules", [])}
        stray = ids - _DATASET_ONLY_MANIFEST_IDS - _module_index_modules()
        assert not stray, f"Manifest ids missing from MODULE_INDEX.md: {sorted(stray)}"
        not_packages = ids - _DATASET_ONLY_MANIFEST_IDS - _source_packages()
        assert (
            not not_packages
        ), f"Manifest ids that are not packages: {sorted(not_packages)}"


class TestCliInfoListsAllRegisteredSubapps:
    """worldenergydata info table must list every registered CLI sub-app."""

    def test_info_covers_all_registered_subapps(self):
        registered = _cli_registered_names()
        info_names = _info_table_names()
        assert registered, "CLI family registry must not be empty"
        assert registered == info_names
        missing_from_info = registered - info_names
        assert not missing_from_info, (
            f"CLI families registered but missing from info() table: "
            f"{missing_from_info}"
        )


class TestManifestTotalModulesAccurate:
    """total_modules claim in manifest must match actual module count."""

    def test_total_modules_matches_actual_count(self):
        data = _load_manifest()
        declared = data.get("total_modules", 0)
        actual = len(data.get("modules", []))
        assert declared == actual, (
            f"module-manifest.yaml total_modules={declared} but "
            f"actual module count={actual}"
        )
