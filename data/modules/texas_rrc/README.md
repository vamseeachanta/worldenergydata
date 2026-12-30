# Texas Railroad Commission (RRC): local snapshot status

The raw files are outside git. Counts, checksums and extract dates below come
from the saved inventory. They have not been independently rechecked against
the raw files. The field comparisons use saved query results.

| File | What it holds | Written by |
|---|---|---|
| `raw_inventory.json` | Files, sizes, dates, PDQ tables with row counts and columns, table checks | `worldenergydata texas-rrc snapshot-status --check-tables --output data/modules/texas_rrc` |
| `manifest.json` | Raw files date, refresh interval, freshness on `as_of` | same command |
| `_metadata.json` | Record count and its basis | same command |
| `published_check.json` | Local PDQ beside the Commission's published figures | `worldenergydata texas-rrc check-published ...` |

The snapshot folder is found from `--root`, then `WED_TEXAS_RRC_ROOT`, then
`<data root>/modules/texas_rrc`. Paths in these files are relative to it.

## Source

- Publisher: Railroad Commission of Texas, "Data Sets Available for Download",
  <https://www.rrc.texas.gov/resource-center/research/data-sets-available-for-download/>
  (read 2026-12-29). The page says the data sets "are available from the Railroad
  Commission of Texas at free of charge"; it names no licence.
- Field definitions: PDQ Dump manual,
  <https://www.rrc.texas.gov/media/50ypu2cg/pdq-dump-user-manual.pdf>
  (SHA-256 `a24a6b5e…04fbf4d2`), and Wellbore Query Data manual (revised 11/01/2013),
  <https://www.rrc.texas.gov/media/di1mm5or/og_wellbore_ewadefinitionmanual2013-10-30_subscription.pdf>
  (SHA-256 `b6ad3c85…08655264`). Both were opened on 2026-12-29. The wellbore
  manual lists the 59 fields on PDF pages 5-7 and, on PDF page 8, says the RRC
  API omits the 2 state digits.
- Texas state code 42: Commission, "Oil & Gas Well Records Online",
  <https://www.rrc.texas.gov/oil-and-gas/research-and-statistics/obtaining-commission-records/oil-and-gas-well-records-online/>
  (opened 2026-12-29): "The state code for Texas is 42 and is not generally
  displayed on Railroad Commission documents."

## What the snapshot holds (measured 2026-12-29)

| Source | Files | Fetched (UTC) | Content date | Records |
|---|---:|---|---|---|
| Production Data Query dump `PDQ_DSV.zip` (3,679,665,630 bytes, 16 tables) | 1 | 2026-06-30 | production 1993-01 to 2026-04; extract 18 Jun 2026 | 78,399,639 lease-month rows |
| Wellbore query CSV (59 fields; no header row, observed) | 1 | 2026-07-01 | newest record modified 2020-12-01 | 1,310,371 rows of 59 fields; 21 other lines |
| Drilling permits daily `daf420.dat` | 1 | 2026-07-01 | permits of late June 2026 | 32,154 lines |
| Completions daily zip `06-29-2026.zip` | 1 | 2026-07-01 | 29 Jun 2026 | not parsed; its manifest records an error |
| Well GIS layers by county | 255 | 2026-07-01 | 1 Jul 2026 | not parsed |
| Pipeline GIS layers by county | 255 | 2026-07-01 | 1 Jul 2026 | not parsed |

The manual does not say whether the wellbore CSV has a header row. That it has
none is our observation: the file's first row is a data row of 59 fields.

The wellbore file is the undated `OG_WELLBORE_EWA_Report.csv` the Commission
last changed in December 2020, not a monthly file. Its newest `MODIFIED_DT` is
2020-12-01.

PDQ tables (data rows): `OG_LEASE_CYCLE_DATA_TABLE` 78,399,639;
`OG_COUNTY_LEASE_CYCLE_DATA_TABLE` 76,288,595; `OG_LEASE_CYCLE_DISP_DATA_TABLE`
48,332,344; `OG_FIELD_CYCLE_DATA_TABLE` 11,163,614; `OG_OPERATOR_CYCLE_DATA_TABLE`
3,713,277; `OG_SUMMARY_MASTER_LARGE_DATA_TABLE` 1,130,103;
`OG_SUMMARY_ONSHORE_LEASE_DATA_TABLE` 1,121,337; `OG_WELL_COMPLETION_DATA_TABLE`
819,469; `OG_REGULATORY_LEASE_DW_DATA_TABLE` 547,604; `OG_COUNTY_CYCLE_DATA_TABLE`
243,342; `OG_OPERATOR_DW_DATA_TABLE` 78,158; `OG_FIELD_DW_DATA_TABLE` 65,826;
`OG_DISTRICT_CYCLE_DATA_TABLE` 5,239; `GP_COUNTY_DATA_TABLE` 277;
`GP_DISTRICT_DATA_TABLE` 14; `GP_DATE_RANGE_CYCLE_DATA_TABLE` 1.

## Units and identifiers

- Volumes, as the PDQ manual defines them: oil and condensate in BBL, gas-well gas
  and casinghead gas in MCF (manual pp. 26-39). The dump has no water volume.
- Every one of the 78.4 million lease rows, 11.2 million field rows and 5,239
  district rows carries whole, non-negative volumes, none blank. Lease, field and
  district sums agree exactly: 26,305,637,221 BBL oil, 4,638,543,828 BBL
  condensate, 197,729,631,931 MCF gas-well gas, 64,842,891,943 MCF casinghead gas.
- API numbers: `API_COUNTY_CODE` (3 digits) plus `API_UNIQUE_NO` (5 digits) form
  the 8-digit RRC API (PDQ manual p. 22). The wellbore manual (PDF page 8) says
  the RRC API leaves out the 2 state digits; the Commission's well-records page
  gives Texas's state code as 42, so `42` in front gives the 10-digit API. All
  819,469 well-completion rows pass, with 681,481 distinct APIs. All 1,310,371
  wellbore rows of 59 fields carry an 8-digit `API_NO`; the 21 other lines were
  not checked.
- `API_DEPTH` has no unit in the wellbore manual. Its unit is unknown here;
  feet is likely but is an inference.

Row counts are of non-blank lines after the header, the rows the loader yields.
For the four checked tables (lease, field, district, well completion) a full
parse of every row gives the same counts. The other 12 tables were counted
before blank lines were excluded and have not been recounted since; the raw
files were not available for this change.

Missing values: the PDQ manual allows blank volumes. A blank volume, or a field
month with no local row, is kept as unknown (`null`): it is never read as zero,
and no difference is computed against it. In a `--check-tables` result a
column's `sum` is `null` when any of its values is blank or not a whole number;
the published sums have no such value (every `blank` and `not_whole` is 0). None of the 84 field months or 28
state months in `published_check.json` has a blank or missing local value.

## Freshness

The PDQ dump is updated on the "last Saturday each month" (data-sets page).
Two last Saturdays are 28 or 35 days apart, so the refresh interval is 35 days.
The scorecard ages the source from the raw files' retrieval date, never from
the time a command ran. The age is the whole days from the retrieval
(2026-06-30T15:55:07Z) to 00:00 UTC of the report day, so on 2026-12-29 the
files are 181 days old: **stale**. A date-only report day is the whole UTC day:
a snapshot retrieved that day is fresh with age 0, and the default report day
is today's UTC date. A report day before retrieval (for example
`--as-of 2026-03-31` on the June files) gives `unavailable`.

A successful check requires `PDQ_DSV.zip` with the lease table
`OG_LEASE_CYCLE_DATA_TABLE`, all columns required by `PDQLoader` and at least
one data row, and a date-range table `GP_DATE_RANGE_CYCLE_DATA_TABLE` with a
row. Both modes check the first lease record's width and parse its four volumes
as the loader does. Counting also refuses any lease line whose field count
differs from the header. `--no-count-rows` leaves the count unknown and cannot
be used with `--output`. With `--check-tables`, a lease check that finds a
malformed volume, reads a different row count or cannot read the table makes
the status an error. A volume that is malformed after the first record is
found only by `--check-tables`. A missing or unusable table gives `error` and
`missing`. The manifest records
the reason in `production_table_problem`.

The inventory uses the newest dated production download matching the archive.
When a download records SHA-256, the command streams the ZIP once to check its
digest, even with row counting off. Any recorded byte size must also match.
If no download records a digest, the command checks size alone when available.
Only legacy histories with neither identifier rely on dates alone. An identity
mismatch with no matching download gives `error` and `missing`, with no
retrieval date. Copying a file cannot refresh it through its modification time.

The Commission's current PDQ file is 3.43 GB (listed 12/27/26), above the
2 GiB download limit, so no small download brings production up to date.
`texas-rrc refresh-capped` brings the wellbore file (474.45 MB, 2 Dec 2026) and
the daily permits file (about 2 MB) up to date, and refuses the PDQ file.

## Published-figure check (2026-12-29)

`published_check.json` compares three fields, January 2024 to April 2026, with the
Commission's web query (live database), and state totals with "Texas Monthly
Oil & Gas Production". The local values are the June 2026 extract. Recent
months are lower than published, by more in 2026 than in 2024. The cause is
assumed, not confirmed, to be reports received since the extract: no
report-level comparison was made, and Eagleville 2024-01 is 0.68 % higher
locally, which late reports do not explain.

| Field (number) | Month | Oil, local BBL | Oil, published BBL | Difference |
|---|---|---:|---:|---:|
| Spraberry (Trend Area), district 08 (85280300) | 2024-01 | 55,902,706 | 55,918,994 | -0.03 % |
| Spraberry (Trend Area), district 08 (85280300) | 2026-01 | 56,195,894 | 58,751,166 | -4.35 % |
| Phantom (Wolfcamp) (71052900) | 2024-01 | 14,926,615 | 14,911,430 | +0.10 % |
| Phantom (Wolfcamp) (71052900) | 2026-01 | 13,110,816 | 13,970,226 | -6.15 % |
| Eagleville (Eagle Ford-1) (27135700) | 2024-01 | 9,211,281 | 9,148,648 | +0.68 % |
| Eagleville (Eagle Ford-1) (27135700) | 2026-01 | 8,564,542 | 8,868,679 | -3.43 % |
| State total, oil and condensate | 2024-01 | 165,824,239 | 165,837,329 | -0.01 % |
| State total, oil and condensate | 2026-04 | 145,978,639 | 169,271,828 | -13.76 % |

Not checked: single wells (PDQ is reported by lease, not by well), the
disposition table, and the GIS, permit and completion files.

## Other state regulators (unchanged)

The following raw-folder descriptions for Oklahoma OCC, Kansas KGS and
Colorado ECMC are assumed from earlier observations and remain unconfirmed.
Each needs a raw file inventory with record counts, a loader checked against
the regulator's field descriptions, a `manifest.json` with the raw files' date
and the publisher's refresh interval, and a comparison with published figures.

- Oklahoma OCC: raw folder holds one completions/wells/formations workbook
  (76 MB) and its data dictionary, fetched 2026-07-03. Needs a check against the
  dictionary, the publisher's update cadence, and a production source (none held).
- Kansas KGS: statewide well list (44 MB zip) and proration pressures, fetched
  2026-07-02. Needs the KGS cadence, a production source (lease production is
  not held), and a check against KGS published totals.
- Colorado ECMC: only facility-detail test pages and source-discovery outputs,
  fetched 2026-07-04. The register lists monthly production CSVs that are not
  held; they need downloading first, with a size limit, then the same checks.
