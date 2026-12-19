"""A scheduled refresh writes the production volumes a hand calculation gives."""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from worldenergydata.scheduler.jobs.brazil_anp_refresh import BrazilAnpRefreshJob


def raw_row(well, oil, condensate, gas, water):
    """One ANP well row; rates are text with a decimal comma, as published."""
    return {
        "Campo": "SYNTHETIC",
        "Nome Poço ANP": well,
        "Período": "2024/02",
        "Óleo (bbl/dia)": oil,
        "Condensado (bbl/dia)": condensate,
        "Gás Natural (Mm³/dia) Gás Total": gas,
        "Água (bbl/dia)": water,
    }


def test_refresh_turns_daily_rates_into_monthly_volumes(tmp_path):
    """February 2024 has 29 days.

    Oil: (1000.5 + 250) bbl/d x 29 d = 36264.5 bbl.
    Condensate: (10 + 0) x 29 = 290 bbl. Water: (300 + 100) x 29 = 11600 bbl.
    Gas: (2 + 0.5) thousand m3/d x 29 d = 72.5 thousand m3; at 35.3147 scf per
    m3 (1 thousand m3 = 35.3147 mcf) that is 2560.31575 mcf.
    """
    client = MagicMock()
    client.download_month.return_value = pd.DataFrame(
        [
            raw_row("W-1", "1.000,5", "10,0", "2,0", "300,0"),
            raw_row("W-2", "250,0", "0,0", "0,5", "100,0"),
        ]
    )
    with patch(
        "worldenergydata.scheduler.jobs.brazil_anp_refresh.ANPClient",
        return_value=client,
    ):
        result = BrazilAnpRefreshJob().run(
            {"output_dir": str(tmp_path), "year": 2024, "month": 2}
        )
    assert (result.status, result.records_updated) == ("success", 2)

    stored = pd.read_parquet(tmp_path / "anp_production_2024_02.parquet")
    assert stored["oil_bbl"].tolist() == [29014.5, 7250.0]
    assert stored["oil_bbl"].sum() == 36264.5
    assert stored["condensate_bbl"].sum() == 290.0
    assert stored["water_bbl"].sum() == 11600.0
    assert stored["gas_mcf"].sum() == pytest.approx(2560.31575)
