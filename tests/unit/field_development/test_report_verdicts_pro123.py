"""PRO-123: the FDP page shows unevaluated economics as such."""

from __future__ import annotations

import re

import pytest

from worldenergydata.field_development import FieldConcept, build_fdp_html


def _concept(**changes):
    values = dict(
        name="Synthetic",
        water_depth_m=1500,
        num_wells=6,
        plateau_rate_boed=60000,
        oil_price_usd_bbl=70,
        field_life_years=15,
        discount_rate=0.10,
    )
    return FieldConcept(**(values | changes))


def _card(html, label):
    match = re.search(
        rf'<div class="k">{re.escape(label)}[^<]*</div><div class="v">([^<]*)</div>',
        html,
    )
    assert match, label
    return match.group(1)


@pytest.fixture(autouse=True)
def _fieldecon():
    pytest.importorskip("worldenergydata.fieldecon.core.config")
    pytest.importorskip("worldenergydata.fieldecon.api")


def test_unevaluated_npv_and_capex_cards_say_not_evaluated():
    """Main showed a bare dash for CAPEX and NPV when the well count was missing."""
    html = build_fdp_html(_concept(num_wells=None))
    assert _card(html, "Est. CAPEX") == "Not evaluated"
    assert _card(html, "Undeclined oil-price proxy NPV").startswith("Not evaluated")


def test_npv_card_states_the_discount_rate():
    """Main's NPV card gave no discount rate; the value depends on it."""
    html = build_fdp_html(_concept(discount_rate=0.12))
    assert "Undeclined oil-price proxy NPV at 12% a year" in html


def test_negative_npv_card_keeps_its_sign():
    """A loss-making proxy keeps its minus sign on the card."""
    html = build_fdp_html(_concept(oil_price_usd_bbl=13))
    value = _card(html, "Undeclined oil-price proxy NPV")
    assert value.startswith("-") and value.endswith("$MM")


def test_assumed_well_count_in_the_drawing_is_stated():
    """Main drew four wells for a field with no well count and did not say so."""
    html = build_fdp_html(_concept(num_wells=None))
    assert "well count not stated; 4 wells drawn for illustration" in html
