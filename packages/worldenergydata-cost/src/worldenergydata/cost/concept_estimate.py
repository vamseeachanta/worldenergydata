"""One entry point for a concept's CAPEX, OPEX and ABEX in a stated money year (#1925).

This module adds no cost model. It calls what exists:

* CAPEX: :func:`worldenergydata.cost.scope_check.check_scope` against the unit-cost
  benchmark table, restated from the table's USD 2026 basis to ``money_year`` with
  :meth:`worldenergydata.cost.escalation.CostEscalator.factor` (``public_only=True``).
* OPEX and ABEX: ``NOT_EVALUATED`` with the reason. No fallback fraction of CAPEX.

Every evaluated element carries its range, comparables, sources and escalation
trace. Fewer than five comparables, a relaxed grouping key or an unbenchmarked
quantity marks the element ``indicative``. Method and limits:
``docs/modules/cost/CONCEPT_ESTIMATE.md``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import tempfile
from dataclasses import asdict, dataclass, field
from math import isfinite
from pathlib import Path
from typing import Iterable

from .escalation import TARGET_YEAR, CostEscalator, validate_year
from .scope_check import DEFAULT_BENCHMARKS, check_scope
from .timeseries.dataset import read_timeseries_csv

DEFAULT_INDICES = Path("data/modules/cost/curated/cost_component_timeseries.csv")
SCHEMA_VERSION = "1"
MIN_COMPARABLES = 5

EVALUATED = "EVALUATED"
NO_COMPARABLES = "NO_COMPARABLES"
NOT_EVALUATED = "NOT_EVALUATED"

OPEX_REASON = (
    "No OPEX comparable set on a stated money basis exists yet. The field OPEX "
    "observations (data/modules/cost/curated/field_opex_observations.csv, #1923) "
    "keep each figure in its source currency and money year, with no exchange rate "
    "or escalation, and define no comparable-selection rule for a concept scope. "
    "No fallback fraction of CAPEX is used."
)
ABEX_REASON = (
    "No ABEX comparable set on a stated money basis exists yet. In "
    "data/modules/cost/curated/abex_observations.csv the BSEE Gulf rows (USD, lease "
    "totals) have an undisclosed price basis, and the rows with a stated basis are in "
    "GBP, NOK or AUD with no exchange rate applied; no rule maps a concept scope to "
    "lease or asset comparables. No fallback fraction of CAPEX is used."
)


@dataclass(frozen=True)
class ConceptScope:
    """A field-development concept. Labels must match the benchmark table.

    ``host_type`` and ``development_type`` are the table's own labels; see
    ``docs/modules/cost/SCOPE_CHECK.md`` for the matching and fallback rules.
    """

    water_depth_m: float
    host_type: str
    region: str | None = None
    development_type: str | None = None
    wells: int = 0
    subsea_trees: int = 0
    surf_km: float = 0
    peak_boepd: float = 0
    recoverable_resource_boe: float = 0
    field_life_years: int | None = None
    invented: bool = False

    def scope_check_input(self) -> dict:
        """Return the scope in the scope-check input vocabulary."""
        scope = {
            "water_depth_m": self.water_depth_m,
            "host_type": self.host_type,
            "wells": self.wells,
            "trees": self.subsea_trees,
            "surf_km": self.surf_km,
            "recoverable_resource_boe": self.recoverable_resource_boe,
        }
        if isinstance(self.peak_boepd, bool) or not isinstance(
            self.peak_boepd, (int, float)
        ):
            raise ValueError("peak_boepd must be a finite nonnegative number")
        scope["peak_production_kboed"] = self.peak_boepd / 1000
        for key in ("region", "development_type"):
            if getattr(self, key) is not None:
                scope[key] = getattr(self, key)
        if self.invented:
            scope["invented"] = True
        return {
            key: value
            for key, value in scope.items()
            if not (isinstance(value, (int, float)) and value == 0)
            or key == "water_depth_m"
        }


@dataclass
class ConceptEstimate:
    """CAPEX, OPEX and ABEX elements for one concept in one money year."""

    money_year: int
    capex: dict
    opex: dict
    abex: dict
    scope: dict
    held_out_projects: list[str] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION

    def as_dict(self) -> dict:
        return asdict(self)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _not_evaluated(reason: str) -> dict:
    return {"status": NOT_EVALUATED, "reason": reason}


def _held_out_table(source: Path, projects: Iterable[str]) -> tuple[str, int]:
    """Return the benchmark CSV text without any group that names a held-out project.

    Groups are summary rows, so a held-out project cannot be removed from a
    multi-project group without the underlying values; the whole group is dropped.
    """
    held = set(projects)
    text = Path(source).read_bytes().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or "comparables" not in reader.fieldnames:
        raise ValueError("benchmark table is missing required columns")
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=reader.fieldnames, lineterminator="\n")
    writer.writeheader()
    dropped = 0
    for row in reader:
        ids = {value.strip() for value in (row["comparables"] or "").split(";")}
        if ids & held:
            dropped += 1
            continue
        writer.writerow(row)
    return output.getvalue(), dropped


def _capex(
    scope: ConceptScope,
    money_year: int,
    benchmark_path: Path,
    indices_path: Path,
    held_out: list[str],
) -> dict:
    check_input = scope.scope_check_input()
    limitations = []
    # Validate against the full table first, so input errors stay input errors.
    check = check_scope(check_input, benchmark_path)
    if held_out:
        text, dropped = _held_out_table(benchmark_path, held_out)
        limitations.append(
            f"Held out {len(held_out)} project(s); {dropped} benchmark group(s) "
            "naming them were removed whole."
        )
        with tempfile.TemporaryDirectory() as folder:
            filtered = Path(folder) / "benchmarks-held-out.csv"
            filtered.write_text(text, encoding="utf-8", newline="")
            try:
                check = check_scope(check_input, filtered)
            except ValueError as error:
                # The held-out project was the only row for this label or table.
                if not any(
                    phrase in str(error)
                    for phrase in ("no usable benchmark rows", "host_type must match")
                ):
                    raise
                check = {
                    "range": None,
                    "reason": "no close comparables",
                    "limitations": [
                        "No benchmark row with this host label remains after hold-out."
                    ],
                }
    # Provenance names the supplied table; a hold-out's temporary copy is reported
    # separately because it is deleted before this function returns.
    sources = {
        "benchmark_table": str(benchmark_path),
        "benchmark_sha256": _sha256(benchmark_path),
    }
    if held_out and check.get("benchmark_sha256"):
        sources["held_out_table_sha256"] = check["benchmark_sha256"]
    if check["range"] is None:
        return {
            "status": NO_COMPARABLES,
            "reason": check.get("reason", "no close comparables"),
            "range": None,
            "comparables": [],
            "comparable_count": 0,
            "indicative": True,
            "sources": sources,
            "limitations": limitations + check.get("limitations", []),
            "unbenchmarked_elements": check.get("unbenchmarked_elements", []),
        }
    if check["cost_basis"] != "USD_2026":
        return _not_evaluated(
            "Benchmark values are nominal and their price year is not supplied; "
            "they cannot be restated to a money year."
        ) | {"sources": sources}
    escalator = CostEscalator(read_timeseries_csv(indices_path))
    escalation = escalator.factor(TARGET_YEAR, money_year, public_only=True)
    factor = escalation.factor
    alternatives = {}
    for metric, interval in check["range"].items():
        values = {
            key: interval[key] * factor / 1_000_000 for key in ("p10", "p50", "p90")
        }
        if not all(isfinite(value) for value in values.values()):
            raise ValueError("restated CAPEX exceeds finite numerical range")
        alternatives[metric] = values | {
            "n": interval["n"],
            "quantity": interval["quantity"],
            "benchmark_unit": interval["benchmark_unit"],
            "comparables": interval["comparables"],
            "matched_group": check["matched_group"][metric],
        }
    comparables = check["comparables"]
    return {
        "status": EVALUATED,
        "unit": f"USD_MM_{money_year}",
        "range": alternatives,
        "comparables": comparables,
        "comparable_count": len(comparables),
        "indicative": bool(
            check["indicative_only"] or len(comparables) < MIN_COMPARABLES
        ),
        "method": check["method"],
        "sources": sources
        | {"index_table": str(indices_path), "index_sha256": _sha256(indices_path)},
        "escalation": {
            "from_basis": "USD_2026",
            "to_year": money_year,
            "factor": factor,
            "index_path": escalation.index_used,
            "public_only": True,
            "note": escalation.note,
        },
        "limitations": limitations
        + check["limitations"]
        + [
            "Each metric is an alternative whole-project CAPEX range; they overlap "
            "and must not be added.",
            "Benchmark USD 2026 values are restated with the public-index path only; "
            "the index path that produced the table's 2026 basis may differ.",
        ],
        "unbenchmarked_elements": check["unbenchmarked_elements"],
    }


def estimate_concept(
    scope: ConceptScope,
    money_year: int = TARGET_YEAR,
    *,
    benchmark_path: Path | str = DEFAULT_BENCHMARKS,
    indices_path: Path | str = DEFAULT_INDICES,
    held_out_projects: Iterable[str] = (),
) -> ConceptEstimate:
    """Return CAPEX, OPEX and ABEX elements for ``scope`` in ``money_year`` USD.

    ``held_out_projects`` (benchmark ids such as ``PROJECT:Anchor``) removes every
    benchmark group naming them, for back-tests. Raises ``ValueError`` on invalid
    input and ``FileNotFoundError`` when a table is absent.
    """
    if not isinstance(scope, ConceptScope):
        raise ValueError("scope must be a ConceptScope")
    year = validate_year(money_year)
    held = sorted({str(project) for project in held_out_projects})
    capex = _capex(scope, year, Path(benchmark_path), Path(indices_path), held)
    if scope.field_life_years is not None:
        capex.setdefault("limitations", []).append(
            "field_life_years is not a CAPEX matching key; it is kept for OPEX."
        )
    return ConceptEstimate(
        money_year=year,
        capex=capex,
        opex=_not_evaluated(OPEX_REASON),
        abex=_not_evaluated(ABEX_REASON),
        scope=asdict(scope),
        held_out_projects=held,
    )


def scope_from_json(payload: dict) -> tuple[ConceptScope, int, list[str]]:
    """Build a scope, money year and hold-out list from a decoded JSON object."""
    if not isinstance(payload, dict):
        raise ValueError("input must be a JSON object")
    data = dict(payload)
    money_year = data.pop("money_year", TARGET_YEAR)
    held = data.pop("held_out_projects", [])
    if not isinstance(held, list) or not all(isinstance(item, str) for item in held):
        raise ValueError("held_out_projects must be a list of strings")
    allowed = set(ConceptScope.__dataclass_fields__)
    if set(data) - allowed:
        raise ValueError(
            "input contains unsupported keys: " + ", ".join(sorted(set(data) - allowed))
        )
    try:
        scope = ConceptScope(**data)
    except TypeError as error:
        raise ValueError("water_depth_m and host_type are required") from error
    return scope, money_year, held
