"""Offline tests for the #349 readiness matrix builder."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[3] / "scripts/audit/build_readiness_matrix.py"


@pytest.fixture(scope="module")
def builder():
    spec = importlib.util.spec_from_file_location("build_readiness_matrix", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REGISTRY = """COMMAND_FAMILIES = {
    "alpha": CommandFamily(
        module="x",
    ),
    "cost-check": CommandFamily(
        module="y",
    ),
}
"""

SCHEDULER = {
    "jobs": [
        {"name": "beta_refresh", "enabled": True},
        {"name": "gamma_refresh", "enabled": False},
        {"name": "cost_reference_refresh", "enabled": True},
    ]
}

COLLECT = """tests/unit/alpha/test_a.py::test_one
tests/unit/alpha/test_a.py::test_two
tests/unit/beta/test_b.py::test_one
tests/unit/gamma/test_g.py::test_one
tests/unit/delta/test_d.py::test_one
tests/unit/wind/test_w.py::test_one

6 tests collected in 0.1s
"""


def module(name, *, src=True, index=True, manifest=True, catalog="absent", tests=()):
    return {
        "module": name,
        "source_paths": [f"src/worldenergydata/{name}"] if src else [],
        "index": index,
        "manifest": manifest,
        "catalog_status": catalog,
        "tests": list(tests),
        "docs": [],
    }


INVENTORY = {
    "inputs": {"MODULE_INDEX.md": "0" * 64},
    "modules": [
        module("alpha", tests=["tests/unit/alpha/test_a.py"]),
        module("beta", tests=["tests/unit/beta/test_b.py"]),
        module("gamma", tests=["tests/unit/gamma/test_g.py"]),
        module(
            "delta", index=False, manifest=False, tests=["tests/unit/delta/test_d.py"]
        ),
        module(
            "wind", index=False, catalog="empty", tests=["tests/unit/wind/test_w.py"]
        ),
        module("cost_reference", src=False),
        module("orphan", tests=[]),
        module("cost", index=False, tests=[]),
    ],
}


@pytest.fixture(scope="module")
def matrix(builder):
    return builder.build_matrix(
        INVENTORY, COLLECT, REGISTRY, SCHEDULER, date="2026-12-20"
    )


def by_name(matrix):
    return {row["module"]: row for row in matrix["modules"]}


@pytest.mark.parametrize(
    ("name", "lane"),
    [
        ("alpha", "implementation-ready"),  # CLI family
        ("beta", "implementation-ready"),  # enabled scheduler job
        ("gamma", "planning-needed"),  # its only job is disabled
        ("delta", "docs-stale"),  # not in the index
        ("wind", "data-missing"),  # empty catalog entry
        ("cost_reference", "docs-stale"),  # job name, not a package
        ("orphan", "blocked/test-infra-risk"),  # source, no collected test
    ],
)
def test_lane_rules(matrix, name, lane):
    assert by_name(matrix)[name]["lane"] == lane


def test_collected_counts_are_per_module(matrix):
    rows = by_name(matrix)
    assert rows["alpha"]["tests_collected"] == 2
    assert rows["beta"]["tests_collected"] == 1
    assert matrix["evidence"]["tests_collected_total"] == 6


def test_owner_mapping_for_families_and_jobs(matrix):
    rows = by_name(matrix)
    assert rows["cost"]["cli_families"] == ["cost-check"]
    assert rows["cost"]["scheduler_jobs"] == [
        {"job": "cost_reference_refresh", "enabled": True}
    ]
    assert (
        "worldenergydata.cost.monthly_refresh" in rows["cost_reference"]["lane_reason"]
    )


def test_lane_counts_cover_every_module(matrix):
    assert sum(matrix["lanes"].values()) == len(INVENTORY["modules"])


def test_empty_collection_is_refused(builder):
    with pytest.raises(ValueError, match="no 'tests collected' summary"):
        builder.build_matrix(
            INVENTORY, "no tests ran\n", REGISTRY, SCHEDULER, date="2026-12-20"
        )


def test_summary_without_ids_is_refused(builder):
    with pytest.raises(ValueError, match="no test ids"):
        builder.build_matrix(
            INVENTORY,
            "0 tests collected in 0.1s\n",
            REGISTRY,
            SCHEDULER,
            date="2026-12-20",
        )


# Shape of pytest's output when one module fails to import: the other ids are listed.
PARTLY_FAILED = COLLECT.replace(
    "6 tests collected in 0.1s",
    """==================================== ERRORS ====================================
____________ ERROR collecting tests/unit/eta/test_e.py _____________
E   ModuleNotFoundError: No module named 'jsonschema'
=========================== short test summary info ============================
ERROR tests/unit/eta/test_e.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
6 tests collected, 1 error in 0.1s""",
)


@pytest.mark.parametrize(
    "listing",
    [
        PARTLY_FAILED,
        "tests/unit/alpha/test_a.py::test_one\n"
        "tests/unit/alpha/test_a.py::test_two\n"
        "!!!!!!!!!!!!!!!!!!!! KeyboardInterrupt !!!!!!!!!!!!!!!!!!!!\n"
        "2 tests collected in 0.19s\n",
        COLLECT.replace(
            "6 tests collected in 0.1s", "6 tests collected, 2 errors in 0.1s"
        ),
        COLLECT.replace(
            "6 tests collected in 0.1s",
            "ERROR tests/unit/eta/test_e.py\n6 tests collected in 0.1s",
        ),
    ],
    ids=["pytest-output", "keyboard-interrupt", "error-summary", "error-line"],
)
def test_collection_errors_are_refused(builder, listing):
    with pytest.raises(ValueError, match="collection errors"):
        builder.build_matrix(INVENTORY, listing, REGISTRY, SCHEDULER, date="2026-12-20")


def test_empty_registry_is_refused(builder):
    with pytest.raises(ValueError, match="no command families"):
        builder.build_matrix(
            INVENTORY, COLLECT, "COMMAND_FAMILIES = {}\n", SCHEDULER, date="2026-12-20"
        )


def test_clean_summary_with_deselected_tests_is_accepted(builder):
    listing = COLLECT.replace(
        "6 tests collected in 0.1s", "6/7 tests collected (1 deselected) in 0.1s"
    )
    matrix = builder.build_matrix(
        INVENTORY, listing, REGISTRY, SCHEDULER, date="2026-12-20"
    )
    assert matrix["evidence"]["tests_collected_total"] == 6


def test_deselected_summary_with_errors_is_refused(builder):
    listing = COLLECT.replace(
        "6 tests collected in 0.1s",
        "6/7 tests collected (1 deselected), 1 error in 0.1s",
    )
    with pytest.raises(ValueError, match="collection errors"):
        builder.build_matrix(INVENTORY, listing, REGISTRY, SCHEDULER, date="2026-12-20")
