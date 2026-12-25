"""Byte identity is evidence, not independent workbook qualification (#1336)."""

import json
from datetime import datetime, timedelta

import numpy as np
import pytest

from worldenergydata.baker_hughes import report
from worldenergydata.common.input_snapshot import InputIntegrityError

GAPS = {"source_revision", "depth_units", "independent_counts", "signed_qa"}


def test_fingerprint_matches_published_example(tmp_path):
    """Python hashlib docs, "Usage" section: published input and digest.

    https://docs.python.org/3/library/hashlib.html#usage
    This byte string tests hashing only; it is not a source workbook.
    """
    path = tmp_path / "input.bin"
    path.write_bytes(b"Nobody inspects the spammish repetition")

    evidence = report.generate_workbook_evidence(path)

    assert evidence["fingerprint"] == {
        "algorithm": "sha256",
        "digest": "031edd7d41651593c5fe5c006fa5752b37fddff7bc4e843aa6af0c950f4b9406",
        "size_bytes": 39,
    }


@pytest.mark.parametrize("payload", [b"", b"not an Excel workbook"])
def test_fingerprint_does_not_qualify_workbook(tmp_path, payload):
    """Arbitrary bytes, including an empty file, supply no qualification."""
    path = tmp_path / "unqualified.xlsx"
    path.write_bytes(payload)

    evidence = report.generate_workbook_evidence(path)

    assert evidence["status"] == "NOT_EVALUATED"
    assert set(evidence["checks"]) == GAPS
    for check in evidence["checks"].values():
        assert check["status"] == "NOT_EVALUATED"
        assert check["reason"]


def test_evidence_is_serializable_without_local_locator(tmp_path):
    """The record keeps byte identity without disclosing the local path."""
    path = tmp_path / "local-only-location.xlsx"
    path.write_bytes(b"unqualified")

    evidence = report.generate_workbook_evidence(str(path))
    serialized = json.dumps(evidence)

    assert json.loads(serialized) == evidence
    assert str(tmp_path) not in serialized
    assert path.name not in serialized


@pytest.mark.parametrize("name", ["missing.xlsx", "", "."])
def test_unreadable_input_produces_no_evidence(tmp_path, monkeypatch, name):
    """Missing files, empty text and directories cannot be fingerprinted."""
    monkeypatch.chdir(tmp_path)
    with pytest.raises(InputIntegrityError) as caught:
        report.generate_workbook_evidence(name)
    assert caught.value.reason == "unreadable"


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        np.bool_(False),
        np.int32(1),
        float("nan"),
        1 + 2j,
        datetime(2026, 1, 1),
        timedelta(days=1),
        b"input.bin",
        np.ma.masked,
    ],
)
def test_non_path_input_is_refused(value):
    """Only str or os.PathLike locators are accepted."""
    with pytest.raises(TypeError):
        report.generate_workbook_evidence(value)
