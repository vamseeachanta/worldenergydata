"""Inputs still accepted without effect after PRO-116 (worldenergydata #2506).

PR #2514 left three rows open in ``docs/audits/unused-inputs-2026-12-20.md``:

* bsee ``data.well_data``, ``data.block_data`` and ``data.production_data``
  stopped with ``FileNotFoundError`` or ``TypeError``, which did not name the
  key that caused them;
* ``analysis.flag: false`` in pipeline_safety and marine_safety still wrote
  every output;
* in embedded runs (``run_workflow``) a caller's
  ``file_management.output_directory`` was dropped without a message.

Each now names the key. Every test here failed on ``4bbce421``.
"""

from __future__ import annotations

import pytest

from tests.unit.audit.test_unused_inputs_pro116 import _run, _set

BSEE_WORKFLOWS = ["bsee-production-summary", "bsee-well-comparison"]


@pytest.mark.parametrize("workflow_id", BSEE_WORKFLOWS)
@pytest.mark.parametrize("key", ["well_data", "block_data"])
def test_bsee_data_switch_with_missing_input_names_the_key(workflow_id, key, tmp_path):
    # On main: FileNotFoundError with an empty message or a bin folder path.
    with pytest.raises(FileNotFoundError, match=rf"data\.{key}"):
        _run(tmp_path, workflow_id, _set(("data", key), True))


@pytest.mark.parametrize("workflow_id", BSEE_WORKFLOWS)
def test_bsee_production_data_false_is_refused_by_name(workflow_id, tmp_path):
    # On main: TypeError 'NoneType' object is not iterable.
    with pytest.raises(ValueError, match=r"data\.production_data"):
        _run(tmp_path, workflow_id, _set(("data", "production_data"), False))


@pytest.mark.parametrize("workflow_id", ["pipeline-safety-ffs", "marine-safety-stats"])
def test_analysis_flag_false_is_refused(workflow_id, tmp_path):
    # On main: analysis.flag false still wrote the report, summary and narrative.
    with pytest.raises(ValueError, match=r"analysis\.flag"):
        _run(tmp_path, workflow_id, _set(("analysis", "flag"), False))


@pytest.mark.parametrize("workflow_id", ["pipeline-safety-ffs", "marine-safety-stats"])
def test_analysis_flag_true_still_runs(workflow_id, tmp_path):
    cfg_base, _ = _run(tmp_path, workflow_id, _set(("analysis", "flag"), True))
    basename = cfg_base["basename"]
    assert cfg_base[basename]["status"] == "completed"


def test_embedded_run_names_an_output_directory_it_does_not_use():
    from worldenergydata.workflow_api.runner import run_workflow

    envelope = run_workflow(
        "cost-disclosure-benchmark",
        params={"file_management": {"output_directory": "my_results"}},
    )
    assert envelope.status == "ok", envelope.warnings
    assert any(
        "file_management.output_directory" in w and "my_results" in w
        for w in envelope.warnings
    ), envelope.warnings


def test_embedded_run_without_caller_output_directory_has_no_such_warning():
    from worldenergydata.workflow_api.runner import run_workflow

    envelope = run_workflow("cost-disclosure-benchmark")
    assert envelope.status == "ok", envelope.warnings
    assert not any(
        "file_management.output_directory" in w for w in envelope.warnings
    ), envelope.warnings
