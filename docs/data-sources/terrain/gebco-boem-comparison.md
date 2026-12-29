# GEBCO 2024 against the BOEM Gulf of Mexico grid

In three 0.25° boxes of the northern Gulf of Mexico deepwater, GEBCO 2024 is
shallower than the BOEM 3D-seismic grid by a median of 5.0 m to 14.8 m. The
RMS difference is 15.6 m to 33.8 m over median depths of 951 m to 2706 m.
The 95th-percentile absolute difference is 1.5 % to 6.1 % of the BOEM depth.
Every paired GEBCO cell is coded Seismic in the GEBCO type-identifier grid,
so these figures describe agreement between two representations of seismic
data, not an independent check. No project
accuracy criterion is applied, so suitability for engineering use is not
established.

## Revision history

| Revision | Date | What changed and why |
| --- | --- | --- |
| Initial | 2026-12-26 | First comparison against a finer survey grid (#934). |
| R1 | 2026-12-26 | GEBCO TID codes counted in the three boxes; independence bullet revised (#934). |
| R2 | 2026-12-26 | GEBCO type-identifier (TID) grid read for the same cells: every paired cell is coded Seismic, so the comparison is not an independent cross-check (#934). |

## Inputs

- Candidate: GEBCO 2024 CF netCDF, ice-surface elevation variant, SHA-256 as
  pinned in `bathymetry_manifest.json`. GEBCO cells are 15 arc-second.
- Reference: BOEM northern Gulf of Mexico deepwater bathymetry grid, west
  half, metre GeoTIFF, SHA-256 as pinned in the same manifest. The ZIP
  archive's Last-Modified date was 2024-09-25 ([source catalog](source-catalog.md)).
  BOEM cells are 40 ft (about 12.2 m) in NAD27 Transverse Mercator.
- Both files were fetched on 2026-12-26 with `fetch_bathymetry` and passed the
  pinned size and digest checks before any read.

## Method

`scripts/field_development/qualify_gebco_against_boem.py` reads each box with
`read_depth_grid`. That reader warps BOEM to EPSG:4326 by nearest cell. The
boxes were fixed in the script before the first run.
`compare_depth_grids` assigns each BOEM cell to the GEBCO cell that contains
its centre and averages the finite depths. A GEBCO cell is paired only when all
of its BOEM cells are finite. Each box has a median of 1,225 BOEM cells per
interior GEBCO cell. The difference is GEBCO minus the BOEM block mean, so a
negative value means GEBCO is shallower.

## Results

| Box | Median BOEM depth (m) | Paired / GEBCO cells | Excluded | Median difference (m) | RMS (m) | P95 abs (m) | Max abs (m) | P95 abs relative | Median BOEM sub-cell std (m) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Lower slope, 93.50–93.25 W, 27.00–27.25 N | 951 | 3422 / 3600 | 178 edge | -9.1 | 29.1 | 62.8 | 140.9 | 6.1 % | 6.1 |
| Sigsbee plain, 92.25–92.00 W, 25.75–26.00 N | 2706 | 2360 / 3600 | 178 edge, 1062 incomplete | -14.8 | 33.8 | 75.0 | 162.2 | 2.8 % | 5.7 |
| Western slope, 94.75–94.50 W, 26.25–26.50 N | 2309 | 3540 / 3600 | 60 edge | -5.0 | 15.6 | 33.2 | 70.0 | 1.5 % | 8.8 |

Table 1. GEBCO 2024 minus BOEM block mean, run 2026-12-26T06:31:10Z. Full
values are in `gebco-boem-comparison-2026-12-26.json`.

"Edge" cells extend past the BOEM clip, which is cut at the box boundary.
"Incomplete" cells hold at least one BOEM cell outside the survey. In the
Sigsbee box those cells carry the float32 fill described below. They are
counted, never filled. The median BOEM sub-cell standard deviation (5.7 m to
8.8 m) is relief inside one GEBCO cell. It is the part of the spread that no
15 arc-second grid can represent.

## GEBCO type identifier in the same cells

`scripts/field_development/summarise_gebco_tid_boxes.py` reads the GEBCO 2024
TID grid (`GEBCO_2024_TID.nc`, SHA-256 as pinned in `bathymetry_manifest.json`,
fetched 2026-12-26) for the three boxes with `read_tid_grid`. It selects cells
by centre, as the depth reader does, and checks that the TID and depth axes are
equal. It splits each box with `paired_cells`, the pairing rule of
`compare_depth_grids`; the paired counts equal the table above. Results are in
`gebco-tid-boxes-2026-12-26.json`.

| Box | Paired cells: TID 12 Seismic / paired | Cells not paired, by TID code |
| --- | --- | --- |
| Lower slope | 3422 / 3422 | 178 Seismic |
| Sigsbee plain | 2360 / 2360 | 1009 Multibeam, 210 Seismic, 16 satellite-gravity prediction (40), 5 bathymetric sounding (44) |
| Western slope | 3540 / 3540 | 60 Seismic |

The code names are those of the file's `comment` attribute. The `tid`
variable's `flag_meanings` holds 18 names for its 19 `flag_values`
(`iceberg_groundingpre-generated_grid`), so the reader takes no names from it.
All Multibeam cells in the Sigsbee box are unpaired.

## Reader defect found and fixed

The BOEM west GeoTIFF declares nodata 0.0, yet a raw read of the Sigsbee box
holds 967,428 cells equal to the float32 lowest value (-3.4028235e38). The
file's own band statistics (`aux.xml` `STATISTICS_MINIMUM` -3224.479 m)
exclude them. Before this change `read_depth_grid` returned those cells as
3.4e38 m depths. The GeoTIFF reader now treats that value as missing, and
`test_geotiff_float32_lowest_value_is_missing_not_depth` pins the behaviour.

## GEBCO source type in the boxes

`scripts/field_development/gebco_tid_in_boem_boxes.py` reads the GEBCO 2024
TID grid with `read_tid_grid` and counts every cell by code. It selects cells
as the depth reader does, so each box holds the same 3600 GEBCO cells as
Table 1. Code meanings are from section 3.0 of `GEBCO_Grid_Documentation.pdf`
in the TID ZIP. The ZIP (107,140,419 bytes) and the extracted
`GEBCO_2024_TID.nc` (3,733,540,422 bytes) were fetched on 2026-12-26; both
SHA-256 digests are pinned in `bathymetry_tid.GEBCO_2024_TID`.

| Box | Seismic (12) | Multibeam (11) | Satellite gravity (40) | Gravity-guided sounding (44) |
| --- | --- | --- | --- | --- |
| Lower slope | 3600 (100 %) | 0 | 0 | 0 |
| Sigsbee plain | 2570 (71.4 %) | 1009 (28.0 %) | 16 (0.4 %) | 5 (0.1 %) |
| Western slope | 3600 (100 %) | 0 | 0 | 0 |

Table 2. GEBCO 2024 TID counts per box, run 2026-12-26. Full values are in
`gebco-tid-boem-boxes-2026-12-26.json`.

In the Sigsbee box, 1030 cells are not coded seismic, and 1062 cells were
excluded from Table 1 as incomplete BOEM coverage.
The pairing mask shows that all 1030 non-seismic cells are unpaired. The
mask combines incomplete coverage and the 178 edge exclusions, so it cannot
by itself distinguish those two reasons for any one cell. The file's
`flag_meanings` attribute joins two
names without a separator (18 words for 19 codes), so the reader checks
`flag_values` against the documented codes and does not parse the names.

## Not established

- Source identity. Every paired GEBCO cell is coded TID 12, Seismic, and the BOEM grid is built from 3D seismic. A TID code names a data
  type, not a survey, so that these GEBCO cells derive from the BOEM grid
  itself is inferred, not established; the GEBCO contributor list for the
  Gulf of Mexico was not read. The comparison is treated as a representation
  check, not an independent cross-check.
- Vertical datum. BOEM depths come from seismic travel time and the manifest
  records no vertical datum. The sea-level reference of the two grids is not
  reconciled here.
- Horizontal datum shift. GDAL/PROJ defaults convert NAD27 to WGS84. The
  accuracy of that step is not established here; it is small against a
  450 m GEBCO cell but unmeasured.
- Coverage. Three boxes in the west half only, all deeper than 700 m. Shelf
  depths, the east half and other regions are not compared.

The reader's evidence for metadata and synthetic cases is in
[GEBCO netCDF depth clips](gebco-reader.md).
