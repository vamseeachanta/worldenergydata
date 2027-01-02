"""Catalog build links helpers."""

from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__:
    from . import catalog_build_common as common
else:
    _spec = importlib.util.spec_from_file_location(
        "catalog_build_common", Path(__file__).with_name("catalog_build_common.py")
    )
    common = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(common)

TABLES = common.TABLES
input_contract = common.input_contract
record_id = common.record_id
row_fingerprint = common.row_fingerprint
read_csv = common.read_csv
require = common.validation.require
nonblank = common.validation.nonblank
validation = common.validation.evidence


def build_links(dataset, evidence, entities, parent_csv):
    """Group observation links and attach parent costs from a CSV path or parsed pair."""
    if isinstance(parent_csv, tuple):
        require(
            len(parent_csv) == 2
            and isinstance(parent_csv[0], list)
            and all(nonblank(k) for k in parent_csv[0])
            and isinstance(parent_csv[1], list)
            and all(
                isinstance(r, dict)
                and all(isinstance(r.get(k), str) for k in parent_csv[0])
                for r in parent_csv[1]
            ),
            "invalid parent CSV",
        )
        parents = parent_csv
    else:
        require(
            (isinstance(parent_csv, Path) or nonblank(parent_csv))
            and Path(parent_csv).is_file(),
            "invalid parent CSV path",
        )
        parents = read_csv(parent_csv)
    records, parent_records = {}, {}
    for row, link in _observation_links(dataset, evidence, entities):
        rid = link["record_id"]
        if rid in records:
            require(
                records[rid]["sha256"] == link["sha256"], "record identifier collision"
            )
            records[rid]["multiplicity"] += 1
            continue
        if link["table"] == "inherited_cost_records":
            parent = input_contract.parent_link(row, parents, row_fingerprint)
            pid = parent["record_id"]
            parent_records[pid] = parent
            link.update(
                parent_row_fingerprint=parent["sha256"],
                parent_record_id=pid,
                link_status="parent_reference",
            )
            link["dependencies"].append(pid)
        records[rid] = link
    return {
        "records": [records[key] for key in sorted(records)],
        "parent_references": [parent_records[key] for key in sorted(parent_records)],
    }


def _observation_links(dataset, evidence, entities):
    """Yield rows and links for a dataset slug, evidence table lists and typed registry."""
    require(
        nonblank(dataset) and input_contract.DATASET_ID.fullmatch(dataset),
        "invalid dataset identity",
    )
    require(
        isinstance(evidence, dict)
        and all(
            isinstance(evidence.get(t), list)
            and all(isinstance(r, dict) for r in evidence[t])
            for t in TABLES
        ),
        "missing or invalid evidence table",
    )
    require(isinstance(entities, list), "invalid registry")
    keys = ("entity_id", "primary_name", "entity_type", "evidence_record_id")
    for entity in entities:
        require(
            isinstance(entity, dict)
            and all(nonblank(entity.get(k)) for k in keys)
            and entity["entity_type"] in common.TYPES,
            "invalid registry",
        )
    by_id = {e["entity_id"]: e for e in entities}
    developments = validation._development_ids(evidence["field_observations"])
    parent_forms = {}
    for table in TABLES:
        for row in evidence[table]:
            name, entity = _linked_entity(dataset, table, row, entities, by_id)
            rid = record_id(dataset, table, row)
            link = _record_link(dataset, table, row, rid, name, entity)
            # Fields precede milestones. Without an assigned registered parent,
            # the first assigned milestone supplies the form that can stand alone.
            if entity and entity["entity_type"] in {"phase", "well"}:
                parent = input_contract.parent_scope(row)
                if (
                    parent
                    and parent_forms.setdefault(entity["entity_id"], parent) != parent
                ):
                    key, value = validation._parent_identity(row, developments)
                    if key == "parent_entity_id":
                        link["dependencies"].append(
                            by_id[f"{dataset}:{value}"]["evidence_record_id"]
                        )
            yield row, link


def _linked_entity(dataset, table, row, entities, by_id):
    """Resolve a typed evidence row against the registry and its ID index."""
    require(
        nonblank(dataset) and input_contract.DATASET_ID.fullmatch(dataset),
        "invalid dataset identity",
    )
    require(nonblank(table) and table in TABLES, "invalid evidence table")
    require(isinstance(row, dict), "invalid evidence row")
    require(isinstance(entities, list) and isinstance(by_id, dict), "invalid registry")
    if table != "inherited_cost_records":
        require(nonblank(row.get("source_ref")), "invalid source reference")
    else:
        validation.validate_inherited_parent(row)
    name = row.get("name", row.get("project", ""))
    entity = None
    if table == "field_observations":
        require(nonblank(row.get("entity_id")), "invalid original entity identity")
        entity = by_id.get(f"{dataset}:{row['entity_id']}")
        if not entity:
            raise ValueError("missing original entity identity")
    if table == "cost_observations":
        validation.validate_cost(row)
        name = row["entity_or_scope"]
        entity = input_contract.name_candidate(
            entities, input_contract.cost_scope(row), name
        )
    if table == "milestone_observations":
        require(nonblank(row.get("scope")), "invalid milestone scope")
        require(nonblank(row.get("subject")), "invalid milestone subject")
        name = row["subject"]
        if row["scope"] in {"field", "well", "phase", "development"}:
            entity = input_contract.name_candidate(entities, row["scope"], name)
    return name, entity


def _record_link(dataset, table, row, rid, name, entity):
    link = dict(
        record_id=rid,
        table=table,
        sha256=row_fingerprint(row),
        multiplicity=1,
        subject=name,
        entity_id=entity["entity_id"] if entity else None,
        link_status=(
            "resolved"
            if table == "field_observations"
            else "candidate" if entity else "unresolved"
        ),
        dependencies=[],
    )
    if table == "sources":
        link["link_status"] = "source"
    elif table != "inherited_cost_records":
        if not row.get("source_ref"):
            raise ValueError("missing source reference")
        link["dependencies"].append(f"{dataset}:sources:{row['source_ref']}")
    if entity and entity["evidence_record_id"] != rid:
        link["dependencies"].append(entity["evidence_record_id"])
    return link
