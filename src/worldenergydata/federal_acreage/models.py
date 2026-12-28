"""Validated contracts for one-section quarter-quarter acreage screening."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from numbers import Real
from typing import Literal

import numpy as np
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

# BLM Manual of Surveying Instructions (2009), ch. III, para. 3-32, p. 47:
# quarter-quarter sections are nominally 40 acres.
# https://www.blm.gov/sites/default/files/Manual_Of_Surveying_Instructions_2009.pdf
# The synthetic pilot fixes nominal cells; this is not surveyed acreage.
QUARTER_QUARTER_ACRES = 40.0
QUARTERS = {"NE", "NW", "SE", "SW"}
TITLE_GAP = (
    "Federal land records are not evidence of title. "
    "County recorder / title-chain records were NOT evaluated."
)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SourceRef(Contract):
    source_id: str = Field(min_length=1)
    dataset: str = Field(min_length=1)
    kind: Literal["fixture", "live"]
    url: str | None = None
    retrieved_at: AwareDatetime
    license_note: str = Field(min_length=1)

    @field_validator("retrieved_at", mode="before")
    @classmethod
    def require_timezone(cls, value: object) -> str:
        """Require timestamp text with a clock and an explicit UTC offset."""
        # Exclude epochs (including numeric strings) before AwareDatetime
        # validates the original offset. fromisoformat normalizes +00:60.
        if not isinstance(value, str) or ":" not in value:
            raise ValueError("retrieved_at requires a timestamp with a timezone")
        return value


class SourcedValue(Contract):
    value: float | None
    status: Literal["available", "unavailable", "ambiguous"]
    source_id: str | None
    note: str | None = None

    @model_validator(mode="after")
    def validate_evidence(self) -> SourcedValue:
        if self.status == "available":
            if self.value is None or not self.source_id or self.value < 0:
                raise ValueError(
                    "Available acreage requires a nonnegative value and source"
                )
        elif self.value is not None or self.source_id is not None or not self.note:
            raise ValueError(
                "Unknown acreage requires null value/source and an explanation"
            )
        return self


def valid_aliquots(values: list[str]) -> list[str]:
    if len(values) != len(set(values)):
        raise ValueError("Duplicate aliquots")
    allowed = {f"{a}-{b}" for a in QUARTERS for b in QUARTERS}
    if any(value not in allowed for value in values):
        raise ValueError("Only quarter-quarter aliquots are supported")
    return values


class TractOfInterest(Contract):
    tract_id: str = Field(min_length=1)
    label: str
    state: str = Field(pattern=r"\S")
    principal_meridian: str = Field(pattern=r"\S")
    township: str = Field(pattern=r"\S")
    range: str = Field(pattern=r"\S")
    section: int = Field(strict=True, ge=1, le=36)
    aliquots: list[str] = Field(min_length=1)
    gross_area_acres: float = Field(gt=0)

    @field_validator("aliquots")
    @classmethod
    def validate_aliquots(cls, values: list[str]) -> list[str]:
        return valid_aliquots(values)

    @model_validator(mode="after")
    def validate_gross(self) -> TractOfInterest:
        if self.gross_area_acres != QUARTER_QUARTER_ACRES * len(self.aliquots):
            raise ValueError("Gross area must equal 40 acres per quarter-quarter")
        return self


class RecordArea(Contract):
    value: float = Field(ge=0)
    unit: Literal["acres", "hectares"]

    @field_validator("value", mode="before")
    @classmethod
    def require_measurement(cls, value: object) -> object:
        """Accept finite, nonnegative real scalars, including NumPy numbers."""
        # NumPy durations are registered as integers and can cast to floats.
        if not isinstance(value, (Real, Decimal)) or isinstance(
            value, (bool, np.timedelta64)
        ):
            raise ValueError("Record area requires a real number")
        return value


class FederalLandRecord(Contract):
    record_serial: str = Field(min_length=1)
    record_type: Literal["lease", "parcel"]
    record_status: Literal["active", "expired", "pending", "unknown"]
    effective_date: date | None = None
    expiration_date: date | None = None
    area: RecordArea
    public_lessee: str | None = None
    public_operator: str | None = None
    aliquots: list[str] | None
    source_id: str

    @field_validator("aliquots")
    @classmethod
    def validate_aliquots(cls, values: list[str] | None) -> list[str] | None:
        return None if values is None else valid_aliquots(values)

    @model_validator(mode="after")
    def validate_date_interval(self) -> FederalLandRecord:
        if (
            self.effective_date is not None
            and self.expiration_date is not None
            and self.expiration_date < self.effective_date
        ):
            raise ValueError("Expiration precedes effectiveness")
        return self


class RecordEvidence(FederalLandRecord):
    intersect_acres: SourcedValue
    area_acres: SourcedValue
    retrieved_at: datetime


class AcreageException(Contract):
    kind: Literal[
        "overlap",
        "missing_geometry",
        "non_intersecting",
        "unit_ambiguous",
        "stale_status",
        "lease_status_not_established",
    ]
    record_serials: list[str]
    acres: float | None = None
    detail: str


class AcreageRollup(Contract):
    gross_area_acres: SourcedValue
    federal_record_coverage_acres: SourcedValue
    leased_acres: SourcedValue
    expired_or_nonleased_acres: SourcedValue
    no_record_acres: SourcedValue


class TitleChainGap(Contract):
    status: Literal["not_evaluated"] = "not_evaluated"
    statement: Literal[
        "Federal land records are not evidence of title. "
        "County recorder / title-chain records were NOT evaluated."
    ] = (
        "Federal land records are not evidence of title. "
        "County recorder / title-chain records were NOT evaluated."
    )


class AcreageEvidenceResult(Contract):
    schema_version: Literal["federal-acreage-result-v1"] = "federal-acreage-result-v1"
    screening_status: Literal[
        "evidence_complete", "evidence_partial", "evidence_blocked"
    ]
    screening_reasons: list[str]
    tract: TractOfInterest
    acreage: AcreageRollup
    records: list[RecordEvidence]
    exceptions: list[AcreageException]
    title_chain_gap: TitleChainGap = Field(default_factory=TitleChainGap)
    sources: list[SourceRef]
    data_as_of: datetime
