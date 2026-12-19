"""The cited inputs of the AI campus NPV and IRR model."""

import shutil

import pytest

from worldenergydata.cost import ai_campus_economics as ace
from worldenergydata.cost import megaprojects as mp


def test_published_table_is_valid_and_consistent():
    v = ace.values()
    assert sum(v["facility_phasing"]) == pytest.approx(1)
    assert sum(v["block_shares"]) == pytest.approx(1)
    assert v["discount_rates"] == (0.08, 0.10, 0.12)
    # IREN and Microsoft: USD 9.7 billion over five years for 200 MW.
    assert v["revenue_mm_per_mw_year"] == pytest.approx(9700 / 5 / 200)
    # Epoch AI operating cost lines other than energy, USD million for 1 GW.
    assert v["other_opex_mm_per_mw_year"] * 1000 == pytest.approx(143 + 120 + 40 + 6)
    # IREN's example: USD 60 million per MW, one third facility, two thirds chips.
    assert v["facility_rate_2026_mm_per_mw"] + v[
        "it_rate_2026_mm_per_mw"
    ] == pytest.approx(60)
    # Transformers at 128 weeks plus 28 weeks of installation and testing.
    assert v["block_start_years"][0] == pytest.approx((128 + 28) / 52)
    assert v["lng_fee_revenue_mm_per_year"] == pytest.approx(468 * 2.75)
    assert v["lng_om_mm_per_year"] == pytest.approx(520 * 0.81)


@pytest.mark.parametrize(
    "old, new, message",
    [
        ("sourced,eia_epm_5_03", "sourced,", "unknown source"),
        ("judgement,,Average", "judgement,epoch_2026,Average", "carries no source"),
        ("\npue,", "\nit_mw,", "duplicate"),
        ("derived,iren_microsoft_2025", "guess,iren_microsoft_2025", "provenance"),
    ],
)
def test_bad_rows_are_rejected(tmp_path, old, new, message):
    target = mp.curated_dir(tmp_path)
    target.mkdir(parents=True)
    for name in (ace.INPUTS_CSV, ace.SOURCES_CSV):
        shutil.copy(mp.curated_dir() / name, target / name)
    path = target / ace.INPUTS_CSV
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        ace.load_inputs(tmp_path)
