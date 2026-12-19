"""Compare nominal project costs with the independently curated sanction records."""

from pathlib import Path

import pytest
import yaml

from worldenergydata.cost.data_collection.public_dataset import load_public_dataset
from worldenergydata.cost.timeseries.dataset import _opt_int, read_sanctioned_csv

ROOT = Path(__file__).resolve().parents[3]
SANCTIONED = ROOT / "data/modules/cost/curated/sanctioned_projects.csv"

# Keep phase identifiers intact. Resolve only known differences in naming.
ALIASES = {
    "Atlantis Phase 3 — Intervention": "Atlantis Phase 3",
    "Balder X": "Balder X / Balder Future",
    "Baleine Phase 1 (Ivory Coast)": "Baleine (Phases 1-3 programme)",
    "Barossa Gas (Darwin LNG backfill)": "Barossa",
    "Coral Sul FLNG (Mozambique)": "Coral South FLNG",
    "Ichthys LNG (INPEX)": "Ichthys LNG",
    "Jack / St. Malo": "Jack/St. Malo (initial phase)",
    "Leviathan Phase 1 (Israel)": "Leviathan Phase 1",
    "Liza Phase 1 (Stabroek)": "Liza Phase 1",
    "Liza Phase 2 (Stabroek)": "Liza Phase 2",
    "Mad Dog Phase 2": "Mad Dog Phase 2 (Argos)",
    "Martin Linge (Equinor) — Completion Phase": "Martin Linge (ex-Hild)",
    "Payara (Stabroek Block)": "Payara",
    "Rosebank": "Rosebank Phase 1",
    "Scarborough Gas (Pluto T2)": "Scarborough (incl. Pluto Train 2)",
    "Tortue Ahmeyim FLNG Phase 1": "Greater Tortue Ahmeyim (GTA) Ph1",
    "Yellowtail Phase 1 (Stabroek)": "Yellowtail",
}


def test_shared_project_costs_agree_or_explain_scope():
    """Allow 1% of sanctioned CAPEX for rounding in nominal USD millions."""
    sanctioned = {
        p.project: p.sanctioned_capex_usd_mm for p in read_sanctioned_csv(SANCTIONED)
    }
    records = load_public_dataset()
    assert ALIASES.keys() <= {r.project_name for r in records}
    assert set(ALIASES.values()) <= sanctioned.keys()
    compared = set()
    conflicts = []
    for record in records:
        name = ALIASES.get(record.project_name, record.project_name)
        gross = sanctioned.get(name)
        if gross is None:  # Project absent or no USD sanction cost disclosed.
            continue
        compared.add(name)
        if abs(record.cost_usd_mm - gross) <= 0.01 * gross:
            continue
        if not (record.scope_reason or "").strip():
            conflicts.append(f"{name} ({record.cost_usd_mm} vs {gross} USD MM)")
    assert {"Mad Dog Phase 2 (Argos)", "Shenandoah"} <= compared
    assert len(compared) == 22, f"Expected 22 matched projects, found {len(compared)}"
    assert not conflicts, f"Missing scope reasons for {', '.join(conflicts)}"


def test_gross_sanction_amounts_and_years():
    records = {r.project_name: r for r in load_public_dataset()}
    shenandoah = records["Shenandoah"]
    assert (shenandoah.year_sanction, shenandoah.cost_usd_mm) == (2021, 1800)
    assert shenandoah.operator == "Beacon Offshore Energy"
    mad_dog = records["Mad Dog Phase 2"]
    assert (mad_dog.year_sanction, mad_dog.cost_usd_mm) == (2016, 9000)


def test_tiber_uses_combined_phase_one_budget():
    path = ROOT / "config/analysis/lower_tertiary/fields/tiber.yml"
    field = yaml.safe_load(path.read_text(encoding="utf-8"))["field"]
    hub = next(
        p for p in read_sanctioned_csv(SANCTIONED) if p.project == "Tiber-Guadalupe"
    )
    assert field["capex"]["total_mm_usd"] == hub.sanctioned_capex_usd_mm == 5000
    assert "phase 1" in field["capex"]["basis"].lower()
    assert "Guadalupe" in field["capex"]["basis"]
    assert field["status"] == "under_development"


@pytest.mark.parametrize(
    ("text", "expected"), [("", None), ("3", 3), ("3.0", 3), (" 2021 ", 2021)]
)
def test_optional_whole_number(text, expected):
    assert _opt_int(text) == expected


@pytest.mark.parametrize("text", ["2.7", "2021.5", "nan", "inf"])
def test_optional_whole_number_rejects_other_values(text):
    with pytest.raises(ValueError, match="whole number"):
        _opt_int(text)
