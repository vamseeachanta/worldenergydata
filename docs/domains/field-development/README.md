# Field Development Playbook

An **evolving playbook** for offshore field development: take a set of field
parameters and produce a ranked concept shortlist plus schematics. Epic
[#567](https://github.com/vamseeachanta/worldenergydata/issues/567).

> **Offshore-first.** The methodology and engine target offshore fields
> (host/tieback concept selection, subsea architecture). Onshore comes later.

## Design spine

**The LLM reasons and specifies; deterministic code lays out and draws.** A
subsea field schematic is a *graph-drawing problem*, not a generative-geometry
problem. The pipeline is:

```
field parameters → FieldConcept (frozen schema)
   → recommendation engine        → ranked, scored concept shortlist
   → concept_to_graph (GraphSpec)  → layout-free node/edge IR
   → renderers                     → block diagram (logical) + plan-view (to-scale)
```

The only place an LLM enters (Phase 2, #577) is loose-brief → concept JSON, and
its output is re-validated against the schema + engineering sanity gate before
anything renders.

## Code

`src/worldenergydata/field_development/` — see the module docstrings.

| Capability | Module | Issue |
|---|---|---|
| Concept contract + validation | `models.py`, `sanity.py`, `schema/` | #568 |
| Recommendation engine | `recommendation.py` | #570 |
| Concept → graph spec | `graph.py` | #571 |
| Plan-view layout renderer | `layout.py` | #573 |
| Block-diagram renderer | `block.py` | #572 |

Field reference: [`field_development/data_dictionary.md`](../../../src/worldenergydata/field_development/data_dictionary.md).

## Reference briefing

[`concept-selection-and-ai-cad-briefing.md`](concept-selection-and-ai-cad-briefing.md)
— the methodology + AI/CAD state-of-the-art that seeds the engine: FEL/stage-gate
workflow, host-concept depth envelopes, subsea building blocks, tieback economics
& flow assurance, parameters→concept heuristics, and the deterministic
diagram-as-code pipeline. ~70 sourced references + an uncertainty-flags section.

> Thresholds, depth bands, and scoring weights in the engine are **config, not
> magic numbers**, and trace back to this briefing's §A3–A6.

## Data sources

- BSEE asset data (`data/modules/bsee/`), vessel fleet (`vessel_fleet/`), subsea
  hardware catalogs (`subsea/`), public FDP costs (`cost/`).
- **World field list of 2014** (`data/modules/offshore_assets/curated/world_fields_2014.csv`)
  covers 2,149 fields in 82 countries with 1,715 usable water depths.
  Fluid, discovery year and first production year are withheld: reviews
  found oil fields labelled gas and production dates in both year columns.
  AceEngineer compiled the 7 August 2014 snapshot from public web pages.
  Each row cites its historical subseaiq.com address. See
  [the notes](../../../data/modules/offshore_assets/curated/WORLD_FIELDS_2014.md)
  for its origin, the check against public lists and the depth check against
  Sodir and BOEM. The Gulf crosswalk selects 318 rows by explicit flag
  or US Gulf block area. A block key such as `GC254` gives a candidate match.

### Loading the field catalog

`subseaiq.load_subseaiq_fields()` reads the public 2014 table with no setting.
It returns `None` for missing or quarantined depths. The installed wheel
includes the field list and depth check. Production facilities remain withheld.
To add concepts and operators, pass `enrich_facilities=True` and a separate
`facilities_csv`, or configure a private catalog with a companion file.
To read a private catalog instead, set
`WORLDENERGYDATA_OFFSHORE_ASSETS_DIR=/path/to/private/offshore_assets`
or set its parent with `WORLDENERGYDATA_PRIVATE_DATA_DIR=/path/to/private`.
The first setting takes precedence. The selected folder must contain a real
`curated/fields.csv`.

## Roadmap

See epic #567. Phase 1 (deterministic spine): #568, #570, #571, #572, #573, #574,
#575, #569 done. Phase 2 (flagged): #577 LLM concept-completion, #578 DEXPI
interop, #579 layout optimization, #580 equipment-3D.

### SubseaIQ ↔ BSEE crosswalk (#569)

The crosswalk uses the **BOEM block**. SubseaIQ `BLOCK`
("Green Canyon 254") parses to `(GC, 254)` → BSEE OGOR-A field code `GC254`.
`subseaiq.build_bsee_crosswalk` runs on the public 2014 table by default
(US Gulf rows). The historical crosswalk file and its measured match rates stay
withheld.

## Continual improvement

Verify candidate field identities against regulator lease histories as coverage grows.
