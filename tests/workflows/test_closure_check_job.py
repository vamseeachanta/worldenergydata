"""The weekly closure check (#368) rides on the nightly full run."""

from __future__ import annotations

from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/main-full-run.yml"


def _workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_closure_check_runs_weekly_and_never_reddens_main_health() -> None:
    workflow = _workflow()
    job = workflow["jobs"]["closure-check"]
    assert job["runs-on"] == "ubuntu-latest"
    assert 0 < job["timeout-minutes"] <= 20
    # Drift is reported, not a main-health failure.
    assert "closure-check" not in workflow["jobs"]["report"]["needs"]
    script = "\n".join(step.get("run", "") for step in job["steps"])
    assert "date -u +%u" in script and "verify_recent_closures.py" in script
    assert "--cli" in script
    assert "--catalog data/catalog/data-catalog.yml" in script
    assert "--max-issues" not in script
    assert '[ "$rc" -le 1 ] || exit "$rc"' in script
    # Comments say the findings describe main, so main is what is checked.
    checkout = next(s for s in job["steps"] if "checkout@" in s.get("uses", ""))
    assert checkout["with"]["ref"] == "${{ github.event.repository.default_branch }}"


def test_closure_check_comments_only_on_an_explicit_dispatch() -> None:
    workflow = _workflow()
    dispatch = workflow[True]["workflow_dispatch"]
    assert dispatch["inputs"]["comment_on_drift"]["default"] is False
    run_step = next(
        s
        for s in workflow["jobs"]["closure-check"]["steps"]
        if s.get("name") == "Run the closure check"
    )
    assert run_step["env"]["COMMENT"].startswith(
        "${{ github.event_name == 'workflow_dispatch' && inputs.comment_on_drift"
    )
    assert '[ "$COMMENT" = true ] && args+=(--comment)' in run_step["run"]
