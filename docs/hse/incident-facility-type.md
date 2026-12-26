# Incident facility and development type (issue 2660, step 1)

`worldenergydata.hse.incident_facility_type` labels each BSEE investigated incident with the
development type of the facility on its block: `dry`, `wet`, `other` or `unknown`.

## Method

1. The incident's `AREA_BLOCK` becomes a block key (`"SS 069"` gives `SS 69`). The east or south
   addition `A` is kept (`HI A474` is a different block from `HI 474`), and a trailing platform
   letter is dropped (`EI 128A` gives `EI 128`).
2. The structures on that block standing on the incident date are kept: installed on or before
   the date and not removed before it. A structure with no install date is not counted.
3. Each `STRUC_TYPE_CODE` is read as a concept: FIXED, CAIS and WP as fixed jacket, CT as
   compliant tower, TLP and MTLP as TLP, SPAR as spar, SEMI as semi-submersible, FPSO as FPSO.
   The concept is then read as a dry or wet tree with the issue 776 crosswalk
   (`recommendation._DRY_TREE`). MOPU has no concept and gives `other`.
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
