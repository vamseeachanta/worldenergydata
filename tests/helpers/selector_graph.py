"""One import scan of the checkout per session for the CI selector tests."""

import copy
import functools
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session", autouse=True)
def shared_selector_scan():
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
    checkout_scan = functools.cache(lambda: original(REPO_ROOT))

    def scan(root):
        if Path(root).resolve() != REPO_ROOT:
            return original(root)
        return copy.deepcopy(checkout_scan())

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(package_closure, "scan", scan)
        yield
