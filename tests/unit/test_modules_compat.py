"""Tests for worldenergydata.modules backward-compatibility shim."""

import importlib
import json
import re
import subprocess
import sys
import textwrap

import pytest


class TestModulesCompat:
    def test_dir_returns_moved_modules(self):
        from worldenergydata import modules
        from worldenergydata._compat import _MOVED_MODULES

        names = dir(modules)
        assert set(names) == _MOVED_MODULES

    def test_getattr_known_module(self, monkeypatch):
        from worldenergydata._compat import _MOVED_MODULES

        if not _MOVED_MODULES:
            pytest.skip("No moved modules configured")

        from worldenergydata import modules

        first_name = min(_MOVED_MODULES)
        canonical_name = f"worldenergydata.{first_name}"
        canonical = importlib.import_module(canonical_name)
        # Exercise first attribute access even if another test imported the alias.
        monkeypatch.delitem(modules.__dict__, first_name, raising=False)
        monkeypatch.setattr(modules, "_attr_warned", set())

        with pytest.warns(DeprecationWarning, match=re.escape(canonical_name)):
            mod = getattr(modules, first_name)
        assert mod is canonical

    def test_getattr_unknown_raises(self):
        from worldenergydata import modules

        with pytest.raises(AttributeError, match="no attribute"):
            _ = modules.nonexistent_module_xyz_12345


@pytest.mark.slow
@pytest.mark.parametrize(
    "suffix", ["", ".analysis", ".analysis.incidents", ".importers", ".processors"]
)
@pytest.mark.parametrize("import_order", ["legacy_first", "canonical_first"])
def test_marine_safety_redirect_identity_and_warning(suffix, import_order, tmp_path):
    """Check real package aliases against independently spelled canonical paths.

    Basis: marine-safety compatibility pack (2026), sections 2 and 5, C5,
    at src/worldenergydata/modules/marine_safety/docs/agent-pack.md.
    Its suffix inventory defines the cases; the expected result is object
    identity plus a DeprecationWarning naming both paths, not a numeric value.
    Each subprocess starts with an empty import/warning cache so prior tests
    cannot satisfy identity or suppress the warning. Both import orders must
    work, and a cached repeat must retain identity without warning again.
    """
    script = textwrap.dedent(
        r"""
        import json
        import sys

        paths, suffix, import_order = sys.argv[1:]
        sys.path[:] = json.loads(paths)

        import importlib
        import re
        import warnings

        import pytest

        legacy_name = "worldenergydata.modules.marine_safety" + suffix
        canonical_name = "worldenergydata.marine_safety" + suffix
        canonical = None
        if import_order == "canonical_first":
            canonical = importlib.import_module(canonical_name)

        message = (
            rf"^{re.escape(legacy_name)} is deprecated\. "
            rf"Use {re.escape(canonical_name)} instead\.$"
        )
        with pytest.warns(DeprecationWarning, match=message):
            legacy = importlib.import_module(legacy_name)
        if canonical is None:
            canonical = importlib.import_module(canonical_name)
        assert legacy is canonical
        assert sys.modules[legacy_name] is canonical
        assert importlib.import_module(canonical_name) is canonical

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            assert importlib.import_module(legacy_name) is canonical
        assert not caught
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", script, json.dumps(sys.path), suffix, import_order],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        pytest.fail(result.stdout + result.stderr)


# Old marine safety paths and the files that declare their exports (#2453).
_MARINE_SAFETY_DECLARATIONS = {
    "analysis": "src/worldenergydata/modules/marine_safety/analysis/__init__.py",
    "analysis.incidents": (
        "src/worldenergydata/modules/marine_safety/analysis/incidents/__init__.py"
    ),
    "importers": "src/worldenergydata/modules/marine_safety/importers/__init__.py",
    "processors": "src/worldenergydata/modules/marine_safety/processors/__init__.py",
}


def _declared_marine_safety_names():
    """Read each literal ``__all__`` from the declaring file, without importing it."""
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    pairs = []
    for suffix, relative in _MARINE_SAFETY_DECLARATIONS.items():
        tree = ast.parse((root / relative).read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                getattr(target, "id", None) == "__all__" for target in node.targets
            ):
                pairs += [(suffix, name) for name in ast.literal_eval(node.value)]
    return pairs


class TestMarineSafetyDeclaredExports:
    def test_fourteen_names_are_declared(self):
        assert len(_declared_marine_safety_names()) == 14

    @pytest.mark.parametrize(
        "suffix, name",
        _declared_marine_safety_names(),
        ids=lambda value: value,
    )
    def test_declared_name_imports_through_the_old_path(self, suffix, name):
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            legacy = importlib.import_module(
                f"worldenergydata.modules.marine_safety.{suffix}"
            )
        canonical = importlib.import_module(f"worldenergydata.marine_safety.{suffix}")

        assert getattr(legacy, name) is getattr(canonical, name)


class TestRedirectErrors:
    """What a caller sees when an old path cannot be served (#2453)."""

    @staticmethod
    def _forget(prefix):
        for name in [
            n for n in sys.modules if n == prefix or n.startswith(prefix + ".")
        ]:
            del sys.modules[name]

    @pytest.fixture
    def probe_dir(self, tmp_path, monkeypatch):
        """Make tmp_path a part of the canonical marine safety package."""
        import worldenergydata.marine_safety as canonical

        monkeypatch.setattr(canonical, "__path__", [*canonical.__path__, str(tmp_path)])
        importlib.invalidate_caches()
        yield tmp_path
        for name in ("_probe_missing_dep",):
            self._forget(f"worldenergydata.marine_safety.{name}")
            self._forget(f"worldenergydata.modules.marine_safety.{name}")

    def test_missing_target_names_the_old_path(self):
        old = "worldenergydata.modules.marine_safety.no_such_module_2453"

        with pytest.raises(ModuleNotFoundError) as caught:
            importlib.import_module(old)

        assert caught.value.name == old

    def test_missing_dependency_of_the_target_is_raised_unchanged(self, probe_dir):
        (probe_dir / "_probe_missing_dep.py").write_text(
            "import wed_no_such_dependency_2453\n", encoding="utf-8"
        )

        with pytest.warns(DeprecationWarning):
            with pytest.raises(ModuleNotFoundError) as caught:
                importlib.import_module(
                    "worldenergydata.modules.marine_safety._probe_missing_dep"
                )

        assert caught.value.name == "wed_no_such_dependency_2453"

    def test_finder_raises_a_dependency_error_met_while_resolving(self, monkeypatch):
        from worldenergydata import _compat

        def failing_find_spec(name, package=None):
            raise ModuleNotFoundError(
                "No module named 'wed_no_such_dependency_2453'",
                name="wed_no_such_dependency_2453",
            )

        finder = _compat._ModulesRedirectFinder()
        monkeypatch.setattr(_compat.importlib.util, "find_spec", failing_find_spec)
        with pytest.raises(ModuleNotFoundError) as caught:
            finder.find_spec("worldenergydata.modules.marine_safety.analysis.x", None)
        monkeypatch.undo()

        assert caught.value.name == "wed_no_such_dependency_2453"

    def test_finder_declines_when_part_of_the_target_is_missing(self, monkeypatch):
        from worldenergydata import _compat

        def missing_parent(name, package=None):
            raise ModuleNotFoundError(
                "No module named 'worldenergydata.marine_safety.gone'",
                name="worldenergydata.marine_safety.gone",
            )

        finder = _compat._ModulesRedirectFinder()
        monkeypatch.setattr(_compat.importlib.util, "find_spec", missing_parent)
        spec = finder.find_spec("worldenergydata.modules.marine_safety.gone.x", None)
        monkeypatch.undo()

        assert spec is None
