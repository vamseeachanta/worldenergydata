"""
Test suite analyzer for identifying cleanup opportunities.
"""

import ast
import hashlib
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

from worldenergydata.common.logging import get_logger
from worldenergydata.common.validation import EnumRule, RequiredRule

logger = get_logger(__name__)


class TestAnalyzer:
    """Analyze test suite for cleanup opportunities."""

    def __init__(self, test_dir: Path):
        """
        Initialize test analyzer.

        Args:
            test_dir: Root directory of test suite
        """
        self.test_dir = Path(test_dir)
        self.test_files: List[Path] = []
        self.test_methods: Dict[str, List[str]] = {}
        self.duplicate_tests: List[Tuple[str, str]] = []
        self.obsolete_tests: List[str] = []
        self.redundant_tests: List[str] = []

    def analyze(self, *, obsolete_tests: list[str] | tuple[str, ...] = ()) -> Dict:
        """Analyze test_*.py modules once per physical file.

        obsolete_tests must be a list or tuple of exact file::test_name strings
        for unambiguous top-level synchronous tests. Hard links, repeated paths,
        symlinks and their targets (including linked directories) are ineligible.
        """
        if not isinstance(obsolete_tests, (list, tuple)):
            raise TypeError("obsolete_tests must be a list or tuple of test IDs")

        # A link can have another name (e.g. active_test.py) or point to a
        # directory that rglob won't descend into. Never follow it to find IDs.
        modules = {}
        protected = set()
        for path in self.test_dir.rglob("*"):
            try:
                if path.is_symlink():
                    protected.add(path.resolve(strict=True))
                    continue
                if not path.match("test_*.py"):
                    continue
                info = path.stat()
            except (OSError, RuntimeError) as exc:
                logger.error(f"Error identifying {path}: {exc}")
                continue
            # Junctions may also expose the same module through multiple paths.
            key = info.st_dev, info.st_ino
            if key in modules:
                protected.add(modules[key].absolute())
            else:
                modules[key] = path

        self.test_files = list(modules.values())
        self.test_methods = {}
        self.duplicate_tests = []
        self.obsolete_tests = []
        self.redundant_tests = []
        eligible = set()
        for path in self.test_files:
            ids = self._analyze_file(path)
            absolute = path.absolute()
            if absolute not in protected and protected.isdisjoint(absolute.parents):
                eligible.update(ids)

        selection = EnumRule("obsolete_tests", eligible)
        for test_id in obsolete_tests:
            if not isinstance(test_id, str) or not selection.validate(test_id).is_valid:
                raise ValueError(
                    f"obsolete_tests requires an exact, unique file::test_name, got {test_id!r}"
                )
        self.obsolete_tests = list(dict.fromkeys(obsolete_tests))

        # Find duplicates
        self._find_duplicate_tests()

        # Find redundant tests
        self._find_redundant_tests()

        return self._generate_report()

    def _analyze_file(self, file_path: Path) -> set[str]:
        """Read a UTF-8 test module given a Path. Unreadable files yield no IDs."""
        if not isinstance(file_path, Path):
            raise TypeError("file_path must be a Path")
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

            # Parse AST
            tree = ast.parse(content)

            # Extract test methods
            test_methods = []
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    if node.name.startswith("test_"):
                        test_methods.append(node.name)

            self.test_methods[str(file_path)] = test_methods

            # A parent junction can redirect a path even when the file has one link.
            if (
                file_path.resolve(strict=True) != file_path.absolute()
                or file_path.stat().st_nlink != 1
                or "::" in str(file_path)
            ):
                return set()
            counts = Counter(test_methods)
            return {
                f"{file_path}::{node.name}"
                for node in tree.body
                if isinstance(node, ast.FunctionDef) and counts[node.name] == 1
            }
        except Exception as e:
            logger.error(f"Error analyzing {file_path}: {e}")
            return set()

    def _find_duplicate_tests(self):
        """Find duplicate test implementations."""
        test_signatures = {}

        for file_path in self.test_files:
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    content = f.read()

                tree = ast.parse(content)

                for node in ast.walk(tree):
                    if isinstance(node, ast.FunctionDef) and node.name.startswith(
                        "test_"
                    ):
                        # Generate signature hash
                        body_dump = ast.dump(node)
                        # Remove names to find structural duplicates
                        body_normalized = re.sub(
                            r"name=\'[^\']+\'", "name=''", body_dump
                        )
                        signature = hashlib.md5(
                            body_normalized.encode(), usedforsecurity=False
                        ).hexdigest()

                        test_id = f"{file_path}::{node.name}"

                        if signature in test_signatures:
                            self.duplicate_tests.append(
                                (test_signatures[signature], test_id)
                            )
                        else:
                            test_signatures[signature] = test_id

            except Exception as e:
                logger.error(f"Error finding duplicates in {file_path}: {e}")

    def _find_redundant_tests(self):
        """Find tests that test the same functionality."""
        # Group tests by similar names
        test_groups = defaultdict(list)

        for file_path, methods in self.test_methods.items():
            for method in methods:
                # Extract core test name
                core_name = re.sub(
                    r"test_(.+?)(_\d+|_variant.*|_case.*|_version.*)?$", r"\1", method
                )
                test_groups[core_name].append(f"{file_path}::{method}")

        # Find groups with multiple similar tests
        for core_name, tests in test_groups.items():
            if len(tests) > 3:  # More than 3 similar tests might be redundant
                self.redundant_tests.extend(tests)

    def _generate_report(self) -> Dict:
        """Generate analysis report."""
        total_tests = sum(len(methods) for methods in self.test_methods.values())

        return {
            "summary": {
                "total_files": len(self.test_files),
                "total_tests": total_tests,
                "duplicate_tests": len(self.duplicate_tests),
                "obsolete_tests": len(self.obsolete_tests),
                "redundant_tests": len(set(self.redundant_tests)),
            },
            "details": {
                "duplicates": self.duplicate_tests,
                "obsolete": self.obsolete_tests,
                "redundant": list(set(self.redundant_tests)),
            },
            "recommendations": self._generate_recommendations(),
        }

    def _generate_recommendations(self) -> List[str]:
        """Generate cleanup recommendations."""
        recommendations = []

        if self.duplicate_tests:
            recommendations.append(
                f"Remove {len(self.duplicate_tests)} duplicate tests to reduce maintenance burden"
            )

        if self.obsolete_tests:
            recommendations.append(
                f"Archive or remove {len(self.obsolete_tests)} obsolete tests"
            )

        if self.redundant_tests:
            unique_redundant = len(set(self.redundant_tests))
            recommendations.append(
                f"Consolidate {unique_redundant} redundant tests into parameterized tests"
            )

        # Check for test organization
        if len(self.test_files) > 50:
            recommendations.append(
                "Consider organizing tests into subdirectories by module or feature"
            )

        # Check for test naming
        poorly_named = sum(
            1
            for methods in self.test_methods.values()
            for method in methods
            if len(method) < 10
            or not method.replace("test_", "").replace("_", "").isalnum()
        )

        if poorly_named > 10:
            recommendations.append(
                f"Improve naming for {poorly_named} tests to be more descriptive"
            )

        return recommendations


class TestCleaner:
    """Clean up test suite based on analysis."""

    def __init__(self, test_dir: Path):
        """
        Initialize test cleaner.

        Args:
            test_dir: Root directory of test suite
        """
        self.test_dir = Path(test_dir)
        self.archive_dir = self.test_dir / "archived_tests"
        self.cleanup_log = []

    def archive_tests(self, test_list: list[str] | tuple[str, ...]) -> None:
        """Archive a list or tuple of exact, eligible file::test_name strings.

        Validate the entire selection against the current suite before writing.
        A duplicate report can include linked files that are unsafe to edit.
        """
        analysis = TestAnalyzer(self.test_dir).analyze(obsolete_tests=test_list)
        selected = analysis["details"]["obsolete"]
        if not selected:
            return

        tests_by_file = defaultdict(list)
        for test_id in selected:
            file_path, method = test_id.split("::", 1)
            tests_by_file[file_path].append(method)

        self.archive_dir.mkdir(exist_ok=True)
        for file_path, methods in tests_by_file.items():
            self._archive_from_file(Path(file_path), methods)

    def _archive_from_file(self, file_path: Path, methods: List[str]):
        """Verify a complete backup, including helpers, before removing tests."""
        original = file_path.read_bytes()
        tree = ast.parse(original)
        archived = [
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name in methods
        ]
        if not archived:
            return

        # Keep all other source lines, including comments and fixture definitions.
        lines = original.splitlines(keepends=True)
        for node in reversed(archived):
            first = node.decorator_list[0] if node.decorator_list else node
            del lines[first.lineno - 1 : node.end_lineno]
        remaining = b"".join(lines)
        compile(remaining, str(file_path), "exec")

        archive_file = self.archive_dir / f"archived_{file_path.name}"
        with archive_file.open("xb") as archive:
            archive.write(original)
        if archive_file.read_bytes() != original:
            raise OSError(f"Archive verification failed for {file_path}")

        file_path.write_bytes(remaining)
        for node in archived:
            self.cleanup_log.append(f"Archived: {file_path}::{node.name}")

    def remove_empty_files(self):
        """Remove only empty or whitespace-only test files."""
        for test_file in self.test_dir.rglob("test_*.py"):
            try:
                with open(test_file, "r", encoding="utf-8") as f:
                    content = f.read()

                if not content.strip():
                    test_file.unlink()
                    self.cleanup_log.append(f"Removed empty file: {test_file}")

            except Exception as e:
                logger.error(f"Error checking {test_file}: {e}")

    def consolidate_imports(self) -> None:
        """Leave imports untouched for compatibility. Their order can affect tests."""

    def generate_cleanup_report(self) -> str:
        """Generate cleanup report."""
        report = ["Test Suite Cleanup Report", "=" * 50, ""]

        if self.cleanup_log:
            report.append("Actions Performed:")
            for action in self.cleanup_log:
                report.append(f"  - {action}")
        else:
            report.append("No cleanup actions performed")

        report.append("")
        report.append(f"Archive directory: {self.archive_dir}")

        return "\n".join(report)


def analyze_and_cleanup(
    test_dir: str | Path,
    dry_run: bool = True,
    *,
    obsolete_tests: list[str] | tuple[str, ...] = (),
) -> Dict:
    """
    Analyze and optionally clean up the test suite without reordering imports.

    Args:
        test_dir: Nonblank string or Path naming an existing test directory.
        dry_run: Python bool. Only False applies the cleanup.
        obsolete_tests: List or tuple of exact IDs using the discovered path,
            e.g. [f"{Path('tests') / 'test_a.py'}::test_old"] for test_dir="tests".
            By default no functions are archived.

    Returns:
        Analysis results and cleanup report
    """
    if not isinstance(test_dir, (str, Path)):
        raise TypeError("test_dir must be a string or Path")
    if not RequiredRule("test_dir").validate(str(test_dir)).is_valid:
        raise ValueError("test_dir must not be blank")
    if not isinstance(dry_run, bool):
        raise TypeError("dry_run must be a boolean")
    test_path = Path(test_dir)
    if not test_path.is_dir():
        raise ValueError("test_dir must name an existing directory")

    # Analyze
    analyzer = TestAnalyzer(test_path)
    analysis = analyzer.analyze(obsolete_tests=obsolete_tests)

    # Clean up if not dry run
    cleanup_report = None
    if dry_run is False:
        cleaner = TestCleaner(test_path)

        # Archive obsolete tests
        if analysis["details"]["obsolete"]:
            cleaner.archive_tests(analysis["details"]["obsolete"])

        # Remove empty files
        cleaner.remove_empty_files()

        cleanup_report = cleaner.generate_cleanup_report()

    return {"analysis": analysis, "cleanup_report": cleanup_report, "dry_run": dry_run}
