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
| `reservoir_temperature_f` | float | °F | Supplied reservoir temperature; finite subzero values are allowed. Omitted or unavailable measurements are `None`. |
| `recoverable_reserves_mmboe` | float | MMboe | Recoverable reserves. |
| `fluid_type` | enum | — | `oil`, `gas`, `condensate`, `gas_condensate`. |
| `api_gravity` | float | °API | 0–100. |
| `gor_scf_stb` | float | scf/stb | Gas-oil ratio. |
| `viscosity_cp` | float | cP | Live-oil viscosity. |
| `wax_appearance_temp_c` | float | °C | WAT — flow-assurance driver. |
| `sour` | bool | — | H2S/CO2 present. |
| `hpht` | bool | — | High pressure / high temperature. |
| `reservoir_distribution` | enum | — | `compact_stacked`, `distributed` — drives dry-vs-wet tree. |

### Optional geological context

Both context strings must contain at least one character outside Python's
`str.isspace()` set, including the U+001C to U+001F separators. The model and JSON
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
joined paleo wells, including nonproducing wells. This is field-level context,
not proof of the producing reservoir's age or formation. Source enrichment,
measurement backfill and catalog integration remain separate work under #761.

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

Finite-only inputs prevent NaN and infinity from representing measurements.
The nonnegative depth and absolute-pressure bounds constrain this proposed
offshore input convention; zero is accepted as its boundary, not as a missing
value or an engineering screening threshold. Subzero Fahrenheit temperatures
remain valid because that scale's zero is not a physical lower bound.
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
| `tree_type` | enum | — | `dry` (TLP/Spar) or `wet` (subsea). |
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

   Returning violations (not raising) lets the Phase-2 LLM concept-completion gate
   (#577) inspect and repair before re-checking.
