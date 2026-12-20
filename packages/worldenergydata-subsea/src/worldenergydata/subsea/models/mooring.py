"""Pydantic validation model for mooring component curated CSV data."""

from math import isfinite
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, field_validator, model_validator


class MooringComponentSpec(BaseModel):
    """A mooring component.

    The curated table holds chain only, calculated from the class formulas in
    IACS UR W22 Rev.6 Table 5 (#2343). Those rows have no manufacturer, and
    studless rows have no mass, because the rule gives no formula for it.
    """

    component_id: str
    component_type: str  # chain, wire_rope, polyester_rope, anchor, connector
    manufacturer: str | None = None  # absent for values from a class formula
    size_mm: float
    mbl_kn: float  # minimum breaking load in kN
    weight_kg_per_m: float | None = None
    material: str | None = None
    grade: str | None = None
    data_source: str
    notes: str | None = None
    link_type: str | None = None  # chain only: studless or stud-link
    proof_load_kn: float | None = None
    mbl_formula: str | None = None  # d is size_mm in mm, load in kN
    proof_formula: str | None = None
    weight_formula: str | None = None  # d is size_mm in mm, mass in kg/m

    @field_validator("component_type")
    @classmethod
    def valid_type(cls, v: str) -> str:
        """Component type must be a known mooring component category."""
        valid = {"chain", "wire_rope", "polyester_rope", "anchor", "connector"}
        if v not in valid:
            raise ValueError(f"component_type must be one of {valid}")
        return v

    @field_validator("size_mm")
    @classmethod
    def size_positive(cls, v: float) -> float:
        """Size must be positive and finite (input-domain check).

        Finiteness: Python Library Reference, math.isfinite:
        https://docs.python.org/3/library/math.html#math.isfinite
        """
        if not isfinite(v) or v <= 0:
            raise ValueError("Size must be positive and finite")
        return v

    @field_validator("mbl_kn")
    @classmethod
    def mbl_positive(cls, v: float) -> float:
        """Minimum breaking load must be positive."""
        # Issue #1305: positivity requires finiteness as well as sign.
        if not isfinite(v) or v <= 0:
            raise ValueError("MBL must be positive and finite")
        return v

    @field_validator("link_type")
    @classmethod
    def valid_link_type(cls, v: str | None) -> str | None:
        """Link type, where given, must be one the class formula covers."""
        valid = {"studless", "stud-link"}
        if v is not None and v not in valid:
            raise ValueError(f"link_type must be one of {valid}")
        return v

    @field_validator("proof_load_kn")
    @classmethod
    def proof_positive(cls, v: float | None) -> float | None:
        """Absent proof load is allowed; a present one is finite and positive."""
        if v is not None and (not isfinite(v) or v <= 0):
            raise ValueError("Proof load must be positive and finite")
        return v

    @model_validator(mode="after")
    def proof_below_break(self) -> "MooringComponentSpec":
        """A proof load at or above the break load cannot be true."""
        if self.proof_load_kn is not None and self.proof_load_kn >= self.mbl_kn:
            raise ValueError("Proof load must be below the break load")
        return self

    @field_validator("weight_kg_per_m")
    @classmethod
    def weight_nonnegative(cls, v: float | None) -> float | None:
        """Absent weight is allowed; present weight must be finite/nonnegative."""
        # Issue #1305 input contract: negative weight and nonfinite values
        # are invalid. Zero is a domain boundary, not a design acceptance limit.
        if v is not None and (not isfinite(v) or v < 0):
            raise ValueError("Weight must be nonnegative and finite")
        return v


def load_mooring_components(csv_path: Path) -> list[MooringComponentSpec]:
    """Load and validate mooring component specs from a CSV file.

    Args:
        csv_path: Path to the mooring_components.csv file.

    Only empty cells are omitted; literal NA-like strings are preserved.
    Invalid present numeric values raise a Pydantic validation error.

    Returns:
        List of validated MooringComponentSpec instances.
    """
    # Issue #1305: only empty cells denote absence, not tokens such as NA.
    # Object dtype preserves text identifiers; Pydantic parses numeric fields.
    df = pd.read_csv(csv_path, keep_default_na=False, dtype=object)
    return [
        MooringComponentSpec(**{k.lower(): v for k, v in row.items() if v != ""})
        for _, row in df.iterrows()
    ]
