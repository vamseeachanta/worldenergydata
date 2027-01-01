"""Published observations, not interchangeable design inputs.

Expected values are direct transcriptions from the cited sheets; no value is
computed by production code. Removing provenance, filling a gap with zero, or
merging conflicting source revisions must fail these dataset contract tests.
"""

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

import pytest

DATA = (
    Path(__file__).resolve().parents[4]
    / "packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet"
    / "_data/curated/subsea_equipment_observations.csv"
)
COLUMNS = [
    "observation_id",
    "equipment_class",
    "parameter",
    "value",
    "unit",
    "range",
    "status",
    "source_url",
    "source_document",
    "source_locator",
    "retrieved_on",
    "confidence",
    "notes",
]


@pytest.fixture(scope="module")
def rows():
    with DATA.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == COLUMNS
        return list(reader)


def test_provenance_and_shape(rows):
    assert rows
    assert len({row["observation_id"] for row in rows}) == len(rows)
    for row in rows:
        assert None not in row and None not in row.values()
        for field in COLUMNS:
            assert row[field].strip(), (row["observation_id"], field)
        assert urlparse(row["source_url"]).scheme == "https"
        assert urlparse(row["source_url"]).netloc
        date.fromisoformat(row["retrieved_on"])
        assert row["status"] in {"REPORTED", "NOT_FOUND", "NOT_TRANSCRIBED"}
        if row["status"] != "REPORTED":
            assert row["value"] == row["status"]
            assert row["confidence"] == "NOT_EVALUATED"
        else:
            assert row["confidence"] in {"A", "B"}
            if row["confidence"] == "B":
                assert urlparse(row["source_url"]).netloc == "www.bsee.gov"
            assert row["range"] == "NOT_REPORTED"
            if row["unit"] != "ft_in":
                assert Decimal(row["value"]).is_finite()
                assert Decimal(row["value"]) > 0


@pytest.mark.parametrize(
    "identifier,value,unit",
    [
        ("OVS-EDP-OD", "50", "in"),
        ("OVS-EDP-WEIGHT", "19960", "kg"),
        ("OVS-LRP-WEIGHT", "49895", "kg"),
    ],
)
def test_ovs_published_values(rows, identifier, value, unit):
    """H013638, June 2022, p.2 Equipment Specifications, files/864.

    OD = 50 in; EDP deployed weight = 19,960 kg; LRP deployed weight
    with H4 connector = 49,895 kg. No conversion of the ambiguous 'T' unit.
    """
    row = next(row for row in rows if row["observation_id"] == identifier)
    assert (row["value"], row["unit"]) == (value, unit)
    assert row["source_url"] == "https://www.trendsetterengineering.com/files/864/"
    if "WEIGHT" in identifier:
        assert "basis unspecified" in row["notes"]


@pytest.mark.parametrize(
    "identifier,value,unit",
    [
        ("MODULAR-LENGTH", "10 ft 10 in", "ft_in"),
        ("MODULAR-WIDTH", "8 ft 3 in", "ft_in"),
        ("MODULAR-HEIGHT", "15 ft 9 in", "ft_in"),
        ("MODULAR-WEIGHT", "34476", "lb"),
    ],
)
def test_modular_published_values(rows, identifier, value, unit):
    """Trident Modular Intervention System, undated sheet, p.2, files/862.

    The EDP/LRP L x W x H / Weight row is transcribed without conversion.
    Its weight is not silently substituted for either files/864 component.
    """
    row = next(row for row in rows if row["observation_id"] == identifier)
    assert (row["value"], row["unit"]) == (value, unit)
    assert row["source_url"] == "https://www.trendsetterengineering.com/files/862/"
    assert row["equipment_class"] == "EDP_LRP-6_3_8in-15000psi-generation_unstated"
    assert "unresolved" in row["notes"]


def test_gaps_remain_explicit(rows):
    gaps = {row["observation_id"] for row in rows if row["status"] == "NOT_FOUND"}
    assert gaps == {
        "BOP-HEIGHT-GAP",
        "LMRP-HEIGHT-GAP",
        "LMRP-MASS-GAP",
        "SSTT-HEIGHT-GAP",
        "RETAINER-HEIGHT-GAP",
        "THRT-HEIGHT-GAP",
        "SPOOL-HEIGHT-GAP",
        "ADAPTER-HEIGHT-GAP",
    }


def test_weight_basis_is_not_promoted_to_dry_or_submerged_mass(rows):
    weights = [
        row for row in rows if row["parameter"] == "deployed_weight_as_published"
    ]
    assert {row["observation_id"] for row in weights} == {
        "OVS-EDP-WEIGHT",
        "OVS-LRP-WEIGHT",
        "MODULAR-WEIGHT",
    }
    assert all("basis unspecified" in row["notes"] for row in weights)


@pytest.mark.parametrize(
    "identifier,locator",
    [
        ("OVS-EDP-WEIGHT", "EDP Deployed Weight"),
        ("OVS-LRP-WEIGHT", "LRP Deployed Weight with H4 Connector"),
    ],
)
def test_component_weight_provenance(rows, identifier, locator):
    row = next(row for row in rows if row["observation_id"] == identifier)
    assert row["source_locator"] == f"p.2 Equipment Specifications; {locator}"
    if identifier == "OVS-EDP-WEIGHT":
        assert "LRP" not in row["notes"]
        assert "H4" not in row["notes"]
    else:
        assert "LRP includes H4 connector" in row["notes"]


def test_known_research_is_untranscribed_not_missing(rows):
    pending = {
        row["observation_id"]: row for row in rows if row["status"] == "NOT_TRANSCRIBED"
    }
    assert set(pending) == {"BOP-MASS-GAP"}
    for row in pending.values():
        assert row["source_url"] == (
            "https://github.com/vamseeachanta/worldenergydata/issues/1140"
        )
        assert "2026-10-11" in row["source_locator"]
        assert "rows 1 and 4" in row["source_locator"]
        assert "restricted-label" in row["notes"]
        assert "mass basis" in row["notes"]
        assert row["range"] == "NOT_REPORTED"


DNV_URL = (
    "https://www.bsee.gov/sites/bsee.gov/files/research-guidance-manuals-or-"
    "best-practices/fact-sheet/dnvreportvoli1.pdf"
)


@pytest.mark.parametrize(
    "identifier,value,unit,page",
    [
        ("DNV-STACK-HEIGHT", "57", "ft", "p.15"),
        ("DNV-STACK-WEIGHT", "400", "ton_unspecified", "p.15"),
        ("DNV-LMRP-WEIGHT", "190", "ton_unspecified", "p.21"),
        ("DNV-LOWER-BOP-WEIGHT", "190", "ton_unspecified", "p.21"),
    ],
)
def test_bsee_hosted_dnv_report_values(rows, identifier, value, unit, page):
    """DNV Report EP030842, Vol. I, 20 March 2011, hosted by BSEE.

    p.15: stacked units "approximately 57 feet in overall height with a
    combined weight of approximately 400 tons". p.21 section 5.5: the two
    units "weigh approximately 190 tons each". 2 x 190 = 380, not 400; the
    source does not reconcile them, so no row is derived from another.
    """
    row = next(row for row in rows if row["observation_id"] == identifier)
    assert (row["value"], row["unit"], row["status"]) == (value, unit, "REPORTED")
    assert row["source_url"] == DNV_URL
    assert row["confidence"] == "B"
    assert row["source_locator"].startswith(page)
    assert "approximately" in row["notes"]
    assert "bore and rating not stated" in row["notes"]
    if unit == "ton_unspecified":
        assert "ton type and air/water basis not stated" in row["notes"]
        assert "mass" not in row["parameter"]


def test_no_deployment_names(rows):
    """Issue 1140 acceptance: no rig, vessel, field or well names."""
    text = " ".join(" ".join(row.values()) for row in rows).lower()
    for name in ("horizon", "stena", "conqueror", "macondo", "deepwater "):
        assert name not in text


OSI_URL = "https://oilstates.com/wp-content/uploads/Subsea-Flexible-Joint-Technical-Manual.pdf"


@pytest.mark.parametrize(
    "rating,page,od,weight,spring",
    [
        ("2_0", "1-7", "47.00", "10000", "34210"),
        ("2_5", "1-8", "47.00", "10000", "34210"),
        ("3_0", "1-9", "48.50", "14000", "34210"),
        ("3_5", "1-10", "56.00", "20000", "41640"),
        ("5_0", "1-11", "58.00", "25000", "68730"),
        ("6_0", "1-12", "62.00", "30000", "94080"),
    ],
)
def test_oil_states_subsea_flex_joint_values(rows, rating, page, od, weight, spring):
    """Oil States TM-0001 Rev. L, 19 May 2015, Table 1.2, pp.1-7 to 1-12.

    US customary values as printed (the manual states they govern):
    Maximum Outer Diameter (in), Estimated Final Weight (lb) and Angular
    Spring Rate (ft-lb/deg) @ 10 degrees rotation. Not converted.
    """
    by_id = {row["observation_id"]: row for row in rows}
    expected = {
        "OD": (od, "in"),
        "WEIGHT": (weight, "lb"),
        "SPRING": (spring, "ft_lb_per_deg"),
    }
    psi = str(int(Decimal(rating.replace("_", ".")) * 1000))
    for key, (value, unit) in expected.items():
        row = by_id[f"OSI-SFJ-{rating}KSI-{key}"]
        assert (row["value"], row["unit"], row["status"]) == (value, unit, "REPORTED")
        assert row["source_url"] == OSI_URL
        assert "TM-0001 Rev. L" in row["source_document"]
        assert row["source_locator"].startswith(f"p.{page} Table 1.2")
        assert f"-{psi}psi-" in row["equipment_class"]
        assert row["confidence"] == "A"
        assert "NOT_EVALUATED" in row["notes"]
    assert "not a drag diameter" in by_id[f"OSI-SFJ-{rating}KSI-OD"]["notes"]
    weight_row = by_id[f"OSI-SFJ-{rating}KSI-WEIGHT"]
    assert "mass" not in weight_row["parameter"]
    assert "estimate" in weight_row["parameter"]
    assert "basis unspecified" in weight_row["notes"]
    assert "10 degrees" in by_id[f"OSI-SFJ-{rating}KSI-SPRING"]["notes"]


def test_oil_states_rows_are_complete(rows):
    ids = {row["observation_id"] for row in rows if row["source_url"] == OSI_URL}
    assert len(ids) == 38


# TM-0001 Rev. L Table 1.1, 18-3/4 in column: (rating, top, bottom, height
# printed). "—" and "NA" cells are not transcribed; 6.0 ksi 5K/10K is "—".
OSI_HEIGHTS = [
    ("2_0", "1-5", "5K", "5K", "60-1/4"),
    ("2_0", "1-5", "10K", "10K", "64-3/4"),
    ("2_0", "1-5", "15K", "15K", "68"),
    ("2_5", "1-5", "5K", "5K", "60-1/4"),
    ("2_5", "1-5", "10K", "10K", "64-3/4"),
    ("2_5", "1-5", "15K", "15K", "68"),
    ("3_0", "1-6", "5K", "5K", "60-1/4"),
    ("3_0", "1-6", "10K", "10K", "64-3/4"),
    ("3_0", "1-6", "15K", "15K", "68"),
    ("3_5", "1-6", "5K", "10K", "64"),
    ("3_5", "1-6", "10K", "10K", "67"),
    ("3_5", "1-6", "10K", "15K", "69"),
    ("3_5", "1-6", "15K", "15K", "71"),
    ("5_0", "1-6", "5K", "10K", "71-1/4"),
    ("5_0", "1-6", "10K", "10K", "74-1/4"),
    ("5_0", "1-6", "10K", "15K", "76-1/4"),
    ("5_0", "1-6", "15K", "15K", "78-1/4"),
    ("6_0", "1-6", "10K", "10K", "84-1/4"),
    ("6_0", "1-6", "10K", "15K", "86-1/4"),
    ("6_0", "1-6", "15K", "15K", "88-1/4"),
]


def _mixed_inches(printed):
    whole, _, fraction = printed.partition("-")
    if not fraction:
        return Decimal(whole)
    numerator, denominator = fraction.split("/")
    return Decimal(whole) + Decimal(numerator) / Decimal(denominator)


@pytest.mark.parametrize("rating,page,top,bottom,printed", OSI_HEIGHTS)
def test_oil_states_flex_joint_overall_heights(
    rows, rating, page, top, bottom, printed
):
    """Oil States TM-0001 Rev. L, Table 1.1 Overall Heights, 18-3/4 in bore.

    The printed mixed fraction is written as its exact decimal (60-1/4 in
    is 60.25 in); no unit conversion. Heights depend on the API flanges.
    """
    by_id = {row["observation_id"]: row for row in rows}
    row = by_id[f"OSI-SFJ-{rating}KSI-HEIGHT-{top}-{bottom}"]
    psi = str(int(Decimal(rating.replace("_", ".")) * 1000))
    assert (row["parameter"], row["unit"], row["status"]) == (
        "overall_height_typical",
        "in",
        "REPORTED",
    )
    assert Decimal(row["value"]) == _mixed_inches(printed)
    assert row["equipment_class"] == (
        f"subsea_flex_joint-18_3_4in-{psi}psi-generation_unstated"
    )
    assert row["source_url"] == OSI_URL
    assert "TM-0001 Rev. L" in row["source_document"]
    assert row["source_locator"].startswith(f"p.{page} Table 1.1 Overall Heights")
    assert f"top {top[:-1]},000 psi API flange" in row["source_locator"]
    assert f"bottom {bottom[:-1]},000 psi API flange" in row["source_locator"]
    assert f"printed {printed} in" in row["notes"]
    assert "API 6B or 6BX" in row["notes"]
    assert "NOT_EVALUATED" in row["notes"]
    assert row["retrieved_on"] == "2026-12-25"


def test_oil_states_heights_cover_only_published_cells(rows):
    heights = [row for row in rows if row["parameter"] == "overall_height_typical"]
    assert len(heights) == len(OSI_HEIGHTS) == 20
    assert {row["observation_id"] for row in heights} == {
        f"OSI-SFJ-{r}KSI-HEIGHT-{t}-{b}" for r, _, t, b, _ in OSI_HEIGHTS
    }
    assert "OSI-SFJ-6_0KSI-HEIGHT-5K-10K" not in {row["observation_id"] for row in rows}
    for row in heights:
        assert Decimal(row["value"]) * 4 == int(Decimal(row["value"]) * 4)


OSI_DIVERTER_URL = (
    "https://oilstates.com/wp-content/uploads/"
    "Diverter-Flexible-Joint-Technical-Manual.pdf"
)

# TM-0005 Rev. G, 5 June 2015, Table 1.2, one page per model:
# (model, page, bore in, maximum tension lb, OD in, weight lb, spring ft-lb/deg)
OSI_DIVERTER = [
    ("1", "1-5", "23", "500000", "36.25", "9000", "6630"),
    ("2", "1-6", "23", "1000000", "36.25", "9500", "6630"),
    ("3", "1-7", "21", "2000000", "39.62", "11500", "13140"),
    ("5", "1-8", "21", "2500000", "39.62", "11500", "13140"),
    ("8", "1-9", "21", "4000000", "43.52", "15000", "14200"),
]


@pytest.mark.parametrize("model,page,bore,tension,od,weight,spring", OSI_DIVERTER)
def test_oil_states_diverter_flex_joint_values(
    rows, model, page, bore, tension, od, weight, spring
):
    """Oil States TM-0005 Rev. G, Diverter II FlexJoint, Table 1.2.

    US customary values as printed (the manual states they govern):
    Maximum Outer Diameter (in), Estimated Final Weight (lb) and Angular
    Spring Rate (ft-lb/deg) @ 15 degrees rotation. Not converted. The class
    keys on bore, 500 psi maximum operating pressure and maximum tension,
    because models -1/-2 and -3/-5 differ only in tension.
    """
    by_id = {row["observation_id"]: row for row in rows}
    expected = {
        "OD": ("maximum_outer_diameter", od, "in", "Maximum Outer Diameter"),
        "WEIGHT": (
            "estimated_final_weight_as_published",
            weight,
            "lb",
            "Estimated Final Weight",
        ),
        "SPRING": (
            "angular_spring_rate_at_15deg",
            spring,
            "ft_lb_per_deg",
            "Angular Spring Rate",
        ),
    }
    for key, (parameter, value, unit, label) in expected.items():
        row = by_id[f"OSI-DFJ-{model}-{key}"]
        assert (row["parameter"], row["value"], row["unit"], row["status"]) == (
            parameter,
            value,
            unit,
            "REPORTED",
        )
        assert row["equipment_class"] == (
            f"diverter_flex_joint-{bore}in-500psi-{tension}lb_tension"
            "-generation_unstated"
        )
        assert row["source_url"] == OSI_DIVERTER_URL
        assert "TM-0005 Rev. G; 5 June 2015" in row["source_document"]
        assert row["source_locator"] == (
            f"p.{page} Table 1.2 Performance Characteristics; "
            f"Diverter II -{model} Flexible Joint; {label}"
        )
        assert row["confidence"] == "A"
        assert row["retrieved_on"] == "2026-12-25"
        assert "NOT_EVALUATED" in row["notes"]
    assert "not a drag diameter" in by_id[f"OSI-DFJ-{model}-OD"]["notes"]
    assert "basis unspecified" in by_id[f"OSI-DFJ-{model}-WEIGHT"]["notes"]
    assert "15 degrees" in by_id[f"OSI-DFJ-{model}-SPRING"]["notes"]


def test_oil_states_diverter_rows_are_complete(rows):
    ids = {
        row["observation_id"] for row in rows if row["source_url"] == OSI_DIVERTER_URL
    }
    assert ids == {
        f"OSI-DFJ-{m[0]}-{k}"
        for m in OSI_DIVERTER
        for k in ("OD", "WEIGHT", "SPRING", "DIM-A", "DIM-B")
    }
    assert len(ids) == 15 + 10
    # Subsea (10 deg) and diverter (15 deg) spring rates stay separate parameters.
    assert not any(
        row["parameter"] == "angular_spring_rate_at_10deg"
        for row in rows
        if row["source_url"] == OSI_DIVERTER_URL
    )


# TM-0005 Rev. G, Table 1.1 Envelope Dimensions, p.1-4, as printed (in):
# (model, Dim. 'A', Dim. 'B', Dim. 'C'). Figure 1-2 draws A and B along the
# joint axis and C across it. A's extension lines meet the outer ends of the
# two nipple stubs; B's meet the outer ends of the retainer studs, outside
# the nut rows, not a housing face (after-merge read of #2764).
OSI_DIVERTER_ENVELOPE = [
    ("1", "43.46", "37.08", "36.25"),
    ("2", "43.46", "37.08", "36.25"),
    ("3", "46.86", "40.86", "39.62"),
    ("5", "46.86", "40.86", "39.62"),
    ("8", "50.63", "46.24", "43.52"),
]


@pytest.mark.parametrize("model,dim_a,dim_b,dim_c", OSI_DIVERTER_ENVELOPE)
def test_oil_states_diverter_envelope_dimensions(rows, model, dim_a, dim_b, dim_c):
    """Oil States TM-0005 Rev. G, Table 1.1 and Figure 1-2, p.1-4.

    Dim. A and Dim. B are transcribed as printed, in inches, without
    conversion. Dim. C is already held as the Table 1.2 maximum outer
    diameter, so it is checked against that row and not added twice.
    """
    by_id = {row["observation_id"]: row for row in rows}
    bore, tension = {m[0]: (m[2], m[3]) for m in OSI_DIVERTER}[model]
    for key, parameter, value in (
        ("A", "envelope_dim_a_axial_overall", dim_a),
        ("B", "envelope_dim_b_axial_over_retainer_studs", dim_b),
    ):
        row = by_id[f"OSI-DFJ-{model}-DIM-{key}"]
        assert (row["parameter"], row["value"], row["unit"], row["status"]) == (
            parameter,
            value,
            "in",
            "REPORTED",
        )
        assert row["equipment_class"] == (
            f"diverter_flex_joint-{bore}in-500psi-{tension}lb_tension"
            "-generation_unstated"
        )
        assert row["source_url"] == OSI_DIVERTER_URL
        assert "TM-0005 Rev. G; 5 June 2015" in row["source_document"]
        assert row["source_locator"] == (
            "p.1-4 Table 1.1 Envelope Dimensions and Figure 1-2; "
            f"Diverter II -{model}; Dim. '{key}'"
        )
        assert row["confidence"] == "A"
        assert row["retrieved_on"] == "2026-12-25"
        assert "end connections" in row["notes"]
        assert "NOT_EVALUATED" in row["notes"]
    dim_b_notes = by_id[f"OSI-DFJ-{model}-DIM-B"]["notes"]
    assert "between the outer ends of the retainer studs (nut rows)" in dim_b_notes
    assert "housing" not in dim_b_notes
    assert by_id[f"OSI-DFJ-{model}-OD"]["value"] == dim_c
    # As drawn, the stud-tip span (B) sits inside the nipple-end span (A).
    assert Decimal(dim_b) < Decimal(dim_a)


def test_oil_states_diverter_dim_b_text_matches_figure():
    """Figure 1-2 draws Dim. B to the retainer stud tips, not a housing face."""
    text = " ".join(DATA.with_suffix(".md").read_text(encoding="utf-8").split())
    assert "B between the outer ends of the retainer studs (nut rows)" in text
    assert "housing end faces" not in text
