# Field architecture in 3D from public BSEE data

One self-contained three.js page per field. It places the host facilities, every
borehole path, the pipeline routes and a seabed in one metric frame, so an
article can show the true layout of a field and link to it.

- Module: `packages/worldenergydata-bsee/src/worldenergydata/bsee/visualization/field_scene_3d.py`
- Template: `.../visualization/templates/field_scene_3d.html` (three.js 0.160.0 from jsDelivr, pinned)
- Builder: `scripts/bsee/build_field_scene_3d.py`
- Field configs: `config/field_scene_3d/*.json`
- Built pages: `site_assets/*_field_architecture_3d.html`
- Tests: `tests/unit/bsee/visualization/test_field_scene_3d.py`

## Pages built so far

| Field (BSEE code) | Page | Hosts | Boreholes drawn | From survey stations | Estimated | Not drawn | Pipeline runs |
|---|---|---|---|---|---|---|---|
| Mars-Ursa (MC807) | `site_assets/mars_ursa_field_architecture_3d.html` | 3 | 276 | 261 | 15 | 12 | 120 |
| Phoenix, the former Typhoon field (GC236) | `site_assets/phoenix_typhoon_field_architecture_3d.html` | 1 | 32 | 32 | 0 | 0 | 77 |
| Shenandoah (WR051) | `site_assets/shenandoah_field_architecture_3d.html` | 1 | 22 | 22 | 0 | 1 | 16 |

Counts are boreholes, so each sidetrack and bypass counts once. "Not drawn"
means the borehole record gives no depth (permitted, cancelled, or still
inside the confidentiality period).

Once merged, the GitHub Pages build publishes each page under
`https://vamseeachanta.github.io/worldenergydata/assets/<file name>`. The file
in the repository can also be linked directly.

## What is real and what is estimated

| Item | Public source | Fidelity |
|---|---|---|
| Well paths | BSEE directional survey points (`dsptsdelimit`) | Real survey stations: measured depth, inclination, direction, true vertical depth and a longitude and latitude for every station. A minimum-curvature recomputation from inclination and direction is run as a check; for Mars-Ursa it differs from the published positions by a median of 29 m and at most 104 m at the worst station of a well, which is consistent with a small north-reference rotation. |
| Wells with no stations | BSEE borehole table | Drawn dashed. Vertical to 300 m below the mudline, a 3 degrees per 30 m build, then a straight hold to the published bottom-hole location. An assumed shape, labelled as an estimate on the page. |
| Host facility | BSEE Platform Structures | Position, structure type code, water depth, install and removal dates as recorded. The marker is a symbol, not the hull. |
| Pipelines | BSEE pipeline location points, pipeline masters, BOEM pipeline layer attributes | Real plan routes, vertex by vertex, with product, size, status, origin and destination. No depth is published, so routes are draped on the seabed surface. |
| Seabed | Water depths in the borehole and structure records | Inverse-distance interpolation of point depths. Not a bathymetry survey. |
| Dry or subsea tree | Not in these tables | Not shown. The page only separates wells that start at a host from wells that start away from one. |
| Jumpers, risers, umbilical terminations, manifolds | Not in the public tables | Not shown. |

Coordinates are used as published (NAD 27) and projected to a local east-north
frame about the first host. Survey depths are corrected by the rig floor
elevation in the borehole record, so depth is below sea level.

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
    --raw-dir /data/field-architecture-3d/raw \
    --dl-dir /data/field-architecture-3d/dl \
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
  "host_labels": {"24199": "Mars TLP"},
  "extra_blocks": [],
  "output": "site_assets/mars_ursa_field_architecture_3d.html"
}
```

- `bsee_field_code` selects the field's blocks from the BSEE deepwater field
  lease list. Wells are chosen by bottom-hole block; structures by block or
  field code.
- `extra_blocks` adds blocks that hold field wells but are missing from the
  lease list, for example `[["WR", "52"]]`.
- `host_labels` maps a BSEE complex id to a display name.

Then add the file name to `viz_names` in `scripts/build_pages.py` so the site
build publishes it.

## Readiness for articles

What an article can show today:

- The three pages above, as a link or an embedded frame.
- A statement of fidelity that is exact: which wells are survey stations and
  which are estimates, with counts.
- The pipeline export routes and in-field flowlines that BSEE records, with
  product and status.

What each megaproject field still needs:

| Field | Needs before it carries an article figure |
|---|---|
| Mars-Ursa | Satellite field names on the well groups (Deimos, West Boreas, Princess, Kaikias) from a sourced block-to-field table; a real bathymetry surface. |
| Phoenix (former Typhoon) | A dated view: the Typhoon mini TLP was removed in 2006 and the wells were later tied to a floating production unit, so the page needs a time switch or two pages. |
| Shenandoah | The newest boreholes fall inside the confidentiality period and appear as they are released. A check of the block list against the development plan. |
| All | Tree type per well from the subsea borehole list; the BOEM deepwater bathymetry grid in place of interpolated depths; lease block outlines; a still image export for PDF articles. |

## Limits

- The public tables carry no riser, jumper, manifold or umbilical termination
  geometry.
- The pipeline status and product codes are shown with a plain label where
  one is known and as the raw code otherwise.
- Structure type labels come from
  `worldenergydata.bsee.data.models.structure_types`, which lists the ten
  codes present in the live Platform Structures file.
