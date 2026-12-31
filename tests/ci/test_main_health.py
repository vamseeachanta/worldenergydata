"""Exercise the health command offline, including an unrelated green run."""

import json
import os
import runpy
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ci/main_health.py"


def test_health_filters_match_main_push_workflows():
    workflows = SCRIPT.parents[2] / ".github/workflows"
    filters = runpy.run_path(str(SCRIPT))["PUSH_PATHS"]
    for name, patterns in filters.items():
        source = (workflows / name).read_text(encoding="utf-8")
        workflow = yaml.load(source, Loader=yaml.BaseLoader)
        assert set(patterns) == set(workflow["on"]["push"]["paths"])


def test_main_health(tmp_path):
    gh = tmp_path / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        + """
import datetime, json, os, sys
case = os.environ["CASE"]
endpoint = sys.argv[2]
head = "a" * 40
def run(name, sha=head, result="success"):
    return dict(path=".github/workflows/" + name, id=1, event="push",
                head_sha=sha, status="completed", conclusion=result)
if case == "error":
    sys.exit(1)
if endpoint.endswith("commits/main"):
    print("b"*40 if case == "moving" and os.path.exists("seen") else head)
    if case == "moving": open("seen","w").close()
elif endpoint.endswith("commits/" + head):
    if case.startswith("report"):
        print("reports/lower_tertiary/comprehensive_2026.html")
    elif case == "script":
        print("scripts/ci/main_health.py")
    elif case == "asset":
        print("site_assets/style.css")
    else:
        print("README.md")
elif "event=push" in endpoint and "head_sha="+head in endpoint:
    names = "ci.yml".split()
    runs = [run(name) for name in names]
    if case.startswith("report") or case in ("script", "asset"):
        if case in ("report", "report-no-brand", "asset"):
            runs.append(run("pages.yml"))
        if case in ("report", "report-no-pages", "script"):
            runs.append(run("brand-guard.yml"))
    elif case == "missing":
        runs[0]["head_sha"] = "b" * 40
    elif case == "pending":
        runs[0].update(status="queued", conclusion=None)
    else:
        runs[0]["conclusion"] = "success" if case in ("moving","night") else case
    print(json.dumps(dict(workflow_runs=runs)))
elif "event=schedule" in endpoint:
    night = run("main-full-run.yml")
    if case == "night": night["conclusion"] = "failure"
    night.update(event="schedule", created_at=datetime.datetime.now(datetime.UTC).isoformat())
    print(json.dumps(dict(workflow_runs=[night])))
elif "jobs?" in endpoint:
    print(2)
elif endpoint.endswith("jobs/2/logs"):
    print("FAILED tests/test_value.py::test_case[2] - details")
    print("FAIL tests/js/sample.test.js")
else:
    sys.exit(1)
"""
    )
    gh.chmod(0o700)
    # Route the fake CLI through Python: Windows cannot execute a shebang,
    # and a .cmd wrapper would interpret ampersands in API query strings.
    driver = (
        "import runpy, subprocess, sys\n"
        "real_run = subprocess.run\n"
        "def run(args, **kwargs):\n"
        # The fake CLI needs only the standard library: skip site-packages.
        f"    if args[0] == 'gh': args = [sys.executable, '-I', '-S', {str(gh)!r}, *args[1:]]\n"
        "    return real_run(args, **kwargs)\n"
        "subprocess.run = run\n"
        "sys.argv = sys.argv[1:]\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')\n"
    )
    ssh = tmp_path / "ssh"
    ssh.write_text("#!/bin/sh\nexit 1\n")
    ssh.chmod(0o700)
    healthy = ("success", "report", "script", "asset")
    cases = (
        *healthy,
        "report-no-pages",
        "report-no-brand",
        "report-neither",
        "failure",
        "missing",
        "cancelled",
        "pending",
        "moving",
        "night",
        "error",
    )

    def check(case):
        # The script takes a process lock in the temporary directory: give
        # each concurrent case its own.
        temp = tmp_path / f"temp-{case}"
        temp.mkdir()
        return subprocess.run(
            [sys.executable, "-c", driver, str(SCRIPT), "--dry-run"],
            env={
                **os.environ,
                "CASE": case,
                "PATH": str(tmp_path),
                **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(temp)),
            },
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=15,
        )

    # The cases are independent processes; only "moving" writes and reads
    # its marker file. Run them together and check them in order.
    with ThreadPoolExecutor(max_workers=len(cases)) as pool:
        results = list(pool.map(check, cases))
    for case, result in zip(cases, results):
        data = json.loads(result.stdout)
        assert result.returncode == int(case not in healthy), case
        assert data["healthy"] == (case in healthy), case
        if case in ("report-no-pages", "report-neither"):
            assert "pages.yml missing" in data["problems"]
        if case in ("report-no-brand", "report-neither"):
            assert "brand-guard.yml missing" in data["problems"]
        if case != "error":
            assert data["commit"] == "a" * 40
        if case == "failure":
            assert data["failing_tests"] == [
                "tests/js/sample.test.js",
                "tests/test_value.py::test_case[2]",
            ]


def test_health_lock_excludes_another_process_and_releases(tmp_path):
    """A competing process fails promptly, then acquires after close."""
    lock_report = runpy.run_path(str(SCRIPT))["lock_report"]
    lock_path = tmp_path / "health.lock"
    lock_path.write_bytes(b"lock")
    child = (
        "import runpy, sys\n"
        "lock_report = runpy.run_path(sys.argv[1])['lock_report']\n"
        "with open(sys.argv[2], 'rb') as stream:\n"
        "    try: lock_report(stream)\n"
        "    except OSError: sys.exit(7)\n"
    )

    def attempt():
        return subprocess.run(
            [sys.executable, "-c", child, str(SCRIPT), str(lock_path)],
            capture_output=True,
            text=True,
            timeout=10,
        )

    with lock_path.open("rb") as stream:
        lock_report(stream)
        result = attempt()
        assert result.returncode == 7, result.stdout + result.stderr
    result = attempt()
    assert result.returncode == 0, result.stdout + result.stderr
