"""The packaged register of public incident cases. No network and no report files."""

from __future__ import annotations

from collections import Counter

import pytest

from worldenergydata.safety_analysis.equipment import load_cases
from worldenergydata.safety_analysis.equipment.cases import cases_for
from worldenergydata.safety_analysis.equipment.report_section import build_section
from worldenergydata.safety_analysis.equipment.taxonomy import (
    EQUIPMENT_CLASSES,
    NOT_STATED,
    RISER_SUBCLASSES,
)

# Hosts of the regulators whose reports the register cites.
REGULATOR_HOSTS = {"www.bsee.gov", "www.ntsb.gov"}


@pytest.mark.parametrize("equipment_class", sorted(EQUIPMENT_CLASSES))
def test_every_equipment_class_has_at_least_two_cases(equipment_class):
    assert len(cases_for(load_cases(), equipment_class)) >= 2


def test_riser_cases_name_a_known_riser_type():
    found = Counter(c.equipment_subclass for c in cases_for(load_cases(), "riser"))
    assert set(found) <= set(RISER_SUBCLASSES) - {NOT_STATED}
    assert {"scr", "drilling_riser", "production_riser", "flowline_jumper"} <= set(
        found
    )


def test_every_case_cites_one_identified_regulator_report():
    cases = load_cases()
    digests = [c.sha256 for c in cases]
    assert all(len(d) == 64 for d in digests) and len(set(digests)) == len(digests)
    assert {c.url.split("/")[2] for c in cases} <= REGULATOR_HOSTS


def test_every_case_states_what_failed_and_what_followed():
    for case in load_cases():
        assert case.what_failed.page >= 1, case.id
        assert case.cause_statements, case.id
        assert case.retrieved >= case.date, case.id


@pytest.mark.parametrize("equipment_class", sorted(EQUIPMENT_CLASSES))
def test_appendix_no_longer_lacks_cases(equipment_class):
    section = build_section(equipment_class, [], [], load_cases())
    assert "fewer than two illustrative public cases on file" not in section.open_items
