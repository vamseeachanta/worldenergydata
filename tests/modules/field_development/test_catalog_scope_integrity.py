"""Publication and readback regressions for source-scoped catalog evidence."""

import datetime
import json

import numpy as np
import pytest

from tests.modules.field_development import catalog_test_support as support
from tests.modules.field_development.test_catalog_input_contract import replace_table

api = support.api
inputs = support.inputs

NON_TEXT = (
    False,
    np.bool_(True),
    np.ma.masked,
    np.nan,
    np.int32(1),
    np.timedelta64(1, "D"),
    np.datetime64("2020-01-01"),
    datetime.timedelta(days=1),
    datetime.datetime(2020, 1, 1),
    1j,
    [],
)


def public_bundle(api, inputs):
    matrix = support.reviewed_matrix(api.build_integration(*inputs))
    return api.public_export(api.build_integration(*inputs, eligibility=matrix))


def read_public(api, inputs, tmp_path):
    out = tmp_path / "public"
    api.write_bundle(public_bundle(api, inputs), out)
    return api.read_bundle(out, public_only=True)


def reject_rewritten(api, bundle, tmp_path, reason):
    out = tmp_path / "public"
    support.tamper_persisted_bundle(api, bundle, out)
    with pytest.raises(ValueError, match=reason):
        api.read_bundle(out, public_only=True)
    with pytest.raises(ValueError, match=reason):
        api.write_bundle(bundle, tmp_path / "invalid")


@pytest.mark.parametrize("key", ["permission_ref", "approval_ref", "basis"])
@pytest.mark.parametrize("value", [True, "   "])
@pytest.mark.parametrize("readback", [False, True])
def test_signoff_requires_text(api, inputs, tmp_path, key, value, readback):
    bundle = public_bundle(api, inputs)
    api.write_bundle(bundle, tmp_path / "public")
    matrix = bundle["eligibility"]
    cost = next(r for r in matrix if r["table"] == "cost_observations")
    cost.update(decision="permission_granted", permission_ref="fixture permission")
    cost[key] = value
    if readback:
        bundle["manifest"]["eligibility_sha256"] = api.row_fingerprint(matrix)
        reject_rewritten(api, bundle, tmp_path, "eligibility")
    else:
        with pytest.raises(ValueError, match="signoff|permission"):
            api.build_integration(*inputs, eligibility=matrix)


@pytest.mark.parametrize("registered", [True, False])
def test_phase_parent_conflict(api, inputs, registered):
    milestones = [
        dict(
            scope="phase",
            subject="Phase 1",
            source_ref="s1",
            precision="year",
            event_date=year,
            development=parent,
            parent_entity_id=None,
        )
        for year, parent in [("2020", "A"), ("2026", "B")]
    ]
    if registered:
        fields = support.field_rows()
        fields[-1].update(name="Phase 1", development="A")
        replace_table(inputs, "field_observations", fields)
        milestones.pop(0)
    replace_table(inputs, "milestone_observations", milestones)
    with pytest.raises(ValueError, match="parent"):
        api.build_integration(*inputs)


@pytest.mark.parametrize(
    "development,parent",
    [
        ("Mafumeira", {}),
        ("Unassigned", {}),
        ("Mafumeira", {"parent_entity_id": "ao-mafumeira"}),
        ("Unassigned", {"development": "Mafumeira"}),
    ],
)
def test_registered_phase_link(api, inputs, tmp_path, development, parent):
    phase = support.field_rows()[-1]
    fields = [
        dict(phase, development=development),
        dict(
            phase,
            entity_type="development_system",
            entity_id="ao-mafumeira",
            name="Mafumeira",
        ),
    ]
    row = dict(
        support.evidence_tables([])["milestone_observations"][1],
        scope="phase",
        subject=phase["name"],
        **parent,
    )
    replace_table(inputs, "field_observations", fields)
    replace_table(inputs, "milestone_observations", [row])
    bundle = read_public(api, inputs, tmp_path)
    link = next(
        r for r in bundle["links"]["records"] if r["table"] == "milestone_observations"
    )
    assert link["entity_id"] == bundle["manifest"]["dataset_id"] + ":ao-phase"
    assert link["link_status"] == "candidate"


@pytest.mark.parametrize("other,value,misnamed", [("Alpha", 1, 0), ("Kaminho", 6, 1)])
def test_cost_uses_explicit_scope(api, inputs, tmp_path, other, value, misnamed):
    rows = support.evidence_tables([])["cost_observations"]
    rows.append(dict(rows[0], cost_id="c2", entity_or_scope=other, value=value))
    rows[misnamed]["name"] = rows[1 - misnamed]["entity_or_scope"]
    replace_table(inputs, "cost_observations", rows)
    bundle = read_public(api, inputs, tmp_path)
    reader = api.CatalogEvidence(bundle)
    assert {
        e["primary_name"]: [
            r["observation"]["value"]
            for r in reader.entity(e["entity_id"])["records"]
            if r["table"] == "cost_observations"
        ]
        for e in bundle["entities"]
        if e["entity_type"] == "development"
    } == {"Dalia": [3.4], other: [value]}


@pytest.mark.parametrize("reverse", [False, True])
def test_development_has_memberships_without_field_depths(
    api, inputs, tmp_path, reverse
):
    fields = support.field_rows()[:2]
    for row in fields:
        row.update(development="Alpha", water_depth_scope="field")
    replace_table(inputs, "field_observations", fields[::-1] if reverse else fields)
    bundle = read_public(api, inputs, tmp_path)
    alpha = next(e for e in bundle["entities"] if e["primary_name"] == "Alpha")
    view = api.CatalogEvidence(bundle).entity(alpha["entity_id"])
    assert len(view["relationships"]) == 2
    assert view["records"] == []


def test_unassigned_project_remains_unresolved(api, inputs, tmp_path):
    costs = support.evidence_tables([])["cost_observations"]
    costs[0]["entity_or_scope"] = "Unassigned"
    replace_table(inputs, "cost_observations", costs)
    bundle = read_public(api, inputs, tmp_path)
    assert bundle["relationships"] == []
    assert all(e["primary_name"] != "Unassigned" for e in bundle["entities"])
    cost = next(
        r for r in bundle["links"]["records"] if r["table"] == "cost_observations"
    )
    assert cost["entity_id"] is None and cost["link_status"] == "unresolved"


@pytest.mark.parametrize("target", ["ao-cameia", "development:kaminho"])
def test_reject_redirected_cost(api, inputs, tmp_path, target):
    fields = support.field_rows()
    fields[0]["development"] = "Kaminho"
    replace_table(inputs, "field_observations", fields)
    bundle = read_public(api, inputs, tmp_path)
    cost = next(
        r for r in bundle["links"]["records"] if r["table"] == "cost_observations"
    )
    cost["entity_id"] = bundle["manifest"]["dataset_id"] + ":" + target
    reject_rewritten(api, bundle, tmp_path, "cost")


@pytest.mark.parametrize("change", ["id", "target", "both"])
def test_reject_redirected_membership(api, inputs, tmp_path, change):
    fields = support.field_rows()
    fields[0]["development"] = "Kaminho"
    replace_table(inputs, "field_observations", fields)
    bundle = read_public(api, inputs, tmp_path)
    relation = bundle["relationships"][0]
    dataset = bundle["manifest"]["dataset_id"]
    if change == "id":
        relation["relationship_id"] = dataset + ":relationship:" + "0" * 64
    else:
        relation["object_entity_id"] = dataset + ":development:dalia"
        if change == "both":
            del relation["relationship_id"]
            relation["effective_date"] = None
            relation["relationship_id"] = (
                dataset + ":relationship:" + api.row_fingerprint(relation)
            )
    reject_rewritten(api, bundle, tmp_path, "relationship")


@pytest.mark.parametrize("existing", [False, True])
def test_wellhead_does_not_identify_a_well(api, inputs, tmp_path, existing):
    row = support.evidence_tables([])["milestone_observations"][0]
    rows = [dict(row, scope="wellhead")]
    if existing:
        rows.append(dict(row, scope="well"))
    replace_table(inputs, "milestone_observations", rows)
    bundle = read_public(api, inputs, tmp_path)
    assert sum(e["entity_type"] == "well" for e in bundle["entities"]) == int(existing)
    rid = api.record_id(
        bundle["manifest"]["dataset_id"], "milestone_observations", rows[0]
    )
    assert api.CatalogEvidence(bundle).record(rid)["entity_id"] is None


@pytest.mark.parametrize(
    "value",
    [-1700, True, {"min": 1200, "max": 600}, {"min": False, "max": 600}, {"min": 1}],
)
def test_invalid_depth(api, inputs, value):
    fields = support.field_rows()
    fields[0]["water_depth_m"] = value
    replace_table(inputs, "field_observations", fields)
    with pytest.raises(ValueError, match="depth"):
        api.build_integration(*inputs)


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"scope": None}, "scope"),
        ({"subject": None}, "subject"),
        ({"subject": "  "}, "subject"),
        ({"precision": "range", "event_date": True}, "range"),
        ({"precision": "range", "event_date": "2026/2020"}, "range"),
        ({"precision": "year", "event_date": "0000"}, "date"),
    ],
)
def test_invalid_milestone(api, inputs, changes, reason):
    well = support.evidence_tables([])["milestone_observations"][1]
    replace_table(inputs, "milestone_observations", [dict(well, **changes)])
    with pytest.raises(ValueError, match=reason):
        api.build_integration(*inputs)


@pytest.mark.parametrize(
    "bounds",
    [
        "2020/2026",
        "2020-02/2020-03",
        "2020-02-29/2020-03-01",
        "2016-H1/2016-H2",
        "2016-10/2017",
        "2016-H2/2016-10",
    ],
)
def test_ordered_date_range_preserved(api, inputs, tmp_path, bounds):
    row = support.evidence_tables([])["milestone_observations"][0]
    row.update(precision="range", event_date=bounds)
    replace_table(inputs, "milestone_observations", [row])
    assert read_public(api, inputs, tmp_path)["evidence"]["milestone_observations"] == [
        row
    ]


def test_invalid_development(api, inputs):
    fields = support.field_rows()
    fields[0]["development"] = False
    replace_table(inputs, "field_observations", fields)
    with pytest.raises(ValueError, match="development"):
        api.build_integration(*inputs)


def test_null_parent_pin(api, inputs):
    path = inputs[0] / "manifest.json"
    manifest = json.loads(path.read_text())
    support.write_json(path, dict(manifest, inherited_cost_input=None))
    with pytest.raises(ValueError, match="parent|inherited"):
        api.build_integration(*inputs)


@pytest.mark.parametrize("scope", ["phase", "well"])
@pytest.mark.parametrize("development", ["Unassigned", " Unassigned\t", "   "])
def test_project_parent_conflict(api, inputs, scope, development):
    rows = [
        dict(
            scope=scope,
            subject="Phase 1" if scope == "phase" else "Well 1",
            source_ref="s1",
            precision="year",
            event_date=year,
            parent_entity_id=None,
            development=development,
            project=project,
        )
        for year, project in [("2020", "A"), ("2026", "B")]
    ]
    replace_table(inputs, "milestone_observations", rows)
    with pytest.raises(ValueError, match="parent"):
        api.build_integration(*inputs)


def test_reject_redirected_field_depth(api, inputs, tmp_path):
    fields = support.field_rows()
    fields[0]["water_depth_scope"] = "field"
    replace_table(inputs, "field_observations", fields)
    bundle = read_public(api, inputs, tmp_path)
    dataset = bundle["manifest"]["dataset_id"]
    cameia = api.CatalogEvidence(bundle).entity(f"{dataset}:ao-cameia")
    assert [record["observation"] for record in cameia["records"]] == [fields[0]]
    link = next(
        r
        for r in bundle["links"]["records"]
        if r["entity_id"] == f"{dataset}:ao-cameia"
    )
    link["entity_id"] = f"{dataset}:development:dalia"
    reject_rewritten(api, bundle, tmp_path, "field evidence identity")


@pytest.mark.parametrize("placeholder", ["Unassigned ", "\tUnassigned\n"])
def test_padded_unassigned_has_no_scope(api, inputs, tmp_path, placeholder):
    fields = support.field_rows()
    for field in fields:
        field["development"] = placeholder
    replace_table(inputs, "field_observations", fields)
    costs = support.evidence_tables([])["cost_observations"]
    costs[0]["entity_or_scope"] = placeholder
    replace_table(inputs, "cost_observations", costs)
    bundle = read_public(api, inputs, tmp_path)
    assert not bundle["relationships"]
    assert not any(e["entity_type"] == "development" for e in bundle["entities"])
    link = next(
        r for r in bundle["links"]["records"] if r["table"] == "cost_observations"
    )
    assert link["subject"] == placeholder
    assert link["link_status"] == "unresolved" and link["entity_id"] is None


@pytest.mark.parametrize(
    "bounds",
    [
        "2020-12-31/2020-W01-1",
        "2020-W01-1/2021-12-31",
        "2019/２０２０",
        "2016-H2/2016-H1",
        "2017/2016-10",
        "2016-10/2016-H1",
        "2016-H3/2017",
    ],
)
def test_range_requires_canonical_calendar_bounds(api, inputs, bounds):
    row = support.evidence_tables([])["milestone_observations"][0]
    row.update(precision="range", event_date=bounds)
    replace_table(inputs, "milestone_observations", [row])
    with pytest.raises(ValueError, match="date"):
        api.build_integration(*inputs)


@pytest.mark.parametrize("key", ["parent_entity_id", "development", "project"])
def test_milestone_parent_requires_text(api, key):
    tables = support.evidence_tables([])
    well = tables["milestone_observations"][1]
    for value in NON_TEXT:
        well[key] = value
        with pytest.raises(ValueError, match="parent"):
            api.validate_evidence(tables)


def test_unknown_precision_requires_absent_date(api):
    for value in (True, "2020-02-30", np.ma.masked, np.nan, np.int32(0)):
        with pytest.raises(ValueError, match="date"):
            api.validation.validate_date({"precision": "unknown", "event_date": value})


@pytest.mark.parametrize("scope", ["phase", "well"])
@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"project": "B"}, "parent"),
        ({"precision": "range", "event_date": "2020-12-31/2020-W01-1"}, "date"),
    ],
)
def test_rewritten_milestone_at_public_gates(
    api, inputs, tmp_path, scope, changes, reason
):
    rows = [
        dict(
            scope=scope,
            subject="Phase 1" if scope == "phase" else "Well 1",
            source_ref="s1",
            precision="year",
            event_date=year,
            parent_entity_id=None,
            development=" Unassigned ",
            project="A",
        )
        for year in ("2020", "2026")
    ]
    replace_table(inputs, "milestone_observations", rows)
    bundle = read_public(api, inputs, tmp_path)
    evidence = bundle["evidence"]
    assert evidence["milestone_observations"] == rows
    evidence["milestone_observations"][1].update(changes)

    # Give the rewritten observation consistent links and synthetic approvals.
    manifest = bundle["manifest"]
    bundle["links"] = api.build_links(
        manifest["dataset_id"], evidence, bundle["entities"], inputs[2]
    )
    bundle["eligibility"] = api.eligibility_matrix(bundle["links"], [])
    bundle["eligibility"] = support.reviewed_matrix(bundle)
    manifest["eligibility_sha256"] = api.row_fingerprint(bundle["eligibility"])
    reject_rewritten(api, bundle, tmp_path, reason)


@pytest.mark.parametrize("key", ["parent_entity_id", "project"])
def test_registered_parent_must_be_text_even_with_a_development(api, key):
    fields = support.field_rows()
    phase = fields[-1]
    phase["development"] = "Alpha"
    tables = support.evidence_tables(fields)
    for value in NON_TEXT:
        phase[key] = value
        with pytest.raises(ValueError, match="parent"):
            api.validate_evidence(tables)


@pytest.mark.parametrize("scope", ["phase", "well"])
def test_direct_registry_rejects_conflicting_projects(api, scope):
    tables = support.evidence_tables([])
    tables["milestone_observations"] = [
        dict(
            tables["milestone_observations"][1],
            scope=scope,
            development="Unassigned ",
            project=project,
            event_date=year,
            precision="year",
        )
        for year, project in [("2020", "A"), ("2026", "B")]
    ]
    with pytest.raises(ValueError, match="parent"):
        api.supplement_registry("synthetic", tables, [])


def test_parent_scope_rejects_malformed_inputs(api):
    parent_scope = api.input_contract.parent_scope
    for invalid in (*NON_TEXT, None, "  "):
        with pytest.raises(ValueError, match="parent"):
            parent_scope(invalid)
        with pytest.raises(ValueError, match="parent"):
            parent_scope({}, invalid)
        with pytest.raises(ValueError, match="parent"):
            parent_scope({}, (invalid,))


def test_registry_requires_dataset_tables_and_entities(api):
    tables = support.evidence_tables([])
    for value in (*NON_TEXT, None, "  "):
        with pytest.raises(ValueError, match="dataset"):
            api.supplement_registry(value, tables, [])
        with pytest.raises(ValueError, match="evidence"):
            api.supplement_registry("synthetic", value, [])
        with pytest.raises(ValueError, match="registry"):
            api.supplement_registry("synthetic", tables, [value])


@pytest.mark.parametrize(
    "table,key",
    [
        ("sources", "source_ref"),
        ("field_observations", "entity_type"),
        ("cost_observations", "scope_type"),
    ],
)
def test_missing_or_nontext_scope_columns(api, table, key):
    tables = support.evidence_tables(support.field_rows())
    for row in tables[table]:
        del row[key]
    with pytest.raises(ValueError, match="source|scope"):
        api.validate_evidence(tables)
    for value in (*NON_TEXT, None, "  "):
        for row in tables[table]:
            row[key] = value
        with pytest.raises(ValueError, match="source|scope"):
            api.validate_evidence(tables)


@pytest.mark.parametrize("scope", ["development_phase", "well"])
def test_distinct_registered_ids_do_not_need_name_resolution(
    api, inputs, tmp_path, scope
):
    template = support.field_rows()[-1]
    rows = [
        dict(template, entity_id=identifier, entity_type=scope, project=project)
        for identifier, project in [("ao-first", "A"), ("ao-second", "B")]
    ]
    replace_table(inputs, "field_observations", rows)
    bundle = read_public(api, inputs, tmp_path)
    reader = api.CatalogEvidence(bundle)
    for row in rows:
        view = reader.entity(bundle["manifest"]["dataset_id"] + ":" + row["entity_id"])
        assert [record["observation"] for record in view["records"]] == [row]


@pytest.mark.parametrize(
    "scope,subject,target",
    [
        ("well", "Landana North #1", "development:dalia"),
        ("well", "Landana North #1", None),
        ("phase", "Phase 1", "ao-phase"),
        ("phase", "Phase 1", None),
        ("phase", "Mafumeira Sul", "ao-cameia"),
        ("field", "Dalia", "development:dalia"),
        ("development", "Dalia", "ao-dalia"),
        ("wellhead", "Dalia", "ao-dalia"),
    ],
)
def test_milestone_target_at_public_gates(
    api, inputs, tmp_path, scope, subject, target
):
    if scope != "well":
        row = support.evidence_tables([])["milestone_observations"][1]
        replace_table(
            inputs, "milestone_observations", [dict(row, scope=scope, subject=subject)]
        )
    bundle = read_public(api, inputs, tmp_path)
    link = next(
        r
        for r in bundle["links"]["records"]
        if r["table"] == "milestone_observations" and r["subject"] == subject
    )
    if scope == "wellhead":
        assert link["entity_id"] is None
        link["link_status"] = "candidate"
    else:
        view = api.CatalogEvidence(bundle).entity(link["entity_id"])
        assert view["entity"]["entity_type"] == scope
        assert view["entity"]["primary_name"] == subject
        assert [
            r["observation"]["event_date"]
            for r in view["records"]
            if r["table"] == "milestone_observations"
        ] == ["2029-H1"]
    link["entity_id"] = (
        bundle["manifest"]["dataset_id"] + ":" + target if target else None
    )
    reject_rewritten(api, bundle, tmp_path, "milestone")


@pytest.mark.parametrize("key", ["subject", "entity_id", "link_status"])
def test_milestone_link_requires_text_columns(api, inputs, tmp_path, key):
    bundle = read_public(api, inputs, tmp_path)
    links = [
        r for r in bundle["links"]["records"] if r["table"] == "milestone_observations"
    ]
    for link in links:
        del link[key]
    reject_rewritten(api, bundle, tmp_path, "milestone")
    for value in (*NON_TEXT, None, " ", "wrong"):
        for link in links:
            link[key] = value
        with pytest.raises(ValueError, match="milestone"):
            api.storage._validate_scope_bindings(bundle)


@pytest.mark.parametrize("scope", ["well", "phase"])
@pytest.mark.parametrize("change", ["detach", "redirect"])
def test_supplemental_milestone_identity(api, inputs, tmp_path, scope, change):
    row = support.evidence_tables([])["milestone_observations"][1]
    replace_table(inputs, "milestone_observations", [dict(row, scope=scope)])
    bundle = read_public(api, inputs, tmp_path)
    link = next(r for r in bundle["links"]["records"] if r["subject"] == row["subject"])
    entity = next(e for e in bundle["entities"] if e["entity_id"] == link["entity_id"])
    if change == "detach":
        entity["primary_name"] = "Other"
        link.update(entity_id=None, link_status="unresolved")
    else:
        dataset = bundle["manifest"]["dataset_id"]
        link["entity_id"] = entity["entity_id"] = f"{dataset}:{scope}:other"
    reject_rewritten(api, bundle, tmp_path, "milestone")


def test_scope_bindings_require_a_bundle(api):
    for value in (*NON_TEXT, None, "malformed"):
        with pytest.raises(ValueError, match="bundle"):
            api.storage._validate_scope_bindings(value)


@pytest.mark.parametrize("scope", ["phase", "well"])
@pytest.mark.parametrize("fallback", ["development", "project"])
def test_parent_id_is_not_a_parent_name(api, inputs, tmp_path, scope, fallback):
    template = support.field_rows()[-1]
    fields = [
        dict(template, entity_type="development", entity_id=key, name=name)
        for key, name in [("K1", "Kaminho"), ("K2", "K1")]
    ]
    rows = [
        dict(
            scope=scope,
            subject="Phase 1" if scope == "phase" else "Well 1",
            source_ref="s1",
            precision="year",
            event_date=year,
            parent_entity_id="K1",
            development="Kaminho",
        )
        for year in ("2020", "2026")
    ]
    replace_table(inputs, "field_observations", fields)
    replace_table(inputs, "milestone_observations", rows)
    bundle = read_public(api, inputs, tmp_path)
    evidence = bundle["evidence"]
    later = evidence["milestone_observations"][1]
    later.update(parent_entity_id=None, development=None)
    later[fallback] = "K1"

    manifest = bundle["manifest"]
    bundle["links"] = api.build_links(
        manifest["dataset_id"], evidence, bundle["entities"], inputs[2]
    )
    bundle["eligibility"] = api.eligibility_matrix(bundle["links"], [])
    bundle["eligibility"] = support.reviewed_matrix(bundle)
    manifest["eligibility_sha256"] = api.row_fingerprint(bundle["eligibility"])
    reject_rewritten(api, bundle, tmp_path, "parent")
    replace_table(inputs, "milestone_observations", evidence["milestone_observations"])
    with pytest.raises(ValueError, match="parent"):
        api.build_integration(*inputs)


@pytest.mark.parametrize("regenerate", [False, True])
@pytest.mark.parametrize("member", ["field", "development_phase"])
def test_membership_rejects_renamed_entities(api, inputs, tmp_path, member, regenerate):
    cameia = dict(support.field_rows()[0], entity_type=member, development="Alpha")
    fields = [cameia] + [
        dict(
            support.field_rows()[-1],
            entity_type="development",
            entity_id=key,
            name=name,
        )
        for key, name in [("ao-alpha", "Alpha"), ("ao-beta", "Beta")]
    ]
    replace_table(inputs, "field_observations", fields)
    bundle = read_public(api, inputs, tmp_path)
    dataset = bundle["manifest"]["dataset_id"]
    assert bundle["relationships"][0]["object_entity_id"] == f"{dataset}:ao-alpha"
    entities = {e["origin_entity_id"]: e for e in bundle["entities"]}
    if regenerate:
        entities["ao-alpha"]["primary_name"] = "Beta"
        entities["ao-beta"]["primary_name"] = "Alpha"
        bundle["relationships"] = api.build_relationships(
            dataset, bundle["evidence"], bundle["entities"]
        )
        assert bundle["relationships"][0]["object_entity_id"] == f"{dataset}:ao-beta"
    else:
        entities["ao-cameia"]["primary_name"] = "Another subject"
    reject_rewritten(api, bundle, tmp_path, "registry|relationship")


def test_scope_claims_and_relationship_input_domains(api):
    evidence = support.evidence_tables([])
    for invalid in (*NON_TEXT, None, "bad input"):
        with pytest.raises(ValueError, match="evidence"):
            list(api.input_contract.scope_claims(invalid))
        with pytest.raises(ValueError, match="dataset"):
            api.build_relationships(invalid, evidence, [])
        with pytest.raises(ValueError, match="evidence"):
            api.build_relationships("synthetic", invalid, [])
        with pytest.raises(ValueError, match="registry"):
            api.build_relationships("synthetic", evidence, [invalid])
        if not isinstance(invalid, list):
            with pytest.raises(ValueError, match="registry"):
                api.build_relationships("synthetic", evidence, invalid)


@pytest.mark.parametrize(
    "key",
    ["entity_id", "primary_name", "entity_type", "evidence_record_id", "source_ref"],
)
def test_registry_columns_match_observations(api, inputs, tmp_path, key):
    bundle = read_public(api, inputs, tmp_path)
    for entity in bundle["entities"]:
        del entity[key]
    with pytest.raises(ValueError, match="registry"):
        api.storage._validate_scope_bindings(bundle)
    for value in (*NON_TEXT, None, "  ", "incorrect"):
        for entity in bundle["entities"]:
            entity[key] = value
        with pytest.raises(ValueError, match="registry"):
            api.storage._validate_scope_bindings(bundle)


@pytest.mark.parametrize("scope", ["development_phase", "well"])
@pytest.mark.parametrize("parent", ["parent_entity_id", "development"])
@pytest.mark.parametrize("by_id", [False, True])
@pytest.mark.parametrize("kind", ["development_system", "development"])
def test_deferred_development_withholds_dependent_milestone(
    api, inputs, tmp_path, scope, parent, by_id, kind
):
    """A prohibited development drops the milestones whose parent it identifies."""
    phase = dict(support.field_rows()[-1], entity_type=scope, development="Mafumeira")
    if by_id:
        phase.update(development=None, parent_entity_id="ao-mafumeira")
    fields = [
        phase,
        dict(
            phase,
            entity_type=kind,
            entity_id="ao-mafumeira",
            name="Mafumeira",
            development=None,
        ),
    ]
    row = dict(
        support.evidence_tables([])["milestone_observations"][1],
        scope=scope.replace("development_", ""),
        subject=phase["name"],
        event_date="2029-H1",
        precision="half_year",
    )
    row[parent] = "ao-mafumeira" if parent == "parent_entity_id" else "Mafumeira"
    replace_table(inputs, "field_observations", fields)
    replace_table(inputs, "milestone_observations", [row])
    matrix = support.reviewed_matrix(api.build_integration(*inputs))
    development = next(
        r
        for r in matrix
        if r["table"] == "field_observations" and r["record_id"].endswith("mafumeira")
    )
    development.update(decision="prohibited")
    bundle = api.public_export(api.build_integration(*inputs, eligibility=matrix))
    out = tmp_path / "public"
    api.write_bundle(bundle, out)
    readback = api.read_bundle(out, public_only=True)
    tables = {r["table"] for r in readback["links"]["records"]}
    names = {e["primary_name"] for e in readback["entities"]}
    assert "Mafumeira Sul" in names and "Mafumeira" not in names
    # Only a mismatched ID/name pair needs the withheld development.
    assert ("milestone_observations" in tables) == (
        (parent == "parent_entity_id") == by_id
    )


@pytest.mark.parametrize("scope", ["phase", "well"])
@pytest.mark.parametrize("registered", [False, True])
@pytest.mark.parametrize("kind", ["development_system", "development"])
def test_deferred_development_between_milestones(
    api, inputs, tmp_path, scope, registered, kind
):
    """Keep the first assigned parent when only development evidence unifies forms."""
    subject = dict(support.field_rows()[-1], entity_type=scope)
    development = dict(
        subject, entity_type=kind, entity_id="ao-mafumeira", name="Mafumeira"
    )
    fields = [development, subject] if registered else [development]
    first = dict(
        support.evidence_tables([])["milestone_observations"][1],
        scope=scope,
        subject=subject["name"],
        development="Mafumeira",
    )
    later = dict(first, event_date="2030-H2", development=None, project="Mafumeira")
    replace_table(inputs, "field_observations", fields)
    replace_table(inputs, "milestone_observations", [first, later])
    bundle = read_public(api, inputs, tmp_path)
    assert bundle["evidence"]["milestone_observations"] == [first, later]

    matrix = support.reviewed_matrix(api.build_integration(*inputs))
    for decision in matrix:
        if decision["record_id"].endswith(":ao-mafumeira"):
            decision.update(decision="prohibited")
    export = api.public_export(api.build_integration(*inputs, eligibility=matrix))
    out = tmp_path / "partial"
    api.write_bundle(export, out)
    public = api.read_bundle(out, public_only=True)
    assert public["evidence"]["milestone_observations"] == [first]
    assert public["evidence"]["field_observations"] == fields[1:]


def test_link_inputs_require_typed_rows_and_identifiers(api, inputs):
    bundle = api.build_integration(*inputs)
    evidence, entities = bundle["evidence"], bundle["entities"]
    args = [bundle["manifest"]["dataset_id"], evidence, entities, inputs[2]]
    for invalid in (*NON_TEXT, None, "  ", "bad input"):
        for index in range(len(args)):
            with pytest.raises(ValueError):
                api.build_links(*args[:index], invalid, *args[index + 1 :])
        with pytest.raises(ValueError, match="registry"):
            api.build_links("synthetic", evidence, [invalid], inputs[2])
    for table in api.TABLES:
        incomplete = evidence.copy()
        del incomplete[table]
        with pytest.raises(ValueError, match="evidence"):
            api.build_links("synthetic", incomplete, entities, inputs[2])
    for milestone in evidence["milestone_observations"]:
        del milestone["subject"]
    with pytest.raises(ValueError, match="subject"):
        api.build_links(*args)


def test_link_target_requires_typed_inputs(api, inputs):
    bundle = api.build_integration(*inputs)
    registry = bundle["entities"]
    args = [
        bundle["manifest"]["dataset_id"],
        "milestone_observations",
        bundle["evidence"]["milestone_observations"][0],
        registry,
        {entity["entity_id"]: entity for entity in registry},
    ]
    for invalid in (*NON_TEXT, None, "  ", "bad input"):
        for index in range(len(args)):
            if index == 3 and isinstance(invalid, list):
                continue  # An empty registry is valid.
            with pytest.raises(ValueError):
                api.storage.link_builder._linked_entity(
                    *args[:index], invalid, *args[index + 1 :]
                )


@pytest.mark.parametrize("registered", ["both", "first", "second"])
def test_partial_export_with_same_slug_developments(api, inputs, tmp_path, registered):
    """Withhold registered developments but keep both fields and any real supplement."""
    cameia, dalia = support.field_rows()[:2]
    cameia["development"] = "Mafumeira Sul"
    dalia["development"] = "Mafumeira-Sul"
    fields = [cameia, dalia]
    parents = []
    for which, key, field in [
        ("first", "ao-dev", cameia),
        ("second", "ao-second", dalia),
    ]:
        if registered in ("both", which):
            parents.append(
                dict(
                    support.field_rows()[-1],
                    entity_type="development",
                    entity_id=key,
                    name=field["development"],
                )
            )
    replace_table(inputs, "field_observations", fields + parents)
    replace_table(inputs, "milestone_observations", [])
    full = read_public(api, inputs, tmp_path)
    assert len(full["relationships"]) == 2

    matrix = support.reviewed_matrix(api.build_integration(*inputs))
    for decision in matrix:
        if decision["record_id"].endswith((":ao-dev", ":ao-second")):
            decision["decision"] = "prohibited"
    partial = api.public_export(api.build_integration(*inputs, eligibility=matrix))
    out = tmp_path / "partial"
    api.write_bundle(partial, out)
    public = api.read_bundle(out, public_only=True)
    assert public["evidence"]["field_observations"] == fields
    dataset = public["manifest"]["dataset_id"]
    target = f"{dataset}:development:mafumeira-sul"
    names = {e["entity_id"]: e["primary_name"] for e in public["entities"]}
    assert names[f"{dataset}:ao-cameia"] == "Cameia"
    assert names[f"{dataset}:ao-dalia"] == "Dalia"
    if registered == "both":
        assert target not in names
        assert public["relationships"] == []
    else:
        retained = dalia if registered == "first" else cameia
        assert names[target] == retained["development"]
        (membership,) = public["relationships"]
        assert membership["subject_entity_id"] == f"{dataset}:{retained['entity_id']}"
        assert membership["object_entity_id"] == target


def test_field_development_filter_requires_a_set_of_names(api):
    evidence = support.evidence_tables([])
    for value in (*NON_TEXT, None, "Alpha", {" "}, {None}, {np.int32(1)}):
        with pytest.raises(ValueError, match="development"):
            api.supplement_registry("synthetic", evidence, [], field_developments=value)
