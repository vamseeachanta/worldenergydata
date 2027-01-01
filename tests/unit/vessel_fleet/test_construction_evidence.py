"""Offline contracts for sourced construction identities and crane ratings."""

import copy
import csv
import hashlib
import json
from pathlib import Path

import pytest

from worldenergydata.vessel_fleet import construction_evidence as ce


@pytest.fixture
def bundle():
    return ce.load_evidence()


def test_every_legacy_row_has_an_explicit_disposition(bundle):
    with (ce.DATA_DIR / "construction_vessels.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        names = [row["VESSEL_NAME"] for row in csv.DictReader(stream)]
    assert [row["vessel_name"] for row in bundle["vessels"]] == names
    assert all(row["provenance"] for row in bundle["vessels"])
    assert all(row["hull_model"] == "none" for row in bundle["vessels"])
    ce.validate_evidence(bundle)


def test_unresolved_candidates_are_not_accepted_identities(bundle):
    row = next(row for row in bundle["vessels"] if row["vessel_name"] == "HERCULES")
    assert row["identity_status"] == "unresolved"
    assert row["candidates"]
    assert row["imo"] is None
    assert row["current_name"] is None
    assert row["status"] is None


def test_worked_lookup_uses_sourced_method_tension_pairs(bundle):
    rows = ce.find_pipelay(" S-LAY ", 1050, bundle=bundle)
    assert {row["vessel_name"] for row in rows} == {"PIONEERING SPIRIT", "SOLITAIRE"}
    assert (
        ce.find_pipelay("s-lay", 2000, bundle=bundle)[0]["vessel_name"]
        == "PIONEERING SPIRIT"
    )
    assert ce.find_pipelay("s-lay", 2001, bundle=bundle) == []
    assert all(row["matched_capability"]["source_id"] for row in rows)


def test_multiple_lay_methods_do_not_share_tension(bundle):
    # Synthetic method pair isolates query semantics from changing fleet coverage.
    row = next(r for r in bundle["vessels"] if r["vessel_name"] == "SOLITAIRE")
    dynamic = copy.deepcopy(row["pipelay"][0])
    dynamic.update(
        method="j-lay",
        tension_t=600,
        rating_basis="dynamic maximum tension (synthetic fixture)",
        value_quote="600 t (synthetic fixture)",
    )
    row["pipelay"].append(dynamic)
    slay = ce.find_pipelay("s-lay", 1050, bundle=bundle)
    jlay = ce.find_pipelay("j-lay", 600, bundle=bundle)
    assert "SOLITAIRE" in {row["vessel_name"] for row in slay}
    assert "SOLITAIRE" in {row["vessel_name"] for row in jlay}
    assert "SOLITAIRE" not in {
        row["vessel_name"] for row in ce.find_pipelay("j-lay", 937, bundle=bundle)
    }
    assert jlay[0]["matched_capability"]["rating_basis"] == dynamic["rating_basis"]


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), True, "1050"])
def test_lookup_rejects_invalid_tension(value, bundle):
    with pytest.raises(ValueError):
        ce.find_pipelay("s-lay", value, bundle=bundle)


def test_lookup_rejects_unknown_method(bundle):
    with pytest.raises(ValueError):
        ce.find_pipelay("unknown", 600, bundle=bundle)


def test_lookup_returns_detached_records(bundle):
    result = ce.find_pipelay("s-lay", 2000, bundle=bundle)
    result[0]["matched_capability"]["tension_t"] = 0
    assert ce.find_pipelay("s-lay", 2000, bundle=bundle)


def test_crane_ratings_preserve_points_intervals_and_per_crane_basis(bundle):
    sleipnir = [r for r in bundle["cranes"] if r["vessel_name"] == "SLEIPNIR"]
    main = [r for r in sleipnir if "main hoist" in r["crane"]]
    assert [(r["capacity_t"], r["radius_min_m"], r["radius_max_m"]) for r in main] == [
        (10000, 27, 48),
        (7000, 62, 62),
        (4000, 82, 82),
    ]
    assert all("per crane" in r["crane"] for r in main)
    assert [r["radius_kind"] for r in main] == ["interval", "point", "point"]


def test_historical_status_is_not_inferred_from_fleet_listing(bundle):
    rows = {r["vessel_name"]: r for r in bundle["vessels"]}
    assert rows["JUMBO JAVELIN"]["status"] is None
    assert rows["HAPPY BUCCANEER"]["status"] is None
    assert rows["HERMOD"]["status"]["value"] == "scrapped"


@pytest.mark.parametrize(
    "defect",
    [
        "missing_provenance",
        "duplicate_name",
        "duplicate_imo",
        "bad_imo",
        "unknown_source",
        "missing_locator",
        "missing_quote",
        "negative_capacity",
        "reversed_radius",
        "nonfinite_tension",
        "plot_value",
        "bad_source_digest",
        "missing_source_date",
        "missing_record",
        "unknown_hull",
        "unresolved_fact",
    ],
)
def test_invalid_evidence_fails_closed(bundle, defect):
    row = next(row for row in bundle["vessels"] if row["imo"])
    rating = bundle["cranes"][0]
    if defect == "missing_provenance":
        bundle["vessels"][0]["provenance"] = ""
    elif defect == "duplicate_name":
        bundle["vessels"].append(copy.deepcopy(row))
    elif defect == "duplicate_imo":
        other = bundle["vessels"][0]
        other["imo"] = copy.deepcopy(row["imo"])
    elif defect == "bad_imo":
        row["imo"]["value"] = "bad"
    elif defect == "unknown_source":
        row["imo"]["source_id"] = "missing"
    elif defect == "missing_locator":
        row["imo"]["locator"] = ""
    elif defect == "missing_quote":
        row["imo"]["quote_key"] = "missing"
    elif defect == "negative_capacity":
        rating["capacity_t"] = -1
    elif defect == "reversed_radius":
        rating["radius_min_m"] = rating["radius_max_m"] + 1
    elif defect == "nonfinite_tension":
        next(r for r in bundle["vessels"] if r["pipelay"])["pipelay"][0][
            "tension_t"
        ] = float("nan")
    elif defect == "plot_value":
        rating["evidence_kind"] = "plot"
    elif defect == "bad_source_digest":
        next(iter(bundle["sources"].values()))["sha256"] = "invalid"
    elif defect == "missing_source_date":
        next(iter(bundle["sources"].values()))["retrieved_at"] = ""
    elif defect == "missing_record":
        bundle["vessels"].pop()
    elif defect == "unknown_hull":
        row["hull_model"] = "../unknown.obj"
    elif defect == "unresolved_fact":
        row["identity_status"] = "unresolved"
    with pytest.raises(ValueError):
        ce.validate_evidence(bundle)


def test_export_is_deterministic_and_read_back(bundle, tmp_path):
    ce.ingest_evidence(bundle, tmp_path)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    ce.ingest_evidence(bundle, tmp_path)
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    assert ce.load_evidence(tmp_path) == bundle
    manifest = json.loads((tmp_path / ce.MANIFEST_NAME).read_text(encoding="utf-8"))
    for name, entry in manifest["files"].items():
        assert (
            hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
            == entry["sha256"]
        )
        assert b"\r" not in (tmp_path / name).read_bytes()
    with (tmp_path / ce.CRANE_NAME).open(encoding="utf-8", newline="") as stream:
        ratings = list(csv.DictReader(stream))
    assert len(ratings) == len(bundle["cranes"])
    assert all(
        row["capacity_t"] and row["radius_max_m"] and row["source_url"]
        for row in ratings
    )


def test_tampered_output_is_rejected(bundle, tmp_path):
    ce.ingest_evidence(bundle, tmp_path)
    path = tmp_path / ce.CRANE_NAME
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="digest"):
        ce.load_evidence(tmp_path)


def test_invalid_ingest_creates_no_output(bundle, tmp_path):
    bundle["vessels"].pop()
    destination = tmp_path / "output"
    with pytest.raises(ValueError):
        ce.ingest_evidence(bundle, destination)
    assert not destination.exists()


def test_imo_must_occur_in_its_cited_quote(bundle):
    row = next(row for row in bundle["vessels"] if row["imo"])
    row["imo"]["value"] = row["imo"]["value"][:-1] + "0"
    with pytest.raises(ValueError, match="quotation"):
        ce.validate_evidence(bundle)


def test_manifest_unit_drift_is_rejected(bundle, tmp_path):
    ce.ingest_evidence(bundle, tmp_path)
    path = tmp_path / ce.MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["units"]["capacity_t"] = "short tons"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="units"):
        ce.load_evidence(tmp_path)


@pytest.mark.parametrize(
    "defect",
    [
        "missing_searches",
        "false_research",
        "false_not_researched",
        "missing_outcome",
        "bad_search_date",
        "bad_search_url",
        "missing_candidates",
        "missing_candidate_summary",
        "generic_limitation",
    ],
)
def test_unresolved_research_record_fails_closed(bundle, defect):
    row = next(r for r in bundle["vessels"] if r["identity_status"] == "unresolved")
    source = next(iter(bundle["sources"].values()))
    row.update(
        searched=[
            {
                "url": source["url"],
                "date": source["retrieved_at"][:10],
                "outcome": "No identity bridge established",
                "locator": "Fleet listing",
            }
        ],
        candidates=[],
        candidate_summary="no candidate found in " + source["url"],
        limitation="researched, unresolved",
    )
    ce.validate_evidence(bundle)
    if defect == "missing_searches":
        row.pop("searched")
    elif defect == "false_research":
        row["searched"] = []
    elif defect == "false_not_researched":
        row["limitation"] = "not researched"
    elif defect == "missing_outcome":
        row["searched"][0]["outcome"] = ""
    elif defect == "bad_search_date":
        row["searched"][0]["date"] = "2026-02-30"
    elif defect == "bad_search_url":
        row["searched"][0]["url"] = "not a URL"
    elif defect == "missing_candidates":
        row.pop("candidates")
    elif defect == "missing_candidate_summary":
        row.pop("candidate_summary")
    elif defect == "generic_limitation":
        row["limitation"] = "Unresolved after bounded primary-source research"
    with pytest.raises(ValueError):
        ce.validate_evidence(bundle)


def test_unresearched_row_makes_no_search_claim(bundle):
    row = next(r for r in bundle["vessels"] if r["identity_status"] == "unresolved")
    row.update(
        searched=[],
        candidates=[],
        limitation="not researched",
        candidate_summary="not researched",
    )
    ce.validate_evidence(bundle)


@pytest.mark.parametrize("field", ["value_quote", "rating_basis"])
def test_pipelay_requires_printed_value_and_basis(bundle, field):
    capability = next(r for r in bundle["vessels"] if r["pipelay"])["pipelay"][0]
    capability[field] = ""
    with pytest.raises(ValueError):
        ce.validate_evidence(bundle)


def test_crane_requires_printed_value(bundle):
    bundle["cranes"][0]["value_quote"] = ""
    with pytest.raises(ValueError):
        ce.validate_evidence(bundle)


def test_solitaire_holding_basis_survives_lookup(bundle):
    row = next(
        r
        for r in ce.find_pipelay("s-lay", 1050, bundle=bundle)
        if r["vessel_name"] == "SOLITAIRE"
    )
    assert (
        row["matched_capability"]["rating_basis"]
        == "holding capacity (publisher wording)"
    )
    assert row["matched_capability"]["value_quote"] == "1050-tonne holding capacity"


def test_balder_partial_hoist_export_is_explicit(bundle):
    row = next(r for r in bundle["vessels"] if r["vessel_name"] == "BALDER")
    assert "omitted:" in row["crane_evidence"]
    assert "whip" in row["crane_evidence"].lower()


def test_hull_inventory_reference_resolves_and_matches_digest(bundle):
    root = Path(__file__).resolve().parents[3]
    inventory = root / bundle["hull_review"]["inventory"]
    raw = inventory.read_text(encoding="utf-8").encode("utf-8")
    assert hashlib.sha256(raw).hexdigest() == bundle["hull_review"]["inventory_sha256"]


def test_builder_repins_the_inventory_digest(bundle, tmp_path):
    inventory = tmp_path / "INVENTORY.md"
    inventory.write_bytes(b"# Inventory\r\nline\r\n")
    refreshed = ce.refresh_inventory_digest(bundle, inventory)
    assert (
        refreshed["hull_review"]["inventory_sha256"]
        == hashlib.sha256(b"# Inventory\nline\n").hexdigest()
    )
    assert (
        bundle["hull_review"]["inventory_sha256"]
        != refreshed["hull_review"]["inventory_sha256"]
    )
    source = tmp_path / "bundle.json"
    source.write_text(json.dumps(bundle), encoding="utf-8")
    ce.main([str(source), str(tmp_path / "out"), "--hull-inventory", str(inventory)])
    written = json.loads((tmp_path / "out" / ce.EVIDENCE_NAME).read_text("utf-8"))
    assert written["hull_review"] == refreshed["hull_review"]


def test_manifest_source_metadata_is_read_back(bundle, tmp_path):
    ce.ingest_evidence(bundle, tmp_path)
    path = tmp_path / ce.MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert "sources" in manifest
    sid = next(iter(bundle["sources"]))
    assert manifest["sources"][sid]["url"] == bundle["sources"][sid]["url"]
    manifest["sources"][sid]["size_bytes"] += 1
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="source metadata"):
        ce.load_evidence(tmp_path)


def test_retained_unresearched_summaries_make_no_search_claim(bundle):
    rows = [row for row in bundle["vessels"] if row["limitation"] == "not researched"]
    assert rows
    assert all(row["searched"] == [] and row["candidates"] == [] for row in rows)
    assert all(row["candidate_summary"] == "not researched" for row in rows)


def test_unresearched_row_rejects_search_claim(bundle):
    row = next(
        row for row in bundle["vessels"] if row["limitation"] == "not researched"
    )
    row["candidate_summary"] = "no candidate found in sources: none (not researched)"
    with pytest.raises(ValueError, match="summary"):
        ce.validate_evidence(bundle)


def test_dated_exact_name_candidates_explain_temporal_limit(bundle):
    candidates = [
        candidate
        for row in bundle["vessels"]
        if row["identity_status"] == "unresolved"
        for candidate in row["candidates"]
        if candidate["value"].casefold() == row["vessel_name"].casefold()
        and "2015" in candidate["locator"]
    ]
    assert candidates
    for candidate in candidates:
        assert "2015-12-31" in candidate["disposition"]
        assert "current identity" in candidate["disposition"]
        assert "registry identifier" in candidate["disposition"]


def test_spacing_variant_has_explicit_partial_row_cross_reference(bundle):
    partial_names = {
        "".join(row["vessel_name"].split()).casefold()
        for row in bundle["vessels"]
        if row["identity_status"] == "partial"
    }
    variants = [
        row
        for row in bundle["vessels"]
        if row["identity_status"] == "unresolved"
        and "".join(row["vessel_name"].split()).casefold() in partial_names
    ]
    assert variants
    for row in variants:
        assert any(
            "Roster spelling variant" in candidate["disposition"]
            and "row with partial identity" in candidate["disposition"]
            and "registry bridge" in candidate["disposition"]
            for candidate in row["candidates"]
        )


HOS_8K_URL = (
    "https://www.sec.gov/Archives/edgar/data/866829/"
    "000119312526383687/d117247d8k.htm"
)


@pytest.mark.parametrize(
    ("name", "source_id"), [("Q5000", "helix_q5000"), ("Q7000", "helix_q7000")]
)
def test_helix_sheet_supports_name_and_fleet_only(bundle, name, source_id):
    # Helix data sheet, page 3, "Main characteristics": Vessel Name / Owner rows.
    row = next(r for r in bundle["vessels"] if r["vessel_name"] == name)
    source = bundle["sources"][source_id]
    assert source["publisher"] == "Helix Energy Solutions"
    assert row["identity_status"] == "partial"
    assert row["current_name"]["value"] == name
    assert name in source["quotes"][row["current_name"]["quote_key"]]
    operator = row["operator"]
    assert operator["value"] == "Helix Energy Solutions Group, Inc."
    assert "registered title holder" in operator["qualification"]
    # The label is as printed on the dated sheet; the entity was renamed after
    # the merger (Hornbeck Offshore Services, Inc. Form 8-K, Explanatory Note).
    sheet_date = {"Q5000": "12 Sep 2024", "Q7000": "11 Oct 2023"}[name]
    assert f"as printed on the {sheet_date} sheet" in operator["qualification"]
    assert (
        "renamed Hornbeck Offshore Services, Inc. on 1 Sep 2026"
        in operator["qualification"]
    )
    assert HOS_8K_URL in operator["qualification"]
    # The sheet prints no IMO number and no register entry or lifecycle status.
    assert row["imo"] is row["owner"] is row["status"] is None
    roster_imo = {"Q5000": "8772104", "Q7000": "9710359"}[name]
    assert ce.find_by_imo(roster_imo, bundle=bundle) is None


def test_doc_states_helix_rename(bundle):
    text = (ce.DATA_DIR.parents[4] / "CONSTRUCTION_EVIDENCE.md").read_text(
        encoding="utf-8"
    )
    flat = " ".join(text.split())
    assert "as printed on the 12 Sep 2024 and 11 Oct 2023 sheets" in flat
    assert "renamed Hornbeck Offshore Services, Inc. on 1 September 2026" in flat
    assert HOS_8K_URL in flat


def test_documented_coverage_matches_bundle(bundle):
    text = (ce.DATA_DIR.parents[4] / "CONSTRUCTION_EVIDENCE.md").read_text(
        encoding="utf-8"
    )
    rows = bundle["vessels"]
    status = [row["identity_status"] for row in rows]
    unresearched = sum(row["limitation"] == "not researched" for row in rows)
    expected = (
        f"{len(rows)} roster rows, {status.count('resolved')} resolved, "
        f"{status.count('partial')} partial and {status.count('unresolved')} "
        f"unresolved.\nThe unresolved rows comprise "
        f"{status.count('unresolved') - unresearched} researched-unresolved and "
        f"{unresearched} not researched."
    )
    assert expected in text


BOSKALIS_OFFSHORE_URL = (
    "https://boskalis.com/about-us/fleet-and-equipment/offshore-vessels"
)


@pytest.mark.parametrize(
    ("name", "roster_imo", "month"),
    [
        ("TAKLIFT 4", "8010506", "May 2017"),
        ("TAKLIFT 6", "7734806", "June 2013"),
        ("TAKLIFT 7", "7829273", "May 2017"),
    ],
)
def test_boskalis_sheet_supports_name_and_fleet_only(bundle, name, roster_imo, month):
    # Boskalis equipment sheet: page 1 heading, page 2 publisher address block.
    row = next(r for r in bundle["vessels"] if r["vessel_name"] == name)
    sid = "boskalis_" + name.lower().replace(" ", "_")
    source = bundle["sources"][sid]
    assert source["publisher"] == "Boskalis"
    assert source["sha256"] == source["refetch_sha256"]
    assert row["identity_status"] == "partial"
    assert row["current_name"] == {
        "value": name,
        "source_id": sid,
        "locator": "Page 1 / sheet heading",
        "quote_key": "name",
    }
    assert source["quotes"]["name"].startswith(name + " ")
    operator = row["operator"]
    assert operator["value"] == "Royal Boskalis Westminster N.V."
    assert source["quotes"][operator["quote_key"]] == operator["value"]
    assert f"as printed on the {month} sheet" in operator["qualification"]
    assert "Current fleet membership" in operator["qualification"]
    # The sheet prints no IMO, owner or lifecycle status, so the roster's IMO
    # number must not resolve through the evidence lookup.
    assert row["imo"] is row["owner"] is row["status"] is None
    assert ce.find_by_imo(roster_imo, bundle=bundle) is None
    # The current offshore listing was searched and does not name the vessel.
    assert [s["url"] for s in row["searched"]] == [source["url"], BOSKALIS_OFFSHORE_URL]


def test_taklift_1_has_no_sheet_and_stays_unresearched(bundle):
    # Edge: the roster's other Taklift has no sheet found; it must not inherit one.
    row = next(r for r in bundle["vessels"] if r["vessel_name"] == "TAKLIFT 1")
    assert row["identity_status"] == "unresolved"
    assert row["limitation"] == "not researched"
