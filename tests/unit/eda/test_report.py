"""Independent fixtures for the evidence-only EDA report; no EDA tool is run."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/eda/report.py"
spec = importlib.util.spec_from_file_location("eda_report", SCRIPT)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

# Python 3 hashlib documentation, Usage example (retrieved 2026-10-19):
# https://docs.python.org/3/library/hashlib.html#usage
HASH_INPUT = b"Nobody inspects the spammish repetition"
HASH_EXPECTED = "031edd7d41651593c5fe5c006fa5752b37fddff7bc4e843aa6af0c950f4b9406"


def manifest(tmp_path, **updates):
    data = {"provenance": {}, "artifacts": {}, "observations": {}}
    data.update(updates)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_missing_evidence_never_passes(tmp_path):
    text = report.build_report(manifest(tmp_path))
    for category in ("Timing", "Area", "Power", "DRC", "LVS"):
        assert f"| {category} | NOT_EVALUATED |" in text
    for artifact in (
        "rtl",
        "config",
        "metrics",
        "timing",
        "power",
        "drc",
        "lvs",
        "def",
        "gds",
        "log",
    ):
        assert f"| {artifact} | NOT_EVALUATED |" in text
    assert "PASS" not in text
    assert "No flow was executed" in text
    assert "Revision history" in text
    assert "No report revisions supplied by the manifest." in text
    assert "| Initial | 2026-10-19 |" not in text


def test_published_digest_and_replay_are_deterministic(tmp_path):
    """Expected SHA-256 is the published Python hashlib Usage vector above."""
    (tmp_path / "design.v").write_bytes(HASH_INPUT)
    path = manifest(
        tmp_path, artifacts={"rtl": {"path": "design.v", "sha256": HASH_EXPECTED}}
    )
    first = report.build_report(path)
    assert HASH_EXPECTED in first
    assert "| rtl | PRESENT |" in first
    assert first == report.build_report(path)


def test_digest_mismatch_is_a_hard_error(tmp_path):
    (tmp_path / "design.v").write_bytes(HASH_INPUT + b"changed")
    path = manifest(
        tmp_path, artifacts={"rtl": {"path": "design.v", "sha256": HASH_EXPECTED}}
    )
    with pytest.raises(ValueError, match="digest mismatch: rtl"):
        report.build_report(path)


def test_metrics_are_reported_with_exact_key_unit_and_basis(tmp_path):
    """Hand calculation: slack = required - arrival = 12.0 - 14.5 = -2.5 ns.

    OpenLane Newcomers, STA (rolling docs, retrieved 2026-10-19) explains
    required/actual arrival and negative slack. These are synthetic test inputs,
    not measured silicon results; no acceptance threshold is inferred.
    https://openlane2.readthedocs.io/en/latest/getting_started/newcomers/index.html#sta
    """
    (tmp_path / "metrics.json").write_text('{"example_setup_slack": -2.5}')
    path = manifest(
        tmp_path,
        artifacts={"metrics": {"path": "metrics.json"}},
        observations={
            "timing": {
                "key": "example_setup_slack",
                "unit": "ns",
                "basis": "synthetic hand calculation",
            }
        },
    )
    text = report.build_report(path)
    assert "| Timing | REPORTED | -2.5 ns |" in text
    assert "example_setup_slack" in text
    assert "synthetic hand calculation" in text
    assert "| LVS | NOT_EVALUATED |" in text
    assert "PASS" not in text


@pytest.mark.parametrize("value", [0, -2.5, 12.0])
def test_finite_values_including_zero_are_preserved(tmp_path, value):
    """Literal serialization cases, not engineering constants or limits."""
    (tmp_path / "metrics.json").write_text(json.dumps({"test": value}))
    path = manifest(
        tmp_path,
        artifacts={"metrics": {"path": "metrics.json"}},
        observations={
            "area": {"key": "test", "unit": "test-unit", "basis": "literal fixture"}
        },
    )
    assert f"REPORTED | {value} test-unit" in report.build_report(path)


@pytest.mark.parametrize(
    "value", [None, True, "0", [], {}, float("nan"), float("inf"), float("-inf")]
)
def test_invalid_metric_values_fail_closed(tmp_path, value):
    (tmp_path / "metrics.json").write_text(json.dumps({"test": value}))
    path = manifest(
        tmp_path,
        artifacts={"metrics": {"path": "metrics.json"}},
        observations={
            "drc": {"key": "test", "unit": "count", "basis": "literal fixture"}
        },
    )
    with pytest.raises(ValueError, match="finite numeric data"):
        report.build_report(path)


def test_missing_metric_key_is_not_evaluated(tmp_path):
    (tmp_path / "metrics.json").write_text("{}")
    path = manifest(
        tmp_path,
        artifacts={"metrics": {"path": "metrics.json"}},
        observations={
            "power": {"key": "absent", "unit": "W", "basis": "literal fixture"}
        },
    )
    assert "| Power | NOT_EVALUATED |" in report.build_report(path)


@pytest.mark.parametrize(
    "relative",
    [
        "../outside",
        "/absolute",
        "a/../../outside",
        "C:\\outside",
        "a\\b",
        "./design.v",
        "a//b",
    ],
)
def test_artifact_paths_are_confined(tmp_path, relative):
    path = manifest(tmp_path, artifacts={"rtl": {"path": relative}})
    with pytest.raises(ValueError, match="relative artifact path"):
        report.build_report(path)


def test_symlink_escape_is_rejected(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.v"
    outside.write_bytes(HASH_INPUT)
    (root / "design.v").symlink_to(outside)
    path = manifest(root, artifacts={"rtl": {"path": "design.v"}})
    with pytest.raises(ValueError, match="escapes evidence root"):
        report.build_report(path)


@pytest.mark.parametrize(
    "content",
    [
        '{"provenance":{},"provenance":{}}',
        '{"artifacts": NaN}',
        '{"artifacts": Infinity}',
        '{"artifacts": -Infinity}',
        "[]",
    ],
)
def test_ambiguous_or_invalid_json_is_rejected(tmp_path, content):
    path = tmp_path / "manifest.json"
    path.write_text(content)
    with pytest.raises((TypeError, ValueError)):
        report.build_report(path)


@pytest.mark.parametrize(
    "updates",
    [
        {"extra": {}},
        {"artifacts": {"unknown": {"path": "a"}}},
        {"observations": {"timing": {"key": "test", "unit": "ns"}}},
        {"provenance": {"openlane_version": True}},
        {"artifacts": {"rtl": {"path": "a", "sha256": "bad"}}},
        {"observations": {"power": {"key": "test", "unit": "", "basis": "test"}}},
    ],
)
def test_schema_errors_are_rejected(tmp_path, updates):
    with pytest.raises(ValueError):
        report.build_report(manifest(tmp_path, **updates))


def test_table_text_is_escaped(tmp_path):
    text = report.build_report(
        manifest(tmp_path, provenance={"openlane_version": "<script>|`line\nnext"})
    )
    assert "<script>" not in text
    assert "&lt;script&gt;&#124;&#96;line next" in text


def test_cli_replays_committed_sample():
    sample = ROOT / "docs/examples/eda"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(sample / "manifest.json")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == (sample / "report.md").read_text(encoding="utf-8")


def test_redirected_cli_writes_utf8_with_legacy_stdout(tmp_path):
    (tmp_path / "metrics.json").write_text('{"area": 125.5}', encoding="utf-8")
    path = manifest(
        tmp_path,
        artifacts={"metrics": {"path": "metrics.json"}},
        observations={"area": {"key": "area", "unit": "μm²", "basis": "cell area"}},
    )
    output = tmp_path / "report.md"
    with output.open("wb") as stream:
        subprocess.run(
            [sys.executable, str(SCRIPT), str(path)],
            env={**os.environ, "PYTHONIOENCODING": "cp1252"},
            stdout=stream,
            check=True,
        )
    data = output.read_bytes()
    assert "125.5 μm²" in data.decode("utf-8")
    assert b"\r" not in data


def test_cli_error_is_concise_and_emits_no_report(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(manifest(tmp_path, artifacts=[]))],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert result.stdout == ""
    assert "invalid evidence:" in result.stderr
    assert "Traceback" not in result.stderr


def test_hash_is_computed_without_expected_digest(tmp_path):
    """The same published hashlib vector must be inventoried without a hint."""
    (tmp_path / "input.v").write_bytes(HASH_INPUT)
    path = manifest(tmp_path, artifacts={"rtl": {"path": "input.v"}})
    assert HASH_EXPECTED in report.build_report(path)


def test_missing_expected_digest_is_an_integrity_error(tmp_path):
    path = manifest(
        tmp_path, artifacts={"rtl": {"path": "missing.v", "sha256": HASH_EXPECTED}}
    )
    with pytest.raises(ValueError, match="cannot verify expected digest"):
        report.build_report(path)


def test_directory_is_not_an_artifact(tmp_path):
    (tmp_path / "directory").mkdir()
    path = manifest(tmp_path, artifacts={"gds": {"path": "directory"}})
    with pytest.raises(ValueError, match="not a regular file"):
        report.build_report(path)


def test_relative_paths_do_not_depend_on_working_directory(tmp_path, monkeypatch):
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    (evidence / "input.v").write_bytes(HASH_INPUT)
    path = manifest(evidence, artifacts={"rtl": {"path": "input.v"}})
    monkeypatch.chdir(tmp_path)
    assert HASH_EXPECTED in report.build_report(path)


def test_absent_file_is_named_in_inventory(tmp_path):
    path = manifest(tmp_path, artifacts={"gds": {"path": "absent.gds"}})
    text = report.build_report(path)
    assert "| gds | NOT_EVALUATED | absent.gds (missing) | unavailable |" in text


def test_duplicate_metric_keys_are_rejected(tmp_path):
    (tmp_path / "metrics.json").write_text('{"test": 0, "test": 1}')
    path = manifest(tmp_path, artifacts={"metrics": {"path": "metrics.json"}})
    with pytest.raises(ValueError, match="duplicate JSON key"):
        report.build_report(path)


def test_nested_metric_data_is_not_flattened(tmp_path):
    (tmp_path / "metrics.json").write_text('{"corner": {"test": 0}}')
    path = manifest(
        tmp_path,
        artifacts={"metrics": {"path": "metrics.json"}},
        observations={
            "timing": {"key": "corner.test", "unit": "ns", "basis": "literal fixture"}
        },
    )
    assert "| Timing | NOT_EVALUATED |" in report.build_report(path)


@pytest.mark.parametrize("kind", ["self", "mutual", "directory"])
def test_symlink_loop_produces_controlled_error(tmp_path, kind):
    if kind == "mutual":
        (tmp_path / "loop.v").symlink_to("other.v")
        (tmp_path / "other.v").symlink_to("loop.v")
    else:
        (tmp_path / "loop.v").symlink_to("loop.v")
    relative = "loop.v/input.v" if kind == "directory" else "loop.v"
    path = manifest(tmp_path, artifacts={"rtl": {"path": relative}})
    with pytest.raises(ValueError, match="invalid relative artifact path"):
        report.build_report(path)


def test_large_finite_exponent_is_preserved(tmp_path):
    """Literal JSON serialization case: exponent notation is a finite number."""
    (tmp_path / "metrics.json").write_text('{"test": 1e999}')
    path = manifest(
        tmp_path,
        artifacts={"metrics": {"path": "metrics.json"}},
        observations={
            "power": {"key": "test", "unit": "test-unit", "basis": "literal fixture"}
        },
    )
    assert "REPORTED | 1E+999 test-unit" in report.build_report(path)


@pytest.mark.parametrize("token", ["1e-999", "0.12345678901234567890123456789"])
def test_metric_decimal_precision_is_preserved(tmp_path, token):
    """Literal serialization inputs must survive without binary-float rounding.

    The expected exponent spelling differs only in case; the long fractional
    token is preserved verbatim. No physical coefficient or limit is used.
    """
    (tmp_path / "metrics.json").write_text('{"test": ' + token + "}")
    path = manifest(
        tmp_path,
        artifacts={"metrics": {"path": "metrics.json"}},
        observations={
            "timing": {"key": "test", "unit": "test-unit", "basis": "literal fixture"}
        },
    )
    assert f"REPORTED | {token.upper()} test-unit" in report.build_report(path)


def test_markdown_images_are_inert(tmp_path):
    text = report.build_report(
        manifest(tmp_path, provenance={"openlane_version": "![label](example)"})
    )
    assert "![label]" not in text


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
def test_unselected_nonfinite_metric_does_not_block_finite_evidence(tmp_path, token):
    (tmp_path / "metrics.json").write_text('{"selected": 0, "unused": ' + token + "}")
    path = manifest(
        tmp_path,
        artifacts={"metrics": {"path": "metrics.json"}},
        observations={
            "drc": {"key": "selected", "unit": "count", "basis": "literal fixture"}
        },
    )
    assert "| DRC | REPORTED | 0 count |" in report.build_report(path)


def test_cli_digest_error_names_artifact_without_echoing_path(tmp_path):
    (tmp_path / "private-input.v").write_bytes(b"changed")
    path = manifest(
        tmp_path,
        artifacts={"rtl": {"path": "private-input.v", "sha256": HASH_EXPECTED}},
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert "invalid evidence: digest mismatch: rtl" in result.stderr
    assert "private-input" not in result.stderr
    assert str(tmp_path) not in result.stderr


def test_cli_io_error_does_not_echo_path(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path / "private-missing.json")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert "invalid evidence:" in result.stderr
    assert "private-missing" not in result.stderr
    assert str(tmp_path) not in result.stderr


def test_cli_decoding_error_does_not_echo_evidence(tmp_path):
    path = tmp_path / "private-input.json"
    path.write_bytes(b"\xff")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert "invalid evidence:" in result.stderr
    assert "private-input" not in result.stderr
    assert "0xff" not in result.stderr


@pytest.mark.parametrize("relative", ["absent.v", "absent/input.v", "dangling.v"])
def test_missing_artifacts_remain_not_evaluated(tmp_path, relative):
    (tmp_path / "dangling.v").symlink_to("absent/input.v")
    path = manifest(tmp_path, artifacts={"rtl": {"path": relative}})
    text = report.build_report(path)
    assert f"| rtl | NOT_EVALUATED | {relative} (missing) | unavailable |" in text


def test_windows_invalid_name_for_dangling_relative_link(tmp_path, monkeypatch):
    link = tmp_path / "dangling.v"
    link.symlink_to("absent/input.v")
    path = manifest(tmp_path, artifacts={"rtl": {"path": link.name}})
    resolve = Path.resolve

    def windows_resolve(self, strict=False):
        if self == link and strict:
            error = OSError("invalid name")
            error.winerror = 123
            raise error
        return resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", windows_resolve)
    assert "| rtl | NOT_EVALUATED | dangling.v (missing)" in report.build_report(path)


def test_valid_artifact_symlink_is_hashed(tmp_path):
    (tmp_path / "input.v").write_bytes(HASH_INPUT)
    (tmp_path / "linked.v").symlink_to("input.v")
    path = manifest(tmp_path, artifacts={"rtl": {"path": "linked.v"}})
    assert f"| rtl | PRESENT | linked.v | {HASH_EXPECTED} |" in report.build_report(
        path
    )


def test_report_revisions_come_from_manifest_in_order(tmp_path):
    revisions = [
        {
            "revision": "First",
            "date": "2030-03-04",
            "description": "Collect evidence.",
        },
        {
            "revision": "Second",
            "date": "2030-03-05",
            "description": "Update <basis>|.",
        },
    ]
    text = report.build_report(manifest(tmp_path, revisions=revisions))
    first = "| First | 2030-03-04 | Collect evidence. |"
    second = "| Second | 2030-03-05 | Update &lt;basis&gt;&#124;. |"
    assert first in text
    assert second in text
    assert text.index(first) < text.index(second)
    assert text.index("## Summary") < text.index("## Revision history")
    assert text.index("## Revision history") < text.index("## Recorded environment")
    assert "| Initial | 2026-10-19 |" not in text


@pytest.mark.parametrize(
    "revisions",
    [
        None,
        {},
        "Initial",
        [None],
        [{}],
        [{"revision": "First", "date": "2030-03-04"}],
        [
            {
                "revision": "First",
                "date": "2030-03-04",
                "description": "",
            }
        ],
        [
            {
                "revision": True,
                "date": "2030-03-04",
                "description": "Collect evidence.",
            }
        ],
        [
            {
                "revision": "First",
                "date": "2030-02-30",
                "description": "Collect evidence.",
            }
        ],
        [
            {
                "revision": "First",
                "date": "20300304",
                "description": "Collect evidence.",
            }
        ],
        [
            {
                "revision": "First",
                "date": "2030-03-04",
                "description": "Collect evidence.",
                "extra": 1,
            }
        ],
    ],
)
def test_invalid_report_revisions_are_rejected(tmp_path, revisions):
    with pytest.raises((TypeError, ValueError), match="invalid revision"):
        report.build_report(manifest(tmp_path, revisions=revisions))


def test_empty_revision_list_is_explicitly_unavailable(tmp_path):
    text = report.build_report(manifest(tmp_path, revisions=[]))
    assert "No report revisions supplied by the manifest." in text
