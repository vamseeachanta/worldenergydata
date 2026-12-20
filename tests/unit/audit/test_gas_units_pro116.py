"""PRO-116 item 3 regressions (#2506): gas-to-BOE factors without a basis.

Each test fails on origin/main 0c3fe171. Inputs are synthetic; expected
values are hand calculations stated beside each assertion.

- texas_rrc multiplied gas MCF by 0.1714. No source, comment, document or
  test in the repository names its basis (the texas_rrc agent-pack, section 3,
  records it as UNVERIFIED), so the conversion was refused. PRO-127 (#2515)
  replaces the refusal with the recorded basis, 6 Mcf/boe; its tests are in
  test_boe_basis_pro127.py.
- sodir ``create_production_dataset`` divided ``gas_production`` by 6000.
  Neither production column declares a unit and no repository source names
  one, so the conversion is refused.
"""

from __future__ import annotations

import math

import pandas as pd

from worldenergydata.sodir.datasets import DatasetGenerator


def test_sodir_production_dataset_refuses_undeclared_gas_unit():
    dataset = DatasetGenerator().create_production_dataset(
        pd.DataFrame(
            [{"field_id": "F1", "oil_production": 1000, "gas_production": 6000}]
        ),
        pd.DataFrame({"field_id": [], "field_name": []}),
    )
    # main: 1000 + 6000 / 6000 = 1001 with no unit declared for either column.
    assert math.isnan(dataset.loc[0, "boe_production"])
    from worldenergydata.sodir.datasets import BOE_NOT_EVALUATED

    assert dataset.attrs["boe_status"] == BOE_NOT_EVALUATED
    assert dataset.loc[0, "cumulative_gas"] == 6000  # volumes are kept


# Review notes on #2514 -------------------------------------------------------


def test_bsee_csv_analysis_accepts_the_synthetic_dates_opt_in():
    from worldenergydata.bsee.bsee import bsee

    cfg = {
        "data": {"source": "csv"},
        "analysis": {
            "flag": True,
            "type": "x",
            "allow_synthetic_production_dates": True,
        },
    }
    bsee._check_csv_keys(cfg)  # must not raise: the analysis reads this opt-in


def test_portfolio_total_boe_is_nan_when_a_field_has_no_boe():
    from worldenergydata.texas_rrc.architecture_portfolio.models import (
        summarize_architecture_classes,
    )

    queue = pd.DataFrame(
        {
            "architecture_signal_class": ["a", "a", "b"],
            "cumulative_boe": [100.0, float("nan"), 50.0],
        }
    )
    summary = summarize_architecture_classes(queue).set_index(
        "architecture_signal_class"
    )
    assert math.isnan(
        summary.loc["a", "total_cumulative_boe"]
    )  # not 100 (an understated sum)
    assert summary.loc["b", "total_cumulative_boe"] == 50.0


def test_atlas_index_total_boe_is_not_available_when_a_field_has_no_boe():
    from worldenergydata.texas_rrc.reports.html import _index_metrics

    page = _index_metrics([{"cumulative_boe": 100.0}, {"cumulative_boe": float("nan")}])
    boe_cell = page.split("Cumulative BOE</div>", 1)[1].split("</div>", 1)[0]
    assert "Not available" in boe_cell and "100" not in boe_cell
    page = _index_metrics([{"cumulative_boe": 100.0}, {"cumulative_boe": 50.0}])
    assert "150" in page.split("Cumulative BOE</div>", 1)[1].split("</div>", 1)[0]
