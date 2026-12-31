"""BSEE decommissioning estimate lookup for the Deckhand tool bsee_decommissioning_estimate.

Expected values are the rows of data/modules/cost/curated/abex_observations.csv
named in aceengineer-website issue 919 (lease G02638, field MC194, BSEE
mv_decom_cost_totals retrieved 2026-12-14), read from the table by hand.
"""

from datetime import date

import pytest

from worldenergydata.decommissioning.abex_lookup import (
    ABEX_LOOKUP_INPUT_SCHEMA,
    load_abex_observations,
    lookup,
    mcp_tool,
)

TODAY = date(2026, 12, 31)


@pytest.fixture(scope="module")
def table():
    return load_abex_observations()


def group(result, asset_class, scope):
    (found,) = [
        g
        for g in result["groups"]
        if g["asset_class"] == asset_class and g["scope"] == scope
    ]
    return found


def test_issue_golden_rows_for_lease_g02638(table):
    rows, _ = table
    result = lookup(rows, lease="G02638")
    assert result["leases"] == ["G02638"]
    platform = group(result, "platform", "installed")
    assert platform["usd_mm"] == {"P50": 47.114903, "P70": 47.114903, "P90": 47.114903}
    assert platform["deterministic_usd_mm"] == 47.114903
    assert platform["block_water_depth_m"] == 411
    assert platform["structure_type"] == "FIXED"
    assert platform["asset_count"] == 1
    assert platform["field_codes"] == ["MC194"]
    clearance = group(result, "platform", "site clearance")
    assert clearance["usd_mm"] == {"P50": 0.559178, "P70": 0.61988, "P90": 0.722721}
    wells = group(result, "well", "installed")
    assert wells["usd_mm"] == {"P50": 12.465262, "P70": 12.465262, "P90": 12.465262}
    assert wells["asset_count"] == 18
    assert wells["bsee_columns"]["P90"] == (
        "mv_decom_cost_totals LSE Wells Decom Cost P90_COST + DTR_COST"
    )


def test_field_lists_every_lease_and_never_sums(table):
    rows, _ = table
    by_field = lookup(rows, field="mc 194")
    assert "G02638" in by_field["leases"]
    assert all("MC194" in g["field_codes"] for g in by_field["groups"])
    assert "total" not in str(sorted(by_field))
    by_lease = lookup(rows, lease="G02638")
    assert [g for g in by_field["groups"] if g["lease"] == "G02638"] == by_lease[
        "groups"
    ]


def test_filters_and_one_percentile(table):
    rows, _ = table
    result = lookup(rows, lease="g2638", asset_class="platform", percentile="P70")
    assert {(g["asset_class"], g["scope"]) for g in result["groups"]} == {
        ("platform", "installed"),
        ("platform", "site clearance"),
    }
    assert group(result, "platform", "site clearance")["usd_mm"] == {"P70": 0.61988}
    assert lookup(rows, lease="G02638", scope="site clearance")["groups"][0][
        "scope"
    ] == ("site clearance")


@pytest.mark.parametrize(
    "payload,field,message",
    [
        ({}, "lease", "give either lease or field"),
        ({"lease": "G02638", "field": "MC194"}, "lease", "not both"),
        ({"lease": "MC194"}, "lease", "BOEM lease number"),
        ({"lease": "G99999"}, "lease", "not in the BSEE deepwater table"),
        ({"field": "QQ123"}, "field", "no lease in the BSEE deepwater table"),
        ({"lease": "G02638", "asset_class": "subsea"}, "asset_class", "one of"),
        ({"lease": "G02638", "scope": "removal"}, "scope", "one of"),
        ({"lease": "G02638", "percentile": "P10"}, "percentile", "one of"),
        ({"lease": "G02638", "year": 2020}, "year", "unknown field"),
        (
            {"lease": "G02638", "asset_class": "pipeline", "scope": "site clearance"},
            "scope",
            "no estimate",
        ),
    ],
)
def test_refusals_name_the_field(payload, field, message):
    out = mcp_tool(payload, today=TODAY)
    assert out["error"]["field"] == field
    assert message in out["error"]["message"]


def test_mcp_tool_states_source_age_and_limits(table):
    _, manifest = table
    out = mcp_tool({"lease": "G02638"}, today=TODAY)
    assert out["tool"] == "bsee_decommissioning_estimate"
    assert out["source"]["address"] == (
        "https://www.data.bsee.gov/Leasing/Files/DecomCostEstRawData.zip"
    )
    assert out["source"]["retrieved"] == "2026-12-14"
    assert out["source"]["table_sha256"] == manifest["sha256"]
    assert out["source"]["snapshot_age_days"] == 17
    assert out["source"]["stale"] is False
    assert mcp_tool({"lease": "G02638"}, today=date(2027, 2, 1))["source"]["stale"]
    notes = " ".join(out["notes"])
    for phrase in (
        "price basis",
        "no escalation",
        "block depth",
        "unpriced",
        "never summed",
    ):
        assert phrase in notes


def test_schema_matches_the_checked_inputs():
    props = ABEX_LOOKUP_INPUT_SCHEMA["properties"]
    assert set(props) == {"lease", "field", "asset_class", "scope", "percentile"}
    assert props["asset_class"]["enum"] == [
        "platform",
        "well",
        "pipeline",
        "floating host",
    ]
    assert props["scope"]["enum"] == ["installed", "proposed", "site clearance"]
    assert ABEX_LOOKUP_INPUT_SCHEMA["additionalProperties"] is False


def test_altered_table_is_refused(tmp_path):
    from pathlib import Path

    from worldenergydata.decommissioning import abex_lookup

    source = Path(abex_lookup.DEFAULT_TABLE)
    copy = tmp_path / "abex_observations.csv"
    copy.write_bytes(source.read_bytes().replace(b"47.114903", b"47.114904", 1))
    with pytest.raises(ValueError, match="sha256"):
        load_abex_observations(copy, source.with_suffix(".manifest.json"))
