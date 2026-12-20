"""PRO-123: hull validation does not show a green 'valid' verdict for an unchecked
or failed dimension check. Synthetic two-triangle OBJ; no network."""

import pytest
from typer.testing import CliRunner

from worldenergydata.vessel_hull_models.cli import app

# Bounding box: length 10 m, width 5 m, height 3 m.
OBJ = "v 0 0 0\nv 10 0 0\nv 10 5 0\nv 0 5 -3\nf 1 2 3\nf 1 3 4\n"


@pytest.fixture
def hull(tmp_path):
    path = tmp_path / "hull.obj"
    path.write_text(OBJ, encoding="utf-8")
    return path


def test_dimension_mismatch_is_not_reported_as_valid_file(hull):
    result = CliRunner().invoke(app, ["validate", str(hull), "--loa", "20"])
    assert "File is valid" not in result.output
    assert "Dimension check: FAIL" in result.output
    assert "LOA mismatch" in result.output


def test_unrequested_dimension_check_reads_not_evaluated(hull):
    result = CliRunner().invoke(app, ["validate", str(hull)])
    assert result.exit_code == 0, result.output
    assert "Dimension check: NOT_EVALUATED" in result.output


def test_matching_dimensions_read_pass(hull):
    result = CliRunner().invoke(
        app, ["validate", str(hull), "--loa", "10", "--beam", "5", "--depth", "3"]
    )
    assert result.exit_code == 0, result.output
    assert "Dimension check: PASS" in result.output
