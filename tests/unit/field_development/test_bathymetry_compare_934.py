"""Block-mean comparison of a coarse depth grid against a finer reference (#934).

Fixture values are chosen inputs, not measured source samples. Expected
values are worked by hand in each docstring.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.field_development.bathymetry_compare import compare_depth_grids
from worldenergydata.field_development.bathymetry_grid import DepthGrid


def _reference() -> DepthGrid:
    """4 x 4 reference cells at 0.25 deg centred on 0.125 ... 0.875.

    Rows are latitude 0.125, 0.375, 0.625, 0.875. The lower-left 2 x 2 block
    is 100, 102, 98, 100 (mean 100); the lower-right block is 200 in every
    cell; the upper-left block is 300, 300, 300, NaN; the upper-right block is
    400 in every cell.
    """
    depth = np.array(
        [
            [100.0, 102.0, 200.0, 200.0],
            [98.0, 100.0, 200.0, 200.0],
            [300.0, 300.0, 400.0, 400.0],
            [300.0, np.nan, 400.0, 400.0],
        ]
    )
    axis = np.array([0.125, 0.375, 0.625, 0.875])
    return DepthGrid(axis, axis, depth)


def _candidate(depth: np.ndarray) -> DepthGrid:
    """2 x 2 candidate cells at 0.5 deg centred on 0.25 and 0.75."""
    axis = np.array([0.25, 0.75])
    return DepthGrid(axis, axis, depth)


def test_block_mean_differences_and_counts() -> None:
    """Candidate 101, 190 / 330, 400 against block means 100, 200, -, 400.

    Differences (candidate minus reference): +1, -10, 0. The upper-left block
    has one missing reference cell (3 of 4 finite), so it is excluded at the
    default full-coverage requirement. Mean = -3, RMS = sqrt(101 / 3).
    Absolute relative differences: 1/100, 10/200, 0/400; median 0.01.
    """
    result = compare_depth_grids(
        _reference(), _candidate(np.array([[101.0, 190.0], [330.0, 400.0]]))
    )
    assert result["candidate_cells"] == 4
    assert result["paired_cells"] == 3
    assert result["excluded"] == {
        "outside_reference_extent": 0,
        "candidate_missing": 0,
        "reference_incomplete": 1,
    }
    assert result["paired_fraction"] == pytest.approx(0.75)
    assert result["mean_difference_m"] == pytest.approx(-3.0)
    assert result["median_difference_m"] == pytest.approx(0.0)
    assert result["rms_difference_m"] == pytest.approx(math.sqrt(101.0 / 3.0))
    assert result["max_abs_difference_m"] == pytest.approx(10.0)
    assert result["median_abs_relative_difference"] == pytest.approx(0.01)
    assert result["reference_cells_per_candidate_cell"] == 4


def test_report_identifies_the_interior_cell_count_as_a_median() -> None:
    terrain = Path(__file__).resolve().parents[3] / "docs/data-sources/terrain"
    report = (terrain / "gebco-boem-comparison.md").read_text(encoding="utf-8")
    record = terrain / "gebco-boem-comparison-2026-12-26.json"
    boxes = json.loads(record.read_text(encoding="utf-8"))["boxes"]
    for box in boxes:
        count = box["reference_cells_per_candidate_cell"]
        assert f"median of {count:,} BOEM cells per interior GEBCO cell" in " ".join(
            report.split()
        )


@pytest.mark.parametrize("missing", ["reference_incomplete", "candidate_missing"])
def test_masked_depths_cannot_give_perfect_agreement(missing: str) -> None:
    axis = _reference().longitude
    ref = np.ma.array(np.full((4, 4), 100), mask=missing == "reference_incomplete")
    cand = np.ma.array(np.full((2, 2), 100), mask=missing == "candidate_missing")
    result = compare_depth_grids(DepthGrid(axis, axis, ref), _candidate(cand))
    assert result["paired_cells"] == 0
    assert result["paired_fraction"] == 0
    assert result["excluded"][missing] == 4
    assert result["rms_difference_m"] is None


def test_partial_reference_coverage_is_counted_when_allowed() -> None:
    """At min_valid_fraction 0.75 the upper-left block pairs: mean 300, diff +30."""
    result = compare_depth_grids(
        _reference(),
        _candidate(np.array([[101.0, 190.0], [330.0, 400.0]])),
        min_valid_fraction=0.75,
    )
    assert result["paired_cells"] == 4
    assert result["excluded"]["reference_incomplete"] == 0
    assert result["max_abs_difference_m"] == pytest.approx(30.0)
    assert result["mean_difference_m"] == pytest.approx(21.0 / 4.0)


def test_candidate_missing_and_sub_cell_relief() -> None:
    """Candidate NaN (land) is excluded and counted, never paired.

    Both upper candidate cells are NaN, so both count as candidate_missing;
    a missing candidate takes precedence over incomplete reference coverage.

    Lower-left reference block 100, 102, 98, 100 has population standard
    deviation sqrt(2) m; the lower-right block has 0 m. Median sub-cell
    relief over the two paired cells is sqrt(2) / 2.
    """
    result = compare_depth_grids(
        _reference(), _candidate(np.array([[100.0, 200.0], [np.nan, np.nan]]))
    )
    assert result["paired_cells"] == 2
    assert result["excluded"]["candidate_missing"] == 2
    assert result["excluded"]["reference_incomplete"] == 0
    assert result["rms_difference_m"] == pytest.approx(0.0)
    assert result["median_reference_sub_cell_std_m"] == pytest.approx(
        math.sqrt(2.0) / 2.0
    )


def test_descending_candidate_latitude_matches_ascending() -> None:
    """Reversing the candidate latitude axis and rows changes no statistic."""
    ascending = compare_depth_grids(
        _reference(), _candidate(np.array([[101.0, 190.0], [330.0, 400.0]]))
    )
    descending = compare_depth_grids(
        _reference(),
        DepthGrid(
            np.array([0.25, 0.75]),
            np.array([0.75, 0.25]),
            np.array([[330.0, 400.0], [101.0, 190.0]]),
        ),
    )
    assert descending == ascending


def test_cell_outside_reference_extent_is_excluded() -> None:
    """A third candidate column centred on 1.25 lies outside the reference."""
    result = compare_depth_grids(
        _reference(),
        DepthGrid(
            np.array([0.25, 0.75, 1.25]),
            np.array([0.25, 0.75]),
            np.array([[101.0, 190.0, 5.0], [330.0, 400.0, 5.0]]),
        ),
    )
    assert result["candidate_cells"] == 6
    assert result["excluded"]["outside_reference_extent"] == 2
    assert result["paired_cells"] == 3


def test_no_pairs_reports_not_established() -> None:
    """With nothing paired, statistics are None, never zero."""
    result = compare_depth_grids(_reference(), _candidate(np.full((2, 2), np.nan)))
    assert result["paired_cells"] == 0
    assert result["rms_difference_m"] is None
    assert result["status"] == "not established: no paired cells"


@pytest.mark.parametrize("fraction", [0.0, 1.5, float("nan"), True])
def test_invalid_min_valid_fraction_refused(fraction: float) -> None:
    with pytest.raises(ValueError):
        compare_depth_grids(
            _reference(),
            _candidate(np.ones((2, 2))),
            min_valid_fraction=fraction,
        )


def test_non_uniform_candidate_axis_refused() -> None:
    with pytest.raises(ValueError, match="uniform"):
        compare_depth_grids(
            _reference(),
            DepthGrid(
                np.array([0.25, 0.75, 0.8]), np.array([0.25, 0.75]), np.ones((2, 3))
            ),
        )


def test_reference_coarser_than_candidate_refused() -> None:
    """The reference must be finer: swapping the grids is refused."""
    with pytest.raises(ValueError, match="finer"):
        compare_depth_grids(
            _candidate(np.ones((2, 2))),
            _reference(),
        )


@pytest.mark.parametrize("direction", [1, -1])
def test_half_open_blocks_at_decimal_boundaries(direction):
    x = np.array([-90.999, -90.998, -90.997, -90.996, -90.995, -90.994, -90.993])
    coarse = np.array([-90.998, -90.996, -90.994])
    fine_depth = np.tile([100, 100, 110, 110, 140, 140, 140], (4, 1))
    coarse_depth = np.tile([100, 110, 140], (2, 1))
    result = compare_depth_grids(
        DepthGrid(x, _reference().latitude, fine_depth),
        DepthGrid(coarse[::direction], [0.25, 0.75], coarse_depth[:, ::direction]),
    )
    assert result["paired_cells"] == 6
    assert result["rms_difference_m"] == 0


@pytest.mark.parametrize("side", ["reference", "candidate"])
def test_boolean_depths_refused(side):
    ref = _reference()
    with pytest.raises(ValueError, match="depth"):
        compare_depth_grids(
            DepthGrid(
                ref.longitude,
                ref.latitude,
                np.ones((4, 4), dtype=bool if side == "reference" else float),
            ),
            _candidate(np.ones((2, 2), dtype=bool if side == "candidate" else float)),
        )


@pytest.mark.parametrize("side", ["reference", "candidate"])
def test_negative_depths_are_missing(side):
    # Construction rejects negatives, but the underlying arrays remain writable.
    reference = _reference()
    reference.depth_m.fill(100)
    candidate = _candidate(np.full((2, 2), 100, dtype=np.int32))
    grid = reference if side == "reference" else candidate
    grid.depth_m.fill(-100)
    result = compare_depth_grids(reference, candidate)
    reason = "reference_incomplete" if side == "reference" else "candidate_missing"
    assert result["excluded"][reason] == 4
    assert result["paired_cells"] == 0
    assert result["rms_difference_m"] is None


@pytest.mark.parametrize("direction", [1, -1])
def test_irregular_reference_extent_uses_adjacent_spacing(direction):
    x = np.array([0.004, 0.006, 0.015, 0.025, 0.035])
    depths = np.tile([20, 20, 20, 100, 100], (4, 1))
    result = compare_depth_grids(
        DepthGrid(x[::direction], _reference().latitude, depths[:, ::direction]),
        DepthGrid([0.01, 0.03], [0.25, 0.75], np.full((2, 2), 100)),
    )
    assert result["excluded"]["outside_reference_extent"] == 2
    assert result["paired_cells"] == 2
    assert result["mean_difference_m"] == 0
