"""The hull commands must run on valid input and report failure as failure."""

import pytest
from typer.testing import CliRunner

from worldenergydata.vessel_hull_models.cli import app
from worldenergydata.vessel_hull_models.geometry.obj_parser import parse_obj_file
from worldenergydata.vessel_hull_models.visualization.plotly_3d import (
    create_hull_figure,
)

OBJ = "v 0 0 0\nv 10 0 0\nv 10 5 0\nv 0 5 -3\nf 1 2 3\nf 1 3 4\n"
GDF = "one panel\n1.0 9.80665\n0 0\n1\n0 0 0\n10 0 0\n10 5 -3\n0 5 -3\n"


@pytest.fixture
def hull(tmp_path):
    path = tmp_path / "hull.obj"
    path.write_text(OBJ, encoding="utf-8")
    return path


@pytest.mark.parametrize("mode", ["depth", "x", "y", "solid", "wireframe"])
@pytest.mark.parametrize("dims", ["--dims", "--no-dims"])
def test_visualize_writes_the_page(hull, tmp_path, mode, dims):
    page = tmp_path / "out.html"
    result = CliRunner().invoke(
        app,
        ["visualize", str(hull), "-o", str(page), "--no-open", "-c", mode, dims],
    )
    assert result.exit_code == 0, result.output
    assert ("Dimensions:" in page.read_text(encoding="utf-8")) == (dims == "--dims")


def test_visualize_rejects_an_unknown_colour_mode(hull, tmp_path):
    page = tmp_path / "out.html"
    result = CliRunner().invoke(
        app, ["visualize", str(hull), "-o", str(page), "--no-open", "-c", "rainbow"]
    )
    assert result.exit_code == 1
    assert "color_by must be one of" in result.output
    assert not page.exists()


def test_wireframe_draws_every_triangle_edge(hull):
    figure = create_hull_figure(
        parse_obj_file(hull), color_by="wireframe", show_waterline=False
    )
    (trace,) = figure.data
    assert trace.mode == "lines"
    # Two triangles: four points back to the start, then a gap, for each.
    assert len(trace.x) == 10
    assert list(trace.x[:4]) == [0.0, 10.0, 10.0, 0.0]


def test_batch_convert_fails_when_a_file_fails(tmp_path):
    (tmp_path / "good.gdf").write_text(GDF, encoding="utf-8")
    command = ["batch-convert", str(tmp_path), "--no-msh"]
    assert CliRunner().invoke(app, command).exit_code == 0

    (tmp_path / "bad.gdf").write_text("not a hull\n", encoding="utf-8")
    result = CliRunner().invoke(app, command)
    assert result.exit_code == 1, result.output
    assert (tmp_path / "good.obj").exists()  # the good file is still converted
