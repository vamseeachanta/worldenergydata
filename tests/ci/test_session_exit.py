"""The test session's exit handler and its effect on interpreter shutdown."""

import gc
import importlib.util
import weakref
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


def test_heap_freeze_moves_tracked_objects_out_of_collection():
    conftest = _load_conftest()
    try:
        conftest._freeze_heap_before_interpreter_exit()
        assert gc.get_freeze_count() > 0
    finally:
        gc.unfreeze()



def test_collection_finish_freezes_the_collected_session():
    conftest = _load_conftest()
    try:
        conftest.pytest_collection_finish(session=None)
        assert gc.get_freeze_count() > 0
        # A reference cycle made after the freeze is still collected.
        class Node:
            pass

        made_later = Node()
        made_later.self = made_later
        alive = weakref.ref(made_later)
        del made_later
        gc.collect()
        assert alive() is None
    finally:
        gc.unfreeze()
