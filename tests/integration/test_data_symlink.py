"""Integration tests for symlink-based data flow.

These tests verify the partial-symlink data architecture introduced by #359:
- Git repo holds smaller modules in-tree (BSEE current, paleowells,
  marine_safety, vessel_hull_models, schemas, catalogs — ~389 MB total)
- /mnt/ace/worldenergydata/data/ holds the bulk relocated subtrees
  (HSE raw 6.7 GB, BSEE bin 2.5 GB, BSEE zip 230 MB)
- scripts/setup-data-link.sh wires the relocated subtrees as PER-PATH
  symlinks INSIDE the repo's data/ tree (NOT a whole-tree symlink — that
  would erase access to the in-tree modules)

Resolution order tested (from data_resolver.py):
1. WED_DATA_ROOT environment variable (explicit override)
2. Repo's data/ directory (which contains per-subtree symlinks for the
   relocated paths and real directories for everything else)
3. DataNotFoundError if neither resolves
"""

from __future__ import annotations

import stat
import subprocess
from pathlib import Path

import pytest

from worldenergydata.common.data_resolver import (
    DataNotFoundError,
    _clear_cache,
    get_data_root,
    get_module_data,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
SETUP_SCRIPT = PROJECT_ROOT / "scripts" / "setup-data-link.sh"

# Subtrees that scripts/setup-data-link.sh links into the repo's data/ tree,
# as paths below data/ in the repo and below the external data root.
RELOCATED_SUBTREES = ("modules/bsee/bin", "modules/bsee/zip", "modules/hse/raw")


@pytest.fixture(autouse=True)
def _clear_resolver_cache():
    """Clear the lru_cache on get_data_root before each test."""
    _clear_cache()
    yield
    _clear_cache()


# ---------------------------------------------------------------------------
# a) Script existence
# ---------------------------------------------------------------------------


def test_setup_data_link_script_exists():
    """Verify setup-data-link.sh is present and executable."""
    assert SETUP_SCRIPT.exists(), f"Missing: {SETUP_SCRIPT}"
    mode = SETUP_SCRIPT.stat().st_mode
    assert mode & stat.S_IXUSR, "setup-data-link.sh is not executable (user)"


# ---------------------------------------------------------------------------
# b) The setup script links the relocated subtrees
#
# These run the script on a throwaway project and data root. Whether a given
# machine has run it is a deployment question: ask `setup-data-link.sh --check`.
# ---------------------------------------------------------------------------


@pytest.fixture
def linked_project(tmp_path):
    """A project with the setup script, and a populated external data root."""
    project = tmp_path / "project"
    (project / "scripts").mkdir(parents=True)
    script = project / "scripts" / SETUP_SCRIPT.name
    script.write_bytes(SETUP_SCRIPT.read_bytes())
    (project / "pyproject.toml").write_text("[project]\nname='test'\n")
    external = tmp_path / "external" / "data"
    for subtree in RELOCATED_SUBTREES:
        (external / subtree).mkdir(parents=True)
        (external / subtree / "sample.bin").write_text(subtree)
        (project / "data" / subtree).parent.mkdir(parents=True, exist_ok=True)

    def run(*options):
        return subprocess.run(
            ["bash", str(script), str(external), *options],
            capture_output=True,
            text=True,
            check=False,
        )

    return project, external, run


@pytest.mark.integration
def test_setup_script_links_each_relocated_subtree(linked_project, monkeypatch):
    """BSEE bin, BSEE zip and HSE raw are readable through the resolver."""
    import worldenergydata.common.data_resolver as dr

    project, external, run = linked_project
    result = run()
    assert result.returncode == 0, result.stderr
    monkeypatch.delenv("WED_DATA_ROOT", raising=False)
    monkeypatch.setattr(dr, "_get_project_root", lambda: project)
    for subtree in RELOCATED_SUBTREES:
        _, module, folder = subtree.split("/")
        link = get_module_data(module) / folder
        assert link.is_symlink()
        assert link.resolve() == (external / subtree).resolve()
        assert (link / "sample.bin").read_text() == subtree
    again = run()
    assert again.returncode == 0
    assert "0 created, 0 repaired, 3 already-correct" in again.stdout


@pytest.mark.integration
def test_setup_script_check_changes_nothing(linked_project):
    project, _, run = linked_project
    result = run("--check")
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("WOULD CREATE") == len(RELOCATED_SUBTREES)
    assert not any((project / "data" / s).exists() for s in RELOCATED_SUBTREES)


@pytest.mark.integration
def test_setup_script_repairs_wrong_links_and_keeps_real_files(linked_project):
    """A wrong link is replaced; a real folder with content is never replaced."""
    project, external, run = linked_project
    wrong, real, _ = (project / "data" / s for s in RELOCATED_SUBTREES)
    wrong.symlink_to(external)
    real.mkdir()
    (real / "mine.txt").write_text("keep")
    result = run()
    assert result.returncode == 1
    assert "refusing to replace" in result.stderr
    assert wrong.resolve() == (external / RELOCATED_SUBTREES[0]).resolve()
    assert (real / "mine.txt").read_text() == "keep"


@pytest.mark.integration
def test_setup_script_reports_a_missing_target(linked_project):
    _, external, run = linked_project
    (external / RELOCATED_SUBTREES[2] / "sample.bin").unlink()
    (external / RELOCATED_SUBTREES[2]).rmdir()
    result = run()
    assert result.returncode == 1
    assert "Target missing for data/modules/hse/raw" in result.stderr


@pytest.mark.integration
def test_data_root_is_repo_data_dir():
    """data/ itself is a real directory (NOT a whole-tree symlink) under the partial-symlink topology."""
    root = get_data_root()
    assert root.is_dir()
    assert not DATA_DIR.is_symlink(), (
        "data/ should be a real directory under the partial-symlink topology; "
        "if it's a whole-tree symlink, that's the pre-#359 design that erases "
        "access to in-repo modules. Run scripts/setup-data-link.sh after "
        "removing the whole-tree symlink."
    )


# ---------------------------------------------------------------------------
# c) WED_DATA_ROOT env var override
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_data_resolver_with_env_var_override(monkeypatch, tmp_path):
    """WED_DATA_ROOT overrides both symlink and local data/ directory."""
    monkeypatch.setenv("WED_DATA_ROOT", str(tmp_path))
    root = get_data_root()
    assert root == tmp_path


# ---------------------------------------------------------------------------
# d) Graceful degradation — no symlink, no env var
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_graceful_degradation_no_symlink(monkeypatch, tmp_path):
    """Without a symlink or env var, resolver falls back to local data/ dir."""
    # Remove WED_DATA_ROOT if set
    monkeypatch.delenv("WED_DATA_ROOT", raising=False)

    # Create a fake project layout with a plain data/ directory
    fake_project = tmp_path / "project"
    fake_project.mkdir()
    (fake_project / "pyproject.toml").write_text("[project]\nname='test'\n")
    (fake_project / "data").mkdir()

    # Temporarily patch _get_project_root to return our fake project
    import worldenergydata.common.data_resolver as dr

    monkeypatch.setattr(dr, "_get_project_root", lambda: fake_project)

    root = get_data_root()
    assert root == fake_project / "data"


# ---------------------------------------------------------------------------
# e) Broken symlink handling
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_symlink_target_unavailable(monkeypatch, tmp_path):
    """A broken symlink (target missing) raises DataNotFoundError."""
    monkeypatch.delenv("WED_DATA_ROOT", raising=False)

    # Create a fake project with a broken data symlink
    fake_project = tmp_path / "project"
    fake_project.mkdir()
    (fake_project / "pyproject.toml").write_text("[project]\nname='test'\n")

    broken_target = tmp_path / "nonexistent_data_dir"
    (fake_project / "data").symlink_to(broken_target)

    import worldenergydata.common.data_resolver as dr

    monkeypatch.setattr(dr, "_get_project_root", lambda: fake_project)

    with pytest.raises(DataNotFoundError, match="does not exist"):
        get_data_root()
