"""BP Gulf of America study: source reconciliation, identities and saved results."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "economics" / "bp_gulf"))

import bp_gulf_model as model  # noqa: E402
import bp_gulf_study as study  # noqa: E402


@pytest.fixture(scope="module")
def built():
    return study.build()


@pytest.mark.nightly_only  # shares the 5 s "built" study run
def test_saved_results_match_a_fresh_run(built):
    saved = json.loads((model.DATA / "results.json").read_text(encoding="utf-8"))
    assert study.close(saved, json.loads(json.dumps(built[0])))


@pytest.mark.parametrize("year", [2023, 2024, 2025])
def test_lease_build_up_is_within_six_percent_of_bp_reported_crude(year):
    reported = model.load_yaml("disclosures.yml")["gulf_net_production"]["crude_mbd"][
        year
    ]
    assert model.annual_net(year).oil_mbd.sum() == pytest.approx(reported, rel=0.06)


def test_operated_interests_and_royalty_come_from_boem_record():
    leases = model.load_leases()
    expected = {
        "Thunder Horse": 75,
        "Atlantis": 56,
        "Mad Dog + Argos": 60.5,
        "Kaskida": 100,
        "Tiber-Guadalupe": 100,
    }
    for hub, share in expected.items():
        assert set(leases[leases.hub == hub].bp_wi_pct) == {share}
    assert set(leases.royalty_pct) == {12.5, 18.75}


@pytest.mark.nightly_only  # shares the 5 s "built" study run
def test_existing_well_crude_stays_below_bp_us_proved_developed(built):
    """All-US proved developed crude (599 MMbbl, 20-F 2025) bounds the Gulf part."""
    assert built[0]["checks"]["sec_price"]["existing_net_oil_mmbbl"] < 599


@pytest.mark.slow
def test_hindcast_factor_closes_the_pooled_volume():
    factor = model.hindcast_factor()
    pairs = [v for s in (2018, 2020) for v in model.hindcast(s, factor).values()]
    assert sum(p[0] for p in pairs) == pytest.approx(sum(p[1] for p in pairs), rel=1e-6)


@pytest.mark.nightly_only  # shares the 5 s "built" study run
def test_infill_never_grows_a_hub(built):
    for hub in model.OPERATED + model.NON_OPERATED:
        assert (
            built[1]["mid"][hub].gross_oil_bopd[1:].max()
            <= model.current_rate(hub) * 1.02
        )


@pytest.mark.nightly_only  # shares the 5 s "built" study run
def test_new_hub_volumes_respect_the_stated_resource(built):
    for hub in model.NEW_HUBS:
        stated = model.load_yaml("assumptions.yml")["new_hubs"][hub][
            "recoverable_mmboe"
        ]
        assert built[1]["mid"][hub].net_mmboe <= stated * 0.875 + 1e-6


def test_booked_case_recovers_no_more_than_boem_remaining():
    hubs = model.run(model.Case(volumes="booked"))
    for hub in model.OPERATED + model.NON_OPERATED:
        assert (
            hubs[hub].gross_oil_bopd.sum() * 365 / 1e6
            <= model.boem_remaining_now(hub) * 1.001
        )


@pytest.mark.nightly_only  # shares the 5 s "built" study run
def test_value_moves_the_right_way(built):
    base = built[0]["decks"]["mid"]["total"]["npv10"]
    t = built[0]["tornado"]
    for name, item in t.items():
        assert item["low"]["total"] < base, name
        if item["high"]:
            assert item["high"]["total"] > base, name
    assert built[0]["decks"]["mid"]["total"]["npv8"] > base


@pytest.mark.nightly_only  # shares the 5 s "built" study run
def test_groups_add_up(built):
    for deck in built[0]["decks"].values():
        parts = sum(
            deck[g]["npv10"] for g in ("operated base", "non-operated", "new hubs")
        )
        assert parts == pytest.approx(deck["total"]["npv10"], rel=1e-3)


def test_unknown_volume_case_is_rejected():
    with pytest.raises(ValueError, match="volume case"):
        model.run(model.Case(volumes="p10"))
