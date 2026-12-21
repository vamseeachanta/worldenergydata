"""The test session's exit handler and its effect on interpreter shutdown."""

import importlib.util
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_conftest():
    spec = importlib.util.spec_from_file_location(
        "wed_tests_conftest_exit", REPO_ROOT / "tests" / "conftest.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_configure_registers_the_heap_freeze(monkeypatch):
    conftest = _load_conftest()
    registered = []
    monkeypatch.setattr(conftest.atexit, "register", registered.append)
    monkeypatch.setattr(conftest, "_configure_tree_guard", lambda config: None)

    class Config:
        @staticmethod
        def getoption(name):
            return None

    conftest.pytest_configure(Config())
    assert registered == [conftest._freeze_heap_before_interpreter_exit]


def _run_in_fresh_interpreter(body):
    """Run ``body`` with the conftest loaded as ``conftest`` in a new process.

    ``gc.freeze`` and ``gc.unfreeze`` act on the whole process; run here, a
    test would unfreeze the pytest session that ran it.
    """
    code = (
        "import gc, importlib.util, sys, weakref\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "spec = importlib.util.spec_from_file_location('c', sys.argv[2])\n"
        "conftest = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(conftest)\n" + body
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            code,
            str(REPO_ROOT),
            str(REPO_ROOT / "tests" / "conftest.py"),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr


def test_heap_freeze_moves_tracked_objects_out_of_collection():
    _run_in_fresh_interpreter(
        "conftest._freeze_heap_before_interpreter_exit()\n"
        "assert gc.get_freeze_count() > 0\n"
    )


def test_collection_finish_freezes_the_collected_session():
    _run_in_fresh_interpreter(
        "conftest.pytest_collection_finish(session=None)\n"
        "assert gc.get_freeze_count() > 0\n"
        "class Node:\n"
        "    pass\n"
        "made_later = Node()\n"
        "made_later.self = made_later\n"
        "alive = weakref.ref(made_later)\n"
        "del made_later\n"
        "gc.collect()\n"
        "assert alive() is None, 'a cycle made after the freeze was not collected'\n"
    )
