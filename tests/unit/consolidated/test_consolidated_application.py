from runpy import run_path

import pytest

from worldenergydata.testing.cleanup.consolidate_tests import (
    TestConsolidator as Consolidator,
)


@pytest.mark.parametrize(
    "field_name",
    [
        "anchor",
        "julia",
        "jack",
        "st_malo",
    ],
)
def test_generated_application_rejects_unprocessed_input(
    field_name, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    Consolidator(tmp_path).write_consolidated_tests(tmp_path)
    check = run_path(str(tmp_path / "test_consolidated_application.py"))[
        "test_field_application"
    ]
    with pytest.raises(pytest.fail.Exception, match="Missing"):
        check(field_name)

    (tmp_path / "data" / "bsee" / field_name).mkdir(parents=True)
    with pytest.raises(pytest.fail.Exception, match="not implemented"):
        check(field_name)
