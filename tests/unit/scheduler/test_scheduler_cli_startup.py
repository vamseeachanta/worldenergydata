"""Startup/import-surface tests for scheduler no-op CLI paths.

These tests protect issue #353: scheduler help/no-op imports must not eagerly
load data-source job adapters or their heavy dependencies.
"""

from __future__ import annotations

import builtins
import importlib
import sys
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

SCHEDULER_CLI_MODULES = ("worldenergydata.scheduler.cli",)

HEAVY_JOB_MODULE_PREFIXES = (
    "worldenergydata.scheduler.jobs.bsee_refresh",
    "worldenergydata.scheduler.jobs.sodir_refresh",
    "worldenergydata.scheduler.jobs.eia_us_refresh",
    "worldenergydata.scheduler.jobs.brazil_anp_refresh",
    "worldenergydata.scheduler.jobs.ukcs_refresh",
    "worldenergydata.scheduler.jobs.metocean_refresh",
    "worldenergydata.scheduler.jobs.lng_terminals_refresh",
    "worldenergydata.scheduler.jobs.spain_cores_refresh",
)

DATA_SOURCE_MODULE_PREFIXES = ("worldenergydata.spain",)


@contextmanager
def _fresh_modules(prefixes: tuple[str, ...]) -> Iterator[None]:
    """Temporarily remove matching modules so imports exercise startup code."""
    saved = {
        name: module
        for name, module in list(sys.modules.items())
        if name == prefixes
        or any(name == prefix or name.startswith(f"{prefix}.") for prefix in prefixes)
    }
    # Importing a submodule also rebinds it on its parent package. Restore both,
    # or later tests can see one copy through the package and another through
    # ``sys.modules``.
    saved_attributes = [
        (sys.modules[parent], child, vars(sys.modules[parent])[child])
        for parent, _, child in (name.rpartition(".") for name in saved)
        if parent in sys.modules and child in vars(sys.modules[parent])
    ]
    for name in saved:
        sys.modules.pop(name, None)
    try:
        yield
    finally:
        for name in list(sys.modules):
            if any(
                name == prefix or name.startswith(f"{prefix}.") for prefix in prefixes
            ):
                sys.modules.pop(name, None)
        sys.modules.update(saved)
        for package, child, value in saved_attributes:
            setattr(package, child, value)


@contextmanager
def _forbid_imports(prefixes: tuple[str, ...]) -> Iterator[None]:
    """Raise if any forbidden module prefix is imported."""
    original_import = builtins.__import__

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if any(name == prefix or name.startswith(f"{prefix}.") for prefix in prefixes):
            raise AssertionError(f"forbidden eager import: {name}")
        return original_import(name, globals, locals, fromlist, level)

    builtins.__import__ = guarded_import
    try:
        yield
    finally:
        builtins.__import__ = original_import


def test_fresh_modules_restores_the_package_attribute():
    """Both routes to the CLI module must give the same object afterwards."""
    name = SCHEDULER_CLI_MODULES[0]
    original = importlib.import_module(name)
    with _fresh_modules(SCHEDULER_CLI_MODULES):
        assert importlib.import_module(name) is not original
    assert sys.modules[name] is original
    assert sys.modules["worldenergydata.scheduler"].cli is original


def test_scheduler_cli_module_import_does_not_import_refresh_jobs():
    """Importing the scheduler CLI must be cheap and avoid job adapters."""
    forbidden = HEAVY_JOB_MODULE_PREFIXES + DATA_SOURCE_MODULE_PREFIXES
    prefixes = SCHEDULER_CLI_MODULES + forbidden
    with _fresh_modules(prefixes), _forbid_imports(forbidden):
        module = importlib.import_module("worldenergydata.scheduler.cli")

    assert hasattr(module, "main")


def test_scheduler_cli_no_args_does_not_import_refresh_jobs():
    """The no-arg usage path must not pay data-source import cost."""
    forbidden = HEAVY_JOB_MODULE_PREFIXES + DATA_SOURCE_MODULE_PREFIXES
    prefixes = SCHEDULER_CLI_MODULES + forbidden
    with _fresh_modules(prefixes), _forbid_imports(forbidden):
        module = importlib.import_module("worldenergydata.scheduler.cli")
        with pytest.raises(SystemExit) as exc_info:
            module.main([])

    assert exc_info.value.code == 0


def test_fresh_import_leaves_no_second_copy_of_the_cli():
    """A later test that patches the CLI must patch the module the code uses."""
    before = importlib.import_module("worldenergydata.scheduler.cli")
    with _fresh_modules(SCHEDULER_CLI_MODULES):
        assert importlib.import_module("worldenergydata.scheduler.cli") is not before

    import worldenergydata.scheduler.cli as cli

    assert cli is before
    assert sys.modules["worldenergydata.scheduler.cli"] is before
