"""Load cited reservoir samples independently of the authored FDP concepts.

One concept represents one observation in a BSEE field, never a whole project
average. See the FieldConcept data dictionary for selection and source units.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from worldenergydata.bsee.paleowells.concept_context import enrich_concept_context
from worldenergydata.bsee.paleowells.field_era import (
    LOWER_TERTIARY_ERAS,
    dominant_field_eras,
)
from worldenergydata.bsee.pipeline.adapters.units import feet_to_metres
from worldenergydata.common.data_resolver import _get_project_root
from worldenergydata.common.fields_registry import load_fields
from worldenergydata.field_development.models import FieldConcept, FluidType

_SNAPSHOT = Path("config/analysis/lower_tertiary/reservoirs.yml")
_Api = Annotated[str, Field(pattern=r"^[0-9]{12}$")]
_FLUID = {"O": FluidType.OIL, "G": FluidType.GAS}


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Sand(_Record):
    SN_FORMSAND: PositiveInt
    SAND: str
    SD_TYPE: Literal["O", "G"]
    TI: int
    API: int
    # Retain the published numbers without assuming a vertical or pressure reference.
    SS: int
    PI: int


class _Interval(_Record):
    SN_HC_BEARING_INTVL: str
    INTERVAL_NAME: str
    HYDROCARBON_TYPE_CD: Literal["O", "G"]


class _Survey(_Record):
    BHTST_DATE: date
    BHTST_TVD: PositiveInt
    BHTST_PRESSURE: PositiveInt
    BHTST_TEMP: int
    RKB_ELEVATION: PositiveInt
    PERF_TOP_TVD: PositiveInt
    PERF_BOTM_TVD: PositiveInt
    waiver_noted: bool


class _Sample(_Record):
    field_code: str = Field(pattern=r"^[A-Z]{2}[0-9]{3}$")
    component: str | None = None
    lease: str
    api_well_number: _Api
    atlas: _Sand | None = None
    interval: _Interval | None = None
    survey: _Survey | None = None
    paleo_well_eras: dict[_Api, str]


def _field_eras(samples: list[_Sample]) -> dict[str, str]:
    votes, codes = {}, {}
    for sample in samples:
        for api, era in sample.paleo_well_eras.items():
            if api in codes or era not in LOWER_TERTIARY_ERAS:
                raise ValueError(f"Duplicate or invalid Lower Tertiary vote for {api}")
            votes[api] = era
            codes[api] = sample.field_code
    # Match the ascending API order from GeologicalEraClassifier.get_well_eras.
    return dominant_field_eras(dict(sorted(votes.items())), codes)


def _concept(
    sample: _Sample, name: str, source: str, eras: dict[str, str]
) -> FieldConcept:
    code = sample.field_code
    notes = [
        f"BSEE {source}, {code}, well {sample.api_well_number}.",
        "Selected sample only.",
    ]
    depth = pressure = temperature = gravity = None
    sand, interval = sample.atlas, sample.interval
    if sand and not interval:
        fluid = _FLUID[sand.SD_TYPE]
        gravity = sand.API
        temperature = sand.TI
        notes.append(f"Published fluid and gravity from Atlas sand {sand.SN_FORMSAND}.")
    elif interval and not sand:
        fluid = _FLUID[interval.HYDROCARBON_TYPE_CD]
        notes.append(
            f"Published fluid from EOR interval {interval.SN_HC_BEARING_INTVL}."
            " API gravity unknown without a matched sand."
        )
    else:
        raise ValueError(f"{code} requires one sand or hydrocarbon interval")

    survey = sample.survey
    if survey:
        if not survey.PERF_TOP_TVD <= survey.BHTST_TVD <= survey.PERF_BOTM_TVD:
            raise ValueError(f"{code} survey outside the perforated interval")
        if survey.BHTST_TEMP == 999:
            raise ValueError(f"{code} survey temperature placeholder")
        depth = feet_to_metres(survey.BHTST_TVD - survey.RKB_ELEVATION)
        pressure = survey.BHTST_PRESSURE
        temperature = survey.BHTST_TEMP
        notes.append(
            f"Published survey pressure and temperature on {survey.BHTST_DATE}."
        )
        if survey.waiver_noted:
            notes.append("Survey waiver noted.")
        notes.append("TVDSS inferred from survey TVD less rig elevation.")
    else:
        notes.append("Depth and pressure unknown without a qualified survey.")
        notes.append(
            "Published initial sand temperature."
            if sand
            else "Temperature unknown without a matched sand."
        )

    notes.append(
        "Era and play inferred from Lower Tertiary picks, including nonproducers."
        if code in eras
        else "Era and play unknown without matched picks."
    )
    concept = FieldConcept(
        name=name,
        fluid_type=fluid,
        api_gravity=gravity,
        reservoir_depth_tvd_m=depth,
        reservoir_pressure_psi=pressure,
        reservoir_temperature_f=temperature,
        data_source=" ".join(notes),
    )
    return enrich_concept_context(
        concept, field_code=code, field_era_map=eras, source_reference=source
    )[0]


def load_reservoir_concepts(
    path: Path | None = None,
) -> dict[str, dict[str, FieldConcept]]:
    """Index the offline snapshot by canonical project id then BSEE field code."""
    reference = path.name if path else _SNAPSHOT.as_posix()
    path = path or _get_project_root() / _SNAPSHOT
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data.get("retrieved_utc"), date):
        raise ValueError("Missing snapshot retrieval date")
    source = f"{reference} (retrieved {data['retrieved_utc']})"
    samples = [_Sample.model_validate(row) for row in data["samples"]]
    eras = _field_eras(samples)
    registry = load_fields()
    projects: dict[str, dict[str, FieldConcept]] = {}
    seen = set()
    for sample in samples:
        project_id = registry.by_lease(sample.lease)
        if project_id is None:
            raise ValueError(f"Unregistered lease {sample.lease}")
        project = registry.by_id(project_id)
        name = sample.component or project.display_name
        if registry.resolve(name) != project_id or sample.field_code in seen:
            raise ValueError(f"Conflicting field identity for {sample.field_code}")
        seen.add(sample.field_code)
        projects.setdefault(project_id, {})[sample.field_code] = _concept(
            sample, name, source, eras
        )
    return projects
