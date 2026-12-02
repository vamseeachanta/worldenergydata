# Field architecture in 3D from public BSEE data

One self-contained three.js page per field. It places the host facilities, every
borehole path, the pipeline routes and a seabed in one metric frame, so an
article can show a field layout from public records and link to it.

- Module: `packages/worldenergydata-bsee/src/worldenergydata/bsee/visualization/field_scene_3d.py`
- Template: `.../visualization/templates/field_scene_3d.html` (three.js 0.160.0 from jsDelivr, pinned)
- Builder: `scripts/bsee/build_field_scene_3d.py`
- Field configs: `config/field_scene_3d/*.json`
- Built pages: `site_assets/*_field_architecture_3d.html`
- Tests: `tests/unit/bsee/visualization/test_field_scene_3d.py`

## Pages built so far

| Field (BSEE code) | Page | Hosts | Boreholes drawn | From survey stations | Estimated | Not drawn | Pipeline runs |
|---|---|---|---|---|---|---|---|
| Mars-Ursa (MC807) | `site_assets/mars_ursa_field_architecture_3d.html` | 3 | 271 | 262 | 9 | 17 | 120 |
| Phoenix, the former Typhoon field (GC236) | `site_assets/phoenix_typhoon_field_architecture_3d.html` | 1 | 32 | 32 | 0 | 0 | 77 |
| Shenandoah (WR051) | `site_assets/shenandoah_field_architecture_3d.html` | 1 | 22 | 22 | 0 | 1 | 16 |

These counts are read from the scene data of the pages, built on 2 December
2026 from the public files retrieved that day. Selection uses the bottom-hole
blocks. Each sidetrack and bypass counts as a borehole.

Once merged, the GitHub Pages build publishes each page under
`https://vamseeachanta.github.io/worldenergydata/assets/<file name>`. The file
in the repository can also be linked directly.

## What is real and what is estimated

| Item | Public source | Fidelity |
|---|---|---|
| Well paths | BSEE directional survey points (`dsptsdelimit`) | Real survey stations: measured depth, inclination, direction, true vertical depth and a longitude and latitude for every station. A minimum-curvature recomputation from inclination and direction is run as a check; for Mars-Ursa it differs from the published positions by a median of 29 m and at most 104 m at the worst station of a well, which is consistent with a small north-reference rotation. |
| Estimated well paths | BSEE boreholes and parent survey stations | Dashed. Original bores use a build-and-hold estimate to the published bottom-hole location and subsea TVD. An estimated branch joins its published kickoff on an identifiable parent survey to its bottom-hole location. Missing endpoints or unresolved tie points cause omission. |
| Host facility | BSEE Platform Structures | Position, structure type code, water depth, install and removal dates as recorded. The marker is a symbol, not the hull. |
| Pipelines | BSEE pipeline location points, pipeline masters, BOEM pipeline layer attributes | Real plan routes, vertex by vertex, with product, size, status, origin and destination. No depth is published, so routes are draped on the seabed surface. |
| Seabed | Water depths in the borehole and structure records | Inverse-distance interpolation of point depths. Not a bathymetry survey. |
| Subsea components | Origin and destination names in the BSEE pipeline masters | PLET, PLEM, manifold, subsea well (tree), umbilical termination, sled and subsea tie-in, each placed at the end of the in-place segment that names it. The type is a reading of the operator's free text. See the next section. |
| Pipeline products and endpoints | BSEE pipeline masters | The hover text gives the product and the recorded origin and destination. CBLC denotes a communications cable. An oil or gas product code alone leaves the route function unknown. |
| Jumpers | No explicit jumper designation in the inputs | Route length alone does not establish a jumper. |
| Risers | Not recorded | Not shown. A riser is the unrecorded last part of a flowline at the host. |
| Dry or subsea tree per well | Not in these tables | Not stated per well. A subsea well marker shows only that a pipeline record names a well at that point. |

Coordinates are used as published (NAD 27) and projected to a local east-north
frame about the first host. Survey elevations use the recorded rig-floor
elevation. Borehole subsea TVD comes directly from `WELL_TD_SS`. Terminal
survey depths and borehole totals carry separate labels. The distance from a
wellhead to a present host describes proximity. It does not establish a
platform connection.

## Subsea components and explainer links

Each page marks the subsea components that the pipeline records name, with a
one-line plain description in the hover text and in the legend.

| Component markers | Mars-Ursa | Phoenix | Shenandoah |
|---|---|---|---|
| PLET (pipeline end termination) | 11 | 13 | 8 |
| PLEM (pipeline end manifold) | 2 | 2 | 0 |
| Manifold | 19 | 5 | 2 |
| Subsea well (tree) | 17 | 7 | 0 |
| Umbilical termination | 12 | 16 | 1 |
| Pipeline sled | 12 | 0 | 0 |
| Subsea tie-in | 1 | 1 | 0 |

One marker per name. Names in the same 30 m cell are no longer merged into
one marker (68400c6b).

A check on the placement: the subsea well markers, which come from pipeline
route ends, sit a median of 3 m and at most 18 m from the nearest drawn
wellhead, for the 17 Mars-Ursa and 7 Phoenix markers.

Add `?component=<type>` to a page address to label every marker of one type
and put its description under the title, for example
`mars_ursa_field_architecture_3d.html?component=plet`. The types are `plet`,
`plem`, `manifold`, `subsea_well`, `umbilical_termination`, `sled` and
`tie_in`. One page can so feed a short explainer per component.

What cannot be shown from public data: a component that no pipeline segment
ends on, the true size and shape of any component, jumpers as named items,
risers, and the tree type of a platform well.

## Build a page

Download and extract the public files, one folder per archive:

| Folder under `--raw-dir` | Archive |
|---|---|
| `Borehole/` | https://www.data.bsee.gov/Well/Files/BoreholeRawData.zip |
| `dsptsdelimit/` | https://www.data.bsee.gov/Well/Files/dsptsdelimit.ZIP |
| `PlatStrucRawData/` | https://www.data.bsee.gov/Platform/Files/PlatStrucRawData.zip |
| `DeepQualRawData/` | https://www.data.bsee.gov/Other/Files/DeepQualRawData.zip |
| `PipeLocRawData/` | https://www.data.bsee.gov/Pipeline/Files/PipeLocRawData.zip |
| `pplmastdelimit/` | https://www.data.bsee.gov/Pipeline/Files/pplmastdelimit.zip |
| `ppl_arcs/` | https://www.data.boem.gov/Mapping/Files/ppl_arcs.zip |

The files total about 1.8 GB extracted, so keep them outside the repository.

```bash
PYTHONPATH=src uv run python scripts/bsee/build_field_scene_3d.py \
    --config config/field_scene_3d/mars-ursa.json \
    --raw-dir <raw-dir> \
    --dl-dir <download-dir> \
    --retrieved-utc 2026-12-01T03:51:00Z
```

`--dl-dir` is optional. With it, the SHA-256 of each archive is shown in the
sources panel. A build takes about half a minute and needs only the standard
library.

## Add a field

Add `config/field_scene_3d/<slug>.json`:

```json
{
  "slug": "mars-ursa",
  "title": "Mars-Ursa field architecture in 3D",
  "bsee_field_code": "MC807",
  "extra_blocks": [],
  "output": "site_assets/mars_ursa_field_architecture_3d.html"
}
```

- `bsee_field_code` selects the field's blocks from the BSEE deepwater field
  lease list. Wells are chosen by bottom-hole block; structures by block or
  field code.
- `extra_blocks` extends the geographic selection beyond the lease list, for
  example `[["WR", "52"]]`. The host label uses the BSEE structure name and type.

Then add the file name to `viz_names` in `scripts/build_pages.py` so the site
build publishes it.

## Readiness for articles

What an article can show today:

- The three pages above, as a link or an embedded frame.
- A statement of fidelity with counts: which wells are survey stations and
  which are estimates.
- The recorded pipeline routes, endpoints, products and status.
- Subsea components by type, one at a time through the `?component=` link.

What each megaproject field still needs:

| Field | Needs before it carries an article figure |
|---|---|
| Mars-Ursa | Satellite field names on the well groups (Deimos, West Boreas, Princess, Kaikias) from a sourced block-to-field table; a real bathymetry surface. |
| Phoenix (former Typhoon) | A dated view. The BSEE Platform Structures record for GC 237 lists `A (Typhoon TLP)`, code MTLP, installed 2001-07-10 and removed 2006-06-29, and `B (Helix)`, code MOPU, installed 2009-06-11. The page draws only the structure in place, so it needs a time switch or two pages. Which wells each host served is not in these tables. |
| Shenandoah | The newest boreholes fall inside the confidentiality period and appear as they are released. A check of the block list against the development plan. |
| All | Component labels checked against one operator drawing per field; tree type per well from the subsea borehole list; the BOEM deepwater bathymetry grid in place of interpolated depths; lease block outlines; a still image export for PDF articles. |

## Limits

- The public tables carry no riser, jumper, manifold or umbilical termination
  geometry.
- The pipeline status and product codes are shown with a plain label where
  one is known and as the raw code otherwise.
- Structure type labels come from
  `worldenergydata.bsee.data.models.structure_types`, which lists the ten
  codes present in the live Platform Structures file.
