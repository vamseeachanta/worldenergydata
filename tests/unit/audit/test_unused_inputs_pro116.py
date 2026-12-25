"""Misspelled keys in the other registry workflows (PRO-116, worldenergydata #2506).

PRO-103 made fieldecon, production_forecast, cost and offline sodir refuse an
unknown key. On main the other workflows, and the ``meta``,
``file_management`` and ``default`` sections of all of them, still accepted
one without a message: it fell back to a default (``analysis.metod``,
``trakt``), or it was only copied into the saved configuration or the written
report. ``file_management.flag: true`` stopped with ``KeyError:
'input_directory'``, which did not name the key. Each case must now be
refused with a message that names the key and the allowed names.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = yaml.safe_load(
    (ROOT / "docs/registry/workflows.yaml").read_text(encoding="utf-8")
)


def _row(workflow_id):
    return next(r for r in REGISTRY["workflows"] if r["id"] == workflow_id)


def _run(tmp_path, workflow_id, change):
    """Run a registry example from a copy, as test_durable_workflows does."""
    from worldenergydata.engine import engine

    row = _row(workflow_id)
    source = ROOT / Path(row["input"]).parent
    inputs = [p.relative_to(ROOT) for p in source.iterdir() if p.is_file()]
    inputs.extend(Path(p) for p in row.get("data_source", {}).get("fixtures", []))
    for rel in dict.fromkeys(inputs):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)
    input_path = tmp_path / row["input"]
    cfg = yaml.safe_load(input_path.read_text(encoding="utf-8"))
    change(cfg)
    input_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return engine(inputfile=str(input_path)), input_path.parent


def _set(path, value):
    def change(cfg):
        target = cfg
        for key in path[:-1]:
            target = target.setdefault(key, {}) if isinstance(key, str) else target[key]
        target[path[-1]] = value

    return change


def _rename(section, old, new):
    def change(cfg):
        block = cfg[section] if section else cfg
        block[new] = block.pop(old)

    return change


# case: (workflow id, change, unknown key, one allowed name in the message)
REFUSED = {
    # bsee (offline csv): data and analysis were only copied into the saved
    # configuration; a top-level or meta key was ignored.
    "bsee top-level Analysis": (
        "bsee-production-summary",
        _rename(None, "analysis", "Analysis"),
        "Analysis",
        "analysis",
    ),
    "bsee data.well_dat": (
        "bsee-production-summary",
        _set(("data", "well_dat"), True),
        "well_dat",
        "well_data",
    ),
    "bsee data.groups[0].bottom_blok": (
        "bsee-well-comparison",
        _set(("data", "groups", 0, "bottom_blok"), {"area": "MC", "number": 778}),
        "bottom_blok",
        "bottom_block",
    ),
    "bsee analysis.typ": (
        "bsee-well-comparison",
        _set(("analysis", "typ"), "production"),
        "typ",
        "type",
    ),
    "bsee meta.mod": (
        "bsee-production-summary",
        _set(("meta", "mod"), "legacy"),
        "mod",
        "mode",
    ),
    # pipeline_safety: a misspelled method fell back to modified_b31g.
    "pipeline_safety analysis.metod": (
        "pipeline-safety-ffs",
        _rename("analysis", "method", "metod"),
        "metod",
        "method",
    ),
    "pipeline_safety top-level analysys": (
        "pipeline-safety-ffs",
        _rename(None, "analysis", "analysys"),
        "analysys",
        "analysis",
    ),
    # marine_safety: a hyphenated key is not exempt.
    "marine_safety top-level data-source": (
        "marine-safety-stats",
        _set(("data-source",), "csv"),
        "data-source",
        "data",
    ),
    "marine_safety analysis.flg": (
        "marine-safety-stats",
        _set(("analysis", "flg"), False),
        "flg",
        "flag",
    ),
    # texas_rrc (offline csv): data_type fell back to the production default.
    "texas_rrc top-level data_type": (
        "texas-rrc-production-summary",
        _rename(None, "data_types", "data_type"),
        "data_type",
        "data_types",
    ),
    "texas_rrc analysis.aggregaton": (
        "texas-rrc-production-summary",
        _rename("analysis", "aggregation", "aggregaton"),
        "aggregaton",
        "aggregation",
    ),
    # federal_acreage: a misspelled tract fell back to the fixture's tract.
    "federal_acreage top-level trakt": (
        "federal-acreage-evidence",
        _rename(None, "tract", "trakt"),
        "trakt",
        "tract",
    ),
    "federal_acreage data.files": (
        "federal-acreage-evidence",
        _set(("data", "files"), ["fixture_records.json"]),
        "files",
        "file",
    ),
    # ukcs: the report section is echoed into the written facts and report.
    "ukcs report.oil_price": (
        "ukcs-reference-report",
        _set(("report", "oil_price"), 90.0),
        "oil_price",
        "oil_price_usd_bbl",
    ),
    "ukcs top-level Report": (
        "ukcs-reference-report",
        _set(("Report",), {"field_name": "Forties"}),
        "Report",
        "report",
    ),
    "ukcs data.cache_directory": (
        "ukcs-reference-report",
        _set(("data", "cache_directory"), "cache"),
        "cache_directory",
        "cache_dir",
    ),
    "ukcs default.log_levl": (
        "ukcs-reference-report",
        _set(("default", "log_levl"), "DEBUG"),
        "log_levl",
        "log_level",
    ),
    # meta, file_management and fieldecon field in the PRO-103 workflows.
    "fieldecon field.nam": (
        "fieldecon-field-npv",
        _set(("field", "nam"), "Other"),
        "nam",
        "development_system",
    ),
    "cost meta.lable": (
        "cost-disclosure-benchmark",
        _set(("meta", "lable"), "other"),
        "lable",
        "label",
    ),
    "production_forecast file_management.output_dir": (
        "production-forecast-arps",
        _set(("file_management", "output_dir"), "elsewhere"),
        "output_dir",
        "output_directory",
    ),
    "sodir file_management.Output_directory": (
        "sodir-field-summary",
        _set(("file_management", "Output_directory"), "elsewhere"),
        "Output_directory",
        "output_directory",
    ),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_workflow_input_is_refused(case, tmp_path):
    workflow_id, change, name, allowed = REFUSED[case]
    with pytest.raises(ValueError) as caught:
        _run(tmp_path, workflow_id, change)
    message = str(caught.value)
    assert f"unknown key(s) {name};" in message, message
    names = [n.strip() for n in message.split("allowed:")[1].split(",")]
    assert allowed in names, message


@pytest.mark.parametrize(
    "workflow_id", ["cost-disclosure-benchmark", "pipeline-safety-ffs"]
)
def test_file_management_flag_true_is_refused_by_name(workflow_id, tmp_path):
    # On main: KeyError 'input_directory' from assetutilities' file listing.
    with pytest.raises(ValueError, match="file_management.flag"):
        _run(tmp_path, workflow_id, _set(("file_management", "flag"), True))


def test_file_management_flag_true_is_refused_in_embed_mode(tmp_path):
    from worldenergydata.engine import engine

    cfg = {
        "basename": "marine_safety",
        "default": {"log_level": "INFO", "config": {"overwrite": {"output": True}}},
        "file_management": {"flag": True},
        "data": {"source": "csv", "file": "incidents.csv"},
        "analysis": {"type": "incident_stats"},
    }
    with pytest.raises(ValueError, match="file_management.flag"):
        engine(cfg=cfg, embed=True, root_folder=str(tmp_path), log_to_file=False)
