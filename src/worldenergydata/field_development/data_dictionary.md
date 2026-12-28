# `field_concept` Data Dictionary

The contract for the offshore field-development playbook (epic #567, issue #568).
The Pydantic model in `models.py` is the **source of truth**;
`schema/field_concept.schema.json` is generated from it (see `export_schema.py`)
and kept in sync by a unit test.

`name` is the only required field. Every other field is optional: a concept is
built up incrementally as the playbook reasons about it. Enums serialize to the
lower_snake_case string `value`s shown below.

## Identity
| Field | Type | Units | Notes |
|---|---|---|---|
| `schema_version` | str | — | Semver of this contract (currently `1.0.0`). |
| `name` | str | — | **Required.** Field/project name. |
| `operator` | str | — | Operating company. |
| `region` | str | — | Basin / geographic area. |

## Reservoir / fluid
| Field | Type | Units | Notes |
|---|---|---|---|
| `geological_era` | str | — | Optional field-level geological era; nonblank when supplied. Not a producing-reservoir formation. |
| `play_group` | str | — | Optional broad geological play grouping; nonblank when supplied. Not a formation-specific conclusion. |
| `reservoir_depth_tvd_m` | float | m TVDSS | Supplied reservoir true vertical depth below mean sea level, positive downward, not water depth; finite and nonnegative. Omitted, unavailable or unknown-datum measurements are `None`. |
| `reservoir_pressure_psi` | float | psi absolute (psia) | Supplied reservoir absolute pressure, not gauge pressure or a pressure gradient; finite and nonnegative. Omitted, unavailable or unknown-reference measurements are `None`. |
| `reservoir_temperature_f` | float | °F | Finite reservoir temperature at or above −459.67 °F. Omitted or unavailable measurements are `None`. |
| `recoverable_reserves_mmboe` | float | MMboe | Recoverable reserves. |
| `fluid_type` | enum | — | `oil`, `gas`, `condensate`, `gas_condensate`. |
| `api_gravity` | float | °API | 0–100. |
| `gor_scf_stb` | float | scf/stb | Gas-oil ratio. |
| `viscosity_cp` | float | cP | Live-oil viscosity. |
| `wax_appearance_temp_c` | float | °C | Wax appearance temperature at or above −273.15 °C. |
| `sour` | bool | — | H2S/CO2 present. |
| `hpht` | bool | — | High pressure / high temperature. |
| `reservoir_distribution` | enum | — | `compact_stacked`, `distributed` — drives dry-vs-wet tree. |

### Optional geological context

Both context strings must contain at least one character outside Python's
`str.isspace()` set, including the U+001C–U+001F separators. The model and JSON
Schema use the same explicit pattern; padded nonblank strings are retained.

`schema_version` remains `1.0.0`, which has gained the two optional properties
`geological_era` and `play_group`. Full dumps include both keys, null when unset.
Validators built from the earlier schema reject these new full dumps because
unknown properties are forbidden. Consumers should update their schema before
accepting full dumps; accepting older inputs does not guarantee compatibility
with older validators.

The BSEE `paleowells.concept_context.enrich_concept_context` adapter accepts a
validated concept, an explicit field code, a caller-provided field-era map and
a nonblank source-reference string. It performs an exact code lookup without
file discovery, downloads or pickle loading. Missing, null or `Unknown` eras
leave context unchanged and return no receipt. Malformed matched eras or
metadata raise errors. Known eras populate `geological_era`; the existing
`is_lower_tertiary` grouping supplies `Lower Tertiary` for Paleocene, Eocene and
Oligocene. Other eras imply no alternative named play and preserve supplied
play context. Conflicting non-null values raise rather than overwrite.

For example, a supplied `play_group="Lower Tertiary"` is retained when the
mapped era is `Miocene`, although Miocene is outside that grouping. The receipt
states that era/play consistency is not verified. Field-level context can
include nonproducing wells and does not establish the producing reservoir's
age, so this pair is retained without raising a conflict or reclassifying the
supplied play. Callers should assess whether the pair is appropriate for use.

The returned concept is revalidated and separate from the input. Existing
measurements, fluid properties, `hpht` and `data_source` are preserved. A separate
receipt records the field code, source reference, matched era, exact-code
mapping method, optional caller-supplied derivation and geological limitation;
it does not verify the raw source. It also records the resulting `play_group`
and the applied `play_group_rule`:

| Rule | Meaning |
|---|---|
| `lower_tertiary_era` | Paleocene, Eocene or Oligocene sets or confirms `Lower Tertiary`; another supplied play raises a conflict. |
| `retained_supplied_play` | An era outside that grouping retains the supplied play without a consistency check. |
| `no_play_supplied` | An era outside that grouping and no supplied play leave `play_group` null. |

Only `retained_supplied_play` receipts carry the warning that era/play
consistency is not verified. No pair warning is added when the play was checked
against the Lower Tertiary grouping or when no play exists.

When supplied by `build_field_era_map`, the map describes the dominant era of
joined paleo wells, including nonproducing wells. A producing reservoir can
have a different age.

### Public Lower Tertiary samples

```python
from worldenergydata.lower_tertiary.reservoir_concepts import load_reservoir_concepts

projects = load_reservoir_concepts()
big_foot = projects["big_foot"]["WR029"]
jack, st_malo = projects["jack_st_malo"]["WR759"], projects["jack_st_malo"]["WR678"]
```

Each concept describes **one sample**. Read `data_source` with its values.
The [snapshot](../../../config/analysis/lower_tertiary/reservoirs.yml)
records the source addresses, definitions, retrieval date, licence, archive
digests and row identifiers. The loader needs no network or BSEE binaries.
It leaves the portfolio design assumptions and poster HPHT classifications
unchanged.

**Published inputs.** Match the well API number in `mv_api_list_all` to
`BOTM_FLD_NAME_CD` and `BOTM_LEASE_NUMBER`. The lease resolves the project
in `config/fields.yml`. Keep both field codes for paired projects.

* **Fluid and gravity.** Match the selected completion by field, lease and
  well in the 2024 Atlas `2024xref_oper-comp` sheet. Join its `SAND_NAME`
  to `2024sands.SAND` within that field. `SN_FORMSAND` identifies the row.
  `SD_TYPE` O means oil, `API` is sand-weighted oil gravity in °API and
  `TI` is sand-weighted initial temperature in °F. The cross-reference
  can name just one sand for a commingled completion.
* **Survey readings.** BOEM-0140 items 9, 18 and 19 give the temperature
  at maximum survey depth (°F), TVD from the kelly bushing (ft) and
  pressure at the survey stop (psia). Use `mv_bhpsurvey_all.BHTST_PRESSURE`.
  Shut-in tubing pressure is a separate measurement. Both retained surveys
  carry a waiver remark. The public rows do not establish whether all
  readings were measured directly.
* **Interval only.** For Kaskida, North Platte and Tiber, the 2024 Atlas
  has no matched sand. The cited `mv_hcbearing_intervals` row joins to
  `mv_eor_mainquery` by `SN_EOR_FK = SN_EOR`. The EOR hydrocarbon code O
  identifies oil. Temperature and gravity remain unknown.

**Selection and inference.** Use the identified well and sand as an example,
without averaging across sands. Prefer a dated survey at its deepest reported
TVD when the well, completion and lease agree and that TVD falls within an
EOR perforation interval. The interval is a screening check. Convert the
survey depth using `(BHTST_TVD - RKB_ELEVATION) × 0.3048`. The borehole
header gives the rig elevation above mean sea level in feet. The resulting
depth and paired pressure describe that survey stop. Use its temperature
instead of the initial sand average.

**Unknown references.** Without a qualified survey, depth and pressure stay
null. Atlas `SS` (ft subsea) and `PI` (initial psi) remain in the snapshot
for audit because the Atlas omits the named datum and pressure basis.
In particular, the Jack and St. Malo survey depths do not reach the reported
perforation intervals. The Chinook survey has inconsistent depth ordering.

**Inferred context.** Remove duplicate records from `gepaldmp_Paleo.txt`.
Use API columns 2–13 and age columns 33–132 (one-based). As in the Lower
Tertiary picks file, retain ages matching `LOWER_TERTIARY_ERAS`. Apply
`GeologicalEraClassifier.get_well_eras` and group the resulting well votes
by bottom-hole field code. The loader shares `dominant_field_eras` with
`build_field_era_map`, then applies `enrich_concept_context`. Cascade's
Eocene and Oligocene votes tie. The first vote in ascending API order
selects Eocene. Missing votes leave both context fields unknown. This
grouping describes the selected picks only.

### Proposed reservoir input conventions

Issue #761 requests structured measurements but does not specify a depth unit,
datum, pressure reference or numeric validation bounds. The conventions here
are proposals for maintainer agreement, not requirements established by that
issue; no supporting maintainer decision was found in its body or comments.

Metres below mean sea level (TVDSS), positive downward, provide a common depth
reference independent of rig elevation. Absolute pressure in psi (psia) avoids
an unstated atmospheric offset. Fahrenheit follows the requested temperature
unit. Suppliers must normalize other units, depth datums and gauge pressures
using known source references before supplying values; the model neither
converts values nor verifies those references. Leave a measurement `None` when
its required reference is unknown, and retain source details in `data_source`.

Quantities accept finite real numbers or numeric text. Counts and years must
be integral. Use `None` for an unknown quantity. Booleans, masked entries,
dates, durations and complex values cannot stand in for measurements.
The nonnegative depth and absolute-pressure bounds constrain this proposed
offshore input convention; zero is accepted as its boundary, not as a missing
value or an engineering screening threshold. The lower temperature bound is
[absolute zero](https://www.nist.gov/si-redefinition/kelvin-introduction)
in each scale (−273.15 × 9/5 + 32 = −459.67 °F).
These measurements are not inferred from `hpht` and do not set or change that
flag. No pressure or temperature screening threshold is applied.

## Production
| Field | Type | Units | Notes |
|---|---|---|---|
| `flowline_liquid_rate_bpd` | float | bbl/day at operating conditions | Per individual flowline, finite and nonnegative. Erosion requires oil with explicit zero GOR; no field boe/day conversion or inferred flow split. |
| `plateau_rate_boed` | float | boe/d | Field plateau production rate. |
| `per_well_rate_boed` | float | boe/d | Per-well rate. |
| `num_wells` | int | count | Producer/injector well count. |
| `num_trees` | int | count | Trees (= `num_wells` for wet-tree concepts). |
| `num_manifolds` | int | count | Subsea manifolds. |
| `water_injection` | bool | — | Water injection planned. |
| `gas_injection` | bool | — | Gas injection / reinjection planned. |
| `field_life_years` | float | years | Expected producing life. |

## Location / physical
| Field | Type | Units | Notes |
|---|---|---|---|
| `water_depth_m` | float | m | Dominant concept gate (briefing §A2). |
| `distance_to_host_km` | float | km | To nearest existing host (tieback pivot). |
| `host_spare_capacity` | bool | — | Host has spare processing/slot capacity. |
| `distance_to_shore_km` | float | km | For subsea-to-shore / export. |
| `seabed_terrain` | str | — | Free text (e.g. flat, rugose, slope). |

## Concept / architecture (recommended or selected)
| Field | Type | Units | Notes |
|---|---|---|---|
| `concept_type` | enum | — | `fixed_jacket`, `compliant_tower`, `tlp`, `spar`, `semisub_fps`, `fpso`, `flng`, `subsea_tieback`, `subsea_to_shore`, `nui`. |
| `tree_type` | enum | — | `dry` (surface) or `wet` (subsea). TLPs, spars and semisubmersibles (`semisub_fps`) can use either. |
| `tieback_distance_km` | float | km | Required > 0 for `subsea_tieback`. |
| `topology` | enum | — | `satellite`, `cluster`, `daisy_chain`, `pigging_loop`. |
| `flowline_diameter_in` | float | in | Nominal flowline diameter. |
| `flowline_material` | enum | — | `rigid`, `flexible`, `pipe_in_pipe`. |
| `riser_type` | enum | — | `scr`, `slwr`, `flexible`, `hybrid_tower`, `ttr`. |

## Environment / regulatory
| Field | Type | Units | Notes |
|---|---|---|---|
| `metocean_regime` | enum | — | `benign`, `harsh_persistent`, `hurricane_cyclone`. |

## Commercial
| Field | Type | Units | Notes |
|---|---|---|---|
| `oil_price_usd_bbl` | float | $/bbl | Price-deck assumption. |
| `gas_price_usd_mmbtu` | float | $/MMBtu | Price-deck assumption. |
| `discount_rate` | float | fraction | e.g. `0.10`; must be in `[0, 1)`. |

## Timeline
| Field | Type | Units | Notes |
|---|---|---|---|
| `year_concept` | int | year | Concept-select year. |
| `year_feed` | int | year | FEED start year. |
| `year_fid` | int | year | Final investment decision. |
| `year_first_oil` | int | year | First oil/gas. |

## Provenance
| Field | Type | Units | Notes |
|---|---|---|---|
| `data_source` | str | — | Source attribution (per repo data rules), e.g. `"SubseaIQ (og-website-db, ~2014)"` or `"BSEE OGOR-A"`. |

## Validation layers
1. **Per-field (Pydantic, raises at construction):** required `name`, non-negative
   magnitudes/counts, `api_gravity` ∈ (0,100), `discount_rate` ∈ [0,1),
   unknown fields forbidden.
2. **Cross-field sanity gate (`sanity.py`, returns `SanityViolation` list):**
   - `wet_tree_well_tree_mismatch` — wet-tree concept with `num_trees != num_wells`.
   - `tieback_missing_distance` — `subsea_tieback` without positive `tieback_distance_km`.
   - `depth_outside_host_envelope` — `water_depth_m` outside the concept's band
     (`HOST_DEPTH_ENVELOPES_M`, briefing §A3).
   - `tree_type_concept_conflict` — `tree_type` disagrees with a concept that fixes it.

   Wet-tree examples include the [Allegheny TLP, §4.1.1 and Figure 23](https://www.bsee.gov/sites/bsee.gov/files/reports/hurricanes/471aa.pdf#page=39)
   and the [Perdido spar, p. 42](https://www.boem.gov/sites/default/files/boem-newsroom/Library/Publications/2009/2009-016.pdf#page=56).
   The [DNV GL feasibility study in Offshore](https://www.offshore-mag.com/field-development/article/16758443/feasibility-study-assesses-two-dry-tree-options-for-the-gulf-of-mexico)
   evaluated two dry-tree semisubmersible designs at 8,000 ft (8,000 × 0.3048 = 2,438.4 m).
   The host depth bands and the wet-tree requirement for `fpso`, `subsea_tieback`
   and `subsea_to_shore` are screening assumptions. A wet-tree concept requires
   one tree per well when both counts are supplied.

   Returning violations (not raising) lets the Phase-2 LLM concept-completion gate
   (#577) inspect and repair before re-checking.
