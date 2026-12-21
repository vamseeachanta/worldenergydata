"""PRO-142 rule 4: `validate` exits non-zero when the dimension check fails.

Hand check: the synthetic OBJ's bounding box is 10 m long (x from 0 to 10). With
--loa 20 and the default 5 % tolerance, |10 - 20| / 20 = 50 % > 5 %: FAIL.
Main printed "Dimension check: FAIL" and exited 0. With --loa 10 the error is 0 %:
PASS, exit 0.
"""

from typer.testing import CliRunner

from worldenergydata.vessel_hull_models.cli import app

OBJ = "v 0 0 0\nv 10 0 0\nv 10 5 0\nv 0 5 -3\nf 1 2 3\nf 1 3 4\n"


def test_failed_dimension_check_exits_non_zero(tmp_path):
    hull = tmp_path / "hull.obj"
    hull.write_text(OBJ, encoding="utf-8")
    failed = CliRunner().invoke(app, ["validate", str(hull), "--loa", "20"])
    assert "Dimension check: FAIL" in failed.output
    assert failed.exit_code != 0
    passed = CliRunner().invoke(app, ["validate", str(hull), "--loa", "10"])
    assert passed.exit_code == 0, passed.output
