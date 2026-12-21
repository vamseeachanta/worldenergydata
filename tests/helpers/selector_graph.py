"""One import scan of the checkout per session for the CI selector tests."""

import copy
import functools
import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def checkout_graph(scan, directory):
    """Publish one complete graph to local xdist workers in this run only."""
    if directory is None or os.name != "posix":
        return scan(REPO_ROOT)

    import fcntl

    snapshot = directory / "selector-graph.json"
    with (directory / "selector-graph.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if snapshot.exists():
            return json.loads(snapshot.read_text(encoding="utf-8"))
        graph = scan(REPO_ROOT)
        pending = snapshot.with_suffix(".tmp")
        pending.write_text(json.dumps(graph), encoding="utf-8")
        pending.replace(snapshot)
        return graph


@pytest.fixture(scope="session", autouse=True)
def shared_selector_scan(pytestconfig, tmp_path_factory):
    """Reuse ``package_closure.scan`` results for this checkout.

    Each scan parses every package source file (2 s or more) and the checkout
    does not change during a session. Synthetic trees are still scanned every
    time, and a test that patches ``scan`` itself sees only its own patch.
    """
    folder = str(REPO_ROOT / "scripts" / "ci")
    if folder not in sys.path:
        sys.path.append(folder)
    import package_closure

    original = package_closure.scan
    # Sibling worker directories share the controller's per-run temporary root.
    directory = None
    if hasattr(pytestconfig, "workerinput"):
        directory = tmp_path_factory.getbasetemp().parent
    checkout_scan = functools.cache(lambda: checkout_graph(original, directory))

    def scan(root):
        if Path(root).resolve() != REPO_ROOT:
            return original(root)
        return copy.deepcopy(checkout_scan())

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(package_closure, "scan", scan)
        yield scan
