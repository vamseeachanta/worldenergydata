# Incident facility and development type (issue 2660)

`worldenergydata.hse.incident_facility_type` infers a development type for each BSEE
investigated incident from the structures on its block. The labels are `dry`, `wet`,
`other` and `unknown`. BSEE does not identify the incident's tree type in this table.

## Incident join (step 1)

1. The incident's `AREA_BLOCK` becomes a block key (`"SS 069"` gives `SS 69`). The east or south
   addition `A` is kept (`HI A474` is a different block from `HI 474`), and a trailing platform
   letter is dropped (`EI 128A` gives `EI 128`).
2. Keep structures standing on that block on the incident date. Both the installation day and
   the removal day count, regardless of the time of day. Exclude structures with no install date.
3. The [BSEE platform field dictionary](https://www.data.bsee.gov/Main/HtmlPage.aspx?page=platformStructuresFields)
   defines the structure codes (checked 1 January 2027). We group FIXED, CAIS and WP under
   fixed jacket, CT under compliant tower, TLP and MTLP under TLP, SPAR under spar, SEMI
   under semi-submersible and FPSO under FPSO. These groupings and the dry or wet labels
   from the issue 776 crosswalk (`recommendation._DRY_TREE`) are inferences. MOPU and
   other unmapped codes give `other`.
4. The incident is typed only when all standing structures give the same tree type. No
   structure, no block, no date, or a mix of types gives `unknown`.

## Inputs (retrieved 24 Dec 2026)

| File | Source | SHA-256 |
|---|---|---|
| `IncInvRawData.zip` | https://www.data.bsee.gov/Other/Files/IncInvRawData.zip | `b6638114ea7b26c285b729538bb89a11295722f605546d1601d275407c8cb230` |
| `mv_acc_investigations.txt` (in the zip) | as above | `2835ebc9fb64d19f23564a1c9656c17ca228038d5497597e56652e60f9e4df7a` |
| `PlatStrucRawData.zip` | https://www.data.bsee.gov/Platform/Files/PlatStrucRawData.zip | `5dc50e733a2339269de7b949d7c38ed3a7ab35c20c7d23d730f433c139c1c4bc` |
| `mv_platstruc_structures.txt` (in the zip) | as above | `284367ee1c5afca862dab4d9f55e5a79554e880694ffa89171df525984d9721c` |

## Coverage on those inputs

2,036 investigated incidents dated 1995 to 2026. Typed means labelled `dry` or `wet`.
The typed share divides their combined count by all incidents in the period, including
`other` and `unknown` in the denominator.

The [BSEE incident table](https://www.data.bsee.gov/Other/DataTables/IncidentInvestigations.aspx)
showed the same total on 1 January 2027. The [raw data catalog](https://www.data.bsee.gov/Main/RawData.aspx)
lists both downloads as daily updates. The December snapshots were unavailable for independent
verification of the checksums, breakdowns and yearly extremes.

| Period | Incidents | Dry | Wet | Other | Unknown | Typed share |
|---|---:|---:|---:|---:|---:|---:|
| 1995-2004 | 716 | 612 | 4 | 0 | 100 | 86.0 % |
| 2005-2014 | 751 | 547 | 11 | 2 | 191 | 74.3 % |
| 2015-2026 | 569 | 376 | 36 | 1 | 156 | 72.4 % |
| All | 2,036 | 1,535 | 51 | 3 | 447 | 77.9 % |

Unknown reasons: 440 no standing structure on the block, 4 mixed types, 3 no block.
`coverage_by_year` gives the same counts for each year; the typed share runs from 57.8 % (2015) to
96.8 % (1997).

## What this cannot resolve

- These are counts, not rates. Nothing here says one type is safer than another; that needs
  exposure (step 2) and intervals (step 3).
- The join is by block. An incident on a drilling rig or vessel working on a block with a platform
  takes that platform's type. A subsea development with no platform on its block is `unknown`, so
  `wet` covers only incidents on blocks hosting semi-submersible or FPSO structures.
- The file holds investigated incidents only, not every reported incident.
- The incident's operation (drilling, completion, workover, production) is not in this file.

## Facility-years by tree type (step 2)

Pass one row per structure from the platform file above to
`facility_years_by_type(structures, through)`. Read the three required columns
as text with `keep_default_na=False` to preserve blanks. Use an M/D/YYYY
cutoff from 1/1/1947 through today. For a complete year use December 31.

The BSEE field dictionary gives 01-JAN-1947 as the earliest `INSTALL_DATE` and
`REMOVAL_DATE`, but the published file holds one earlier install: WC 45,
structure A, `FIXED`, installed 1/1/1942 and removed 8/5/2013 (file of
2 Jan 2027, SHA-256 beginning `58e1c863`). Install and removal dates are
therefore accepted before 1947; only dates after today are refused. On that
file the function gives 1,271,509 dry days for 2010 and, for 2025, 498,240 dry,
6,613 wet and 730 other days, with no missing install date.

For each `STRUC_TYPE_CODE`, the calculation uses the same inferred tree type
as the join. It counts both `INSTALL_DATE` and `REMOVAL_DATE` within the window
from January 1 through the cutoff. A blank removal assumes the structure
remains standing. A blank installation contributes no days and appears in
`missing_install`, a count across the whole input for that type. The table
divides summed days by the full year's calendar days, even for a partial year.

This counts standing structures, including idle ones. It misses developments
without a registered structure and includes structures on mixed blocks where
the incident join cannot assign a type. Those differences limit rate comparisons.

## Continual improvement

Track the share of structures missing installation dates across future snapshots.
