"""The quarantine flow for tests already red on main (batch c146).

A test failing on main is listed in scripts/ci/quarantine.txt with the issue of
its fix; pull requests deselect it until that fix merges; the nightly Main full
run still runs it (xfail, not strict); the nightly fails if a line outlives its
closed issue.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
sys.path.insert(0, str(ROOT / "scripts" / "ci"))

import check_quarantine as cq  # noqa: E402

REAL_TEST = (
    "tests/ci/test_quarantine_flow.py::test_real_list_names_a_fix_for_every_entry"
)


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "quarantine.txt"
    path.write_text(text, encoding="utf-8")
    return path


def test_real_list_names_a_fix_for_every_entry():
    assert cq.problems(cq.parse(cq.DEFAULT_FILE)) == []
    assert cq.main([]) == 0


def test_issue_on_the_line_or_in_the_group_heading(tmp_path):
    path = _write(
        tmp_path,
        "# Hull inventory digest drifts on main - issue #2590\n"
        "# (a second comment line is not a new heading)\n"
        f"{REAL_TEST}\n"
        "\n"
        f"tests/ci/test_fast_check.py::test_x  # issue #2586 pin test\n",
    )
    entries = cq.parse(path)
    assert [(e.node_id, e.issue) for e in entries] == [
        (REAL_TEST, 2590),
        ("tests/ci/test_fast_check.py::test_x", 2586),
    ]
    assert cq.problems(entries) == []


@pytest.mark.parametrize(
    "line,message",
    [
        (f"{REAL_TEST}  # flaky", "add '# issue #N'"),
        ("ci/test_quarantine_flow.py::t  # issue #1", "tests/-prefixed node id"),
        ("tests/ci/test_quarantine_flow.py  # issue #1", "tests/-prefixed node id"),
        ("tests/ci/test_gone.py::t  # issue #1", "does not exist"),
    ],
)
def test_malformed_entries_are_reported(tmp_path, line, message):
    found = cq.problems(cq.parse(_write(tmp_path, line + "\n")))
    assert len(found) == 1 and message in found[0], found


def test_a_test_listed_twice_is_reported(tmp_path):
    text = f"{REAL_TEST}  # issue #1\n{REAL_TEST}  # issue #2\n"
    assert any(
        "listed twice" in p for p in cq.problems(cq.parse(_write(tmp_path, text)))
    )


# ------------------------------------------------------ PRs skip the entry --


def _domain_quarantine_args(tmp_path: Path, quarantine: Path) -> list[str]:
    """Run the generated helper exactly as the PR gate's domain jobs do."""
    run = next(
        step["run"]
        for step in yaml.safe_load((WORKFLOWS / "domain-matrix.yml").read_text())[
            "jobs"
        ]["test-domain"]["steps"]
        if "quarantine_args.py" in step.get("run", "")
    )
    source = re.search(
        r"<<'DOMAIN_MATRIX_SCRIPT'\n(.*?)\nDOMAIN_MATRIX_SCRIPT", run, re.S
    )[1]
    helper = tmp_path / "quarantine_args.py"
    helper.write_text(source, encoding="utf-8")
    out = subprocess.run(
        [sys.executable, str(helper), str(quarantine), "--null"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [arg for arg in out.split("\0") if arg]


def test_pr_gate_deselects_each_entry_in_both_spellings(tmp_path):
    quarantine = _write(tmp_path, f"# issue #7\n{REAL_TEST}  # issue #7\n")
    assert _domain_quarantine_args(tmp_path, quarantine) == [
        "--deselect",
        REAL_TEST,
        "--deselect",
        REAL_TEST.removeprefix("tests/"),
    ]
    workflow = yaml.safe_load((WORKFLOWS / "domain-matrix.yml").read_text())
    events = workflow.get("on", workflow.get(True))  # YAML 1.1 reads "on" as True
    default = events["workflow_call"]["inputs"]["quarantine-file"]["default"]
    assert default == "scripts/ci/quarantine.txt"


def test_local_pre_pr_run_deselects_like_the_gate():
    script = (ROOT / "scripts" / "test_changed.sh").read_text(encoding="utf-8")
    assert "done < <(cat scripts/ci/quarantine.txt" in script
    assert 'deselect+=(--deselect "$node" --deselect "$alt")' in script


# ------------------------------------------- the nightly still runs the entry --


class _Item:
    def __init__(self, nodeid: str):
        self.nodeid = nodeid
        self.markers: list = []

    def add_marker(self, marker):
        self.markers.append(marker)

    def get_closest_marker(self, _name):
        return None


class _Config:
    class hook:  # noqa: N801 - mimics pytest's config.hook namespace
        @staticmethod
        def pytest_deselected(items):
            raise AssertionError(f"deselected {items}")


def _conftest():
    spec = importlib.util.spec_from_file_location(
        "wed_tests_conftest_quarantine", ROOT / "tests" / "conftest.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_nightly_runs_a_quarantined_test_as_non_strict_xfail(tmp_path, monkeypatch):
    conftest = _conftest()
    sample = _write(tmp_path, f"{REAL_TEST}  # issue #7 red on main\n")
    entries = conftest._load_quarantine(sample)
    monkeypatch.setattr(conftest, "_load_quarantine", lambda: entries)
    monkeypatch.setattr(conftest, "_tests_needing_absent_workbooks", frozenset)
    monkeypatch.setenv("WED_NIGHTLY", "1")
    monkeypatch.delenv("WED_FAST_GATE", raising=False)
    items = [_Item(REAL_TEST), _Item("tests/ci/test_other.py::t")]
    conftest.pytest_collection_modifyitems(_Config(), items)
    assert len(items) == 2  # Kept in the run, not deselected.
    (marker,) = items[0].markers
    assert marker.name == "xfail"
    assert marker.kwargs == {
        "reason": "quarantined: issue #7 red on main",
        "strict": False,
    }
    assert items[1].markers == []


def test_nightly_workflow_runs_the_list_and_checks_the_fix_issues():
    workflow = yaml.safe_load((WORKFLOWS / "main-full-run.yml").read_text())
    assert workflow["env"]["WED_NIGHTLY"] == "1"
    job = workflow["jobs"]["full-suite"]
    runs = "\n".join(step.get("run", "") for step in job["steps"])
    assert "--deselect" not in runs and "quarantine.txt" not in runs
    check = next(s for s in job["steps"] if "check_quarantine.py" in s.get("run", ""))
    assert "--closed" in check["run"]
    assert check["if"] == "${{ !cancelled() }}"
    assert check["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert job["permissions"] == {"contents": "read", "issues": "read"}


# ------------------------------------ until the fix merges (issue closed) --


def test_a_line_that_outlives_its_closed_issue_fails(tmp_path, monkeypatch, capsys):
    path = _write(tmp_path, f"{REAL_TEST}  # issue #7\n")
    states = {7: "closed"}
    monkeypatch.setattr(cq, "issue_state", lambda _repo, n, _token: states[n])
    assert cq.main(["--file", str(path), "--closed"]) == 1
    assert "issue #7 is closed" in capsys.readouterr().out
    states[7] = "open"
    assert cq.main(["--file", str(path), "--closed"]) == 0


def test_an_issue_lookup_outage_warns_without_failing(tmp_path, monkeypatch, capsys):
    path = _write(tmp_path, f"{REAL_TEST}  # issue #7\n")

    def offline(*_args):
        raise URLError("offline")

    monkeypatch.setattr(cq, "issue_state", offline)
    assert cq.main(["--file", str(path), "--closed"]) == 0
    assert "::warning::quarantine issue lookup failed" in capsys.readouterr().out
