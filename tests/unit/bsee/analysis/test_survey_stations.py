"""Repeated or incomplete survey stations must not move the well path."""

import pandas as pd
import pytest
from loguru import logger

from worldenergydata.bsee.analysis.well_api12 import WellAPI12
from worldenergydata.common.legacy import ong_fd_wellpath

PATH = ["md", "inc", "az", "x_coor", "y_coor", "z_coor", "dls"]


@pytest.fixture(params=["well_api12", "legacy"])
def path_of(request):
    process = {
        "well_api12": WellAPI12().process_survey_xyz,
        "legacy": ong_fd_wellpath.process_survey_xyz,
    }[request.param]

    def _path(*stations):
        survey = pd.DataFrame(stations, columns=["md", "inc", "az"], dtype=float)
        return process(survey)[PATH]

    return _path


CLEAN = [(0, 0, 0), (100, 10, 350), (200, 20, 355), (300, 30, 5), (400, 30, 10)]


@pytest.mark.parametrize("row", range(len(CLEAN)))
def test_repeated_station_changes_nothing(path_of, row):
    repeated = CLEAN[: row + 1] + [CLEAN[row]] + CLEAN[row + 1 :]
    pd.testing.assert_frame_equal(path_of(*repeated), path_of(*CLEAN))


@pytest.mark.parametrize(
    "station", [(None, 20, 355), (250, None, 355), (250, 20, None)]
)
def test_incomplete_station_is_left_out(path_of, station, caplog):
    messages = []
    sink = logger.add(messages.append, level="WARNING")
    try:
        path = path_of(*CLEAN[:3], station, *CLEAN[3:])
    finally:
        logger.remove(sink)
    pd.testing.assert_frame_equal(path, path_of(*CLEAN))
    assert "1 stations without depth" in "".join(messages) + caplog.text


def test_vertical_station_needs_no_azimuth(path_of):
    path = path_of((0, 0, None), (100, 0, None), (200, 10, 90))
    assert path["md"].tolist() == [0.0, 100.0, 200.0]
    assert path["z_coor"].iloc[1] == pytest.approx(100.0)


def test_depth_increases_down_a_path_with_repeats(path_of):
    path = path_of((0, 0, 0), (100, 0, 0), (100, 0, 0), (200, 0, 0), (300, 0, 0))
    assert path["z_coor"].tolist() == pytest.approx([0.0, 100.0, 200.0, 300.0])
