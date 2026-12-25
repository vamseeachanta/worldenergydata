"""Read-only BSEE/FDAS CSV readiness evidence for well-operations runs.

Contract: https://github.com/vamseeachanta/worldenergydata/issues/451
This bounded slice inspects explicitly selected catalog entries, never refreshes
or deserializes binary inputs, and makes no publication or engineering-validity
claim. Metadata (vintage, sample scope, locality, pending ingest) is supplied by
the catalog consumer; file modification time is not a source-vintage proxy.

Example::

    evidence = probe_source(
        dataset, data_root, source="bsee", as_of=observation_time,
        data_as_of=source_vintage, max_age=freshness_criterion,
        required_columns=("API_WELL_NUMBER", "LEASE_NUMBER"),
        entity_columns={"well": ("API_WELL_NUMBER",),
                        "lease": ("LEASE_NUMBER",)},
        sampled=False, local_only=False,
    )

Freshness is elapsed time <= the caller's maximum age, with future vintages
rejected. No standard prescribes a default age here; the intended-use criterion
is a required input. Entity mappings are explicit caller assertions about column
semantics, confirmed only for columns with observed nonblank values. For FDAS
column names see fdas/adapters/bsee_adapter.py (WellDataAdapter and
ProductionDataAdapter); other source schemas require their own mappings.
"""

from __future__ import annotations

import csv
import math
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path

from worldenergydata.common.catalog import DatasetEntry
from worldenergydata.common.run_manifest import SourceDatasetRef, _instant

# Entity vocabulary from issue 451, acceptance criteria (not inferred joins).
_ENTITIES = {
    "well",
    "borehole",
    "lease",
    "field",
    "operator",
    "completion",
    "production_interval",
    "activity",
    "operation",
}


def _inspect_csv(path, required_columns, entity_columns):
    """Stream CSV records; return observed structure without retaining payloads."""
    count = 0
    observed = set()
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            # Git LFS pointer specification v1, 'The version' section:
            # https://github.com/git-lfs/git-lfs/blob/main/docs/spec.md
            if (
                stream.readline().strip()
                == "version https://git-lfs.github.com/spec/v1"
            ):
                return "lfs_stub", 0, {}, [], []
            stream.seek(0)
            reader = csv.reader(stream, strict=True)
            header = next(reader, [])
            if not header:
                return "empty", 0, {}, [], []
            if any(not name.strip() for name in header) or len(set(header)) != len(
                header
            ):
                return "invalid", 0, {}, [], []
            for row in reader:
                if not row:
                    continue
                if len(row) != len(header):
                    return "invalid", count, {}, [], []
                if any(value.strip() for value in row):
                    count += 1
                    observed.update(
                        name for name, value in zip(header, row) if value.strip()
                    )
    except FileNotFoundError:
        return "missing", 0, {}, [], []
    except (UnicodeError, csv.Error):
        return "invalid", 0, {}, [], []
    except OSError:
        return "unreadable", 0, {}, [], []
    entities = {
        entity: [column for column in columns if column in observed]
        for entity, columns in entity_columns.items()
        if any(column in observed for column in columns)
    }
    missing = sorted(set(required_columns) - set(header))
    unpopulated = sorted((set(required_columns) & set(header)) - observed)
    return "available" if count else "empty", count, entities, missing, unpopulated


def probe_source(
    dataset: DatasetEntry,
    data_root: Path,
    *,
    source: str,
    as_of: datetime,
    data_as_of: datetime | None,
    max_age: timedelta,
    required_columns: tuple[str, ...],
    entity_columns: Mapping[str, tuple[str, ...]],
    sampled: bool,
    local_only: bool,
    allow_local: bool = False,
    blocked_by: tuple[str, ...] = (),
) -> dict:
    """Return JSON-compatible, path-free evidence for one selected catalog entry.

    ``usable`` denotes CSV structure/freshness/scope eligibility only. It does
    not qualify units, provenance, field values, script imports or publication.
    ``blocked_by`` contains unresolved ingest issue references supplied by the
    caller; unrelated open issues must not automatically block all datasets.
    Absolute paths, parent traversal and symlink escapes from the explicitly
    supplied data root are rejected. External roots require ``local_only=True``
    from the caller and ``allow_local=True`` for consumption eligibility.
    """
    if source not in {"bsee", "fdas"}:
        raise ValueError("source must be bsee or fdas")
    if any(type(flag) is not bool for flag in (sampled, local_only, allow_local)):
        raise ValueError("scope flags must be explicit booleans")
    if max_age < timedelta(0):
        raise ValueError("max_age must be nonnegative")
    if not required_columns or any(not column.strip() for column in required_columns):
        raise ValueError("required_columns must contain named columns")
    if set(entity_columns) - _ENTITIES:
        raise ValueError("unknown entity mapping")
    for columns in (required_columns, *entity_columns.values()):
        if (
            isinstance(columns, str)
            or not columns
            or any(
                not isinstance(column, str) or not column.strip() for column in columns
            )
        ):
            raise ValueError("column mappings must contain named columns")
    for instant in (as_of, data_as_of):
        if instant is not None and instant.utcoffset() is None:
            raise ValueError("timestamps must include timezone information")
    root = Path(data_root).resolve()
    relative = Path(dataset.path)
    path = (root / relative).resolve()
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or not path.is_relative_to(root)
    ):
        raise ValueError("dataset path must remain within the explicit data root")
    if dataset.format.lower() != "csv":
        availability, rows, entities, missing, unpopulated = (
            "unsupported",
            0,
            {},
            [],
            [],
        )
    else:
        availability, rows, entities, missing, unpopulated = _inspect_csv(
            path, required_columns, entity_columns
        )
    freshness = "not_evaluated"
    if data_as_of is not None:
        age = as_of.astimezone(timezone.utc) - data_as_of.astimezone(timezone.utc)
        freshness = (
            "future"
            if age < timedelta(0)
            else ("current" if age <= max_age else "stale")
        )
    reasons = []
    if availability != "available":
        reasons.append(availability)
    if freshness != "current":
        reasons.append(freshness)
    if missing:
        reasons.append("missing_columns")
    if unpopulated:
        reasons.append("unpopulated_columns")
    if sampled:
        reasons.append("sampled")
    if local_only and not allow_local:
        reasons.append("external_root_requires_opt_in")
    if blocked_by:
        reasons.append("pending_ingest")
    return {
        "dataset": dataset.name,
        "source": source,
        "as_of": as_of.isoformat(),
        "data_as_of": data_as_of.isoformat() if data_as_of is not None else None,
        "max_age_seconds": max_age.total_seconds(),
        "availability": availability,
        "freshness": freshness,
        "row_count": rows,
        "entities": entities,
        "missing_columns": missing,
        "unpopulated_columns": unpopulated,
        "sampled": sampled,
        "local_only": local_only,
        "blocked_by": list(blocked_by),
        "reasons": reasons,
        "usable": not reasons,
        "publication_eligibility": "not_evaluated",
        "limitations": [
            "Caller-supplied metadata and entity semantics are not independently verified.",
            "CSV structure is inspected; units, values and source rights are not qualified.",
            "No script execution or workflow-manifest integration is established.",
        ],
    }


_EVIDENCE_KEYS = frozenset(
    {
        "dataset", "source", "as_of", "data_as_of", "max_age_seconds",
        "availability", "freshness", "row_count", "entities", "missing_columns",
        "unpopulated_columns", "sampled", "local_only", "blocked_by", "reasons",
        "usable", "publication_eligibility", "limitations",
    }
)  # fmt: skip


def manifest_dataset_ref(
    evidence: dict,
    *,
    dataset_version: str | None,
    source_authority: str | None,
    source_url: str | None,
    license: str | None,
    source_class: str | None,
    retrieved_at: str | None,
    content_sha256: str | None,
    derivation_path: tuple[str, ...] | None,
) -> SourceDatasetRef:
    """Translate one ``probe_source`` result into a run-manifest source record.

    Accepted ``evidence``: the unmodified dict from ``probe_source``; any missing
    or extra key, non-builtin type, NaN age, naive or date-only timestamp, or a
    ``usable`` flag inconsistent with ``reasons`` raises ``ValueError``.
    Provenance arguments are caller declarations validated by
    ``SourceDatasetRef`` (opaque IDs, uncredentialed HTTPS URL, lowercase
    SHA-256, quoted ISO timestamp, tuple derivation). Probe outcomes ``missing``,
    ``invalid``, ``unreadable`` and ``unsupported`` have no manifest state and
    are refused. Every probe reason, plus ``provenance_not_supplied`` when a
    declaration is ``None``, becomes ``unavailable_reason``, so the manifest's
    ``readiness()`` stays blocked. ``data_as_of`` keeps the calendar date as
    written in the probe timestamp. Entity mappings are not carried: manifest v1
    has no entity field.
    """
    if type(evidence) is not dict or set(evidence) != _EVIDENCE_KEYS:
        raise ValueError("evidence must be an unmodified probe_source result")
    reasons, seconds = evidence["reasons"], evidence["max_age_seconds"]
    if (
        type(reasons) is not list
        or any(type(r) is not str for r in reasons)
        or type(evidence["usable"]) is not bool
        or evidence["usable"] is bool(reasons)
        or type(evidence["local_only"]) is not bool
        or type(seconds) is not float
        or not math.isfinite(seconds)
        or seconds < 0
        or type(evidence["as_of"]) is not str
        or type(evidence["data_as_of"]) not in (str, type(None))
    ):
        raise ValueError("evidence fields are malformed")
    _instant(evidence["as_of"])
    vintage = evidence["data_as_of"]
    if vintage is not None:
        vintage = _instant(vintage).date().isoformat()
    availability = evidence["availability"]
    if availability in ("lfs_stub", "empty"):
        state = availability
    elif availability != "available":
        raise ValueError(f"probe outcome {availability!r} has no manifest state")
    elif evidence["local_only"]:
        state = "external_only"
    elif evidence["freshness"] == "stale":
        state = "stale"
    else:
        state = "real"
    declared = (
        dataset_version, source_authority, source_url, license,
        source_class, retrieved_at, content_sha256, derivation_path,
    )  # fmt: skip
    if any(value is None for value in declared):
        reasons = [*reasons, "provenance_not_supplied"]
    limit = format(seconds, "f").rstrip("0").rstrip(".")
    return SourceDatasetRef(
        dataset_id=evidence["dataset"],
        dataset_version=dataset_version,
        state=state,
        domain=evidence["source"],
        source_authority=source_authority,
        source_url=source_url,
        license=license,
        source_class=source_class,
        retrieved_at=retrieved_at,
        data_as_of=vintage,
        content_sha256=content_sha256,
        derivation_path=derivation_path,
        freshness_criteria=f"age <= {limit} s at {evidence['as_of']}",
        unavailable_reason="; ".join(reasons) or None,
    )
