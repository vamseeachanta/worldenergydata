# BSEE yearly incident statistics

`data/modules/hse/incident_statistics/annual_counts.csv` holds BSEE's yearly
offshore incident totals, one row per reporting period and category, with the
source link and retrieval time on each row.

## Which number to use

Use `published_count`. It is the total BSEE prints on its
[statistics page](https://www.bsee.gov/stats-facts/offshore-incident-statistics).

`recounted_count` is a cross-check, counted here from BSEE's workbook of individual
incidents. It is blank where no workbook could be read, and for spills, which the
workbooks do not carry. The two often differ:

- The calendar-year workbooks read here (2018, 2020 to 2024) nearly always agree.
- The fiscal-year workbooks (2013 to 2017) often differ, by up to 84 injuries in
  2015. No single counting rule explains the gaps. BSEE says totals may change
  after investigation.
- Fatalities differ in 2014 (1 published, 2 recounted), 2021 (2 and 8) and
  2024 (1 and 3). BSEE says its totals leave out non-occupational deaths (2020 is a noted exception); the
  workbooks do not mark which deaths those are, so the cause of the gap is unknown.

`manifest.json` lists every difference.

## Chart files

Each chart has a CSV and a JSON file beside the table. Both give the published
count, unit, category, period bounds, note, source address and retrieval time.
The manifest records the size and SHA-256 of each file. The exposure
denominator is **not established**, so these are counts only.

| File stem | Unit | Scope |
|---|---|---|
| `incidents-by-type` | incidents | BSEE's overlapping incident categories |
| `injuries` | people | Injured people |
| `fatalities` | people | Deaths included by BSEE |

Use `period_start` on the time axis. The fiscal year and fourth quarter of
2017 share a year label. The derived flag `partial_year` marks the transition
quarter and any period that ends after retrieval. A full fiscal year has
`partial_year=false`. The flag describes period length. Reporting completeness
is not established by this check.

## Workbook checks

`incident-quality.csv` and `incident-quality.json` use the same defect fields
as the [investigation refresh](public-refresh.md). Each row gives the number
of affected records in one workbook, one example worksheet row (starting at
1 on the first sheet), the rule and source details. Several defects can affect
one record. The JSON lists the workbooks examined, their digests and row counts.
An empty defect list covers only those workbooks. Where none was readable,
the status is `not established`.

These rules implement local checks on the headers and values of the
[BSEE workbooks](https://www.bsee.gov/stats-facts/offshore-incident-statistics)
recorded on 18 December 2026.

- When the sheet provides `SN_EV_MASTERS`, treat an integer in a numeric cell
  and its decimal text equivalent as the same key. Text may start with a minus
  sign. Ignore surrounding whitespace, leading zeros and zero-only fractions.
  For example, `-85` and `" -0085.00 "` share a key distinct from `85`, while
  `-0` and `0` share a key. Flag unusable keys as missing and flag every row
  sharing a key. Older sheets without the column keep exact row repeats because
  the rows alone cannot establish event identity.
- Flag an unreadable `Date` or a date outside the reporting period. The sheets
  supply a single occurrence date, so there is no interval to reverse.
- Flag a mark other than Y, N or blank in the incident columns, an invalid
  people count, or any totals row that disagrees with the final recount. Multiple bad
  marks in one row count once. No incident is silently dropped.

A flagged defect stops the refresh before it writes counts or charts.
Diagnostics go beside the other exports, or under `failed/` if an earlier
snapshot already has a manifest. A defect without a rule stops export.

## Reading the table

- `period_type` matters. BSEE used fiscal years (October to September) to 2017
  and calendar years from 2018, with a separate fourth quarter of 2017 between them.
- An incident can count in several categories, so categories must not be added up.
- Fatalities and injuries count people. The other recounts count marked columns:
  lifting is crane plus other lifting, gas releases are hydrogen sulphide plus
  shut-down releases, collisions are major plus minor, and loss of well control
  adds its four types.
- Spills of one barrel or more include oil, drilling mud and other chemicals.
- `note` carries BSEE's own footnote for that figure.

## Refresh

```bash
uv run python scripts/hse/refresh_incident_statistics.py --raw-dir <empty_external_dir>
```

The raw page and workbooks stay in the external folder. The run respects
`robots.txt` and stops before writing charts if a category, column, mark or date
is unrecognised, or if a workbook's own totals row disagrees with the recount. A link
that serves something other than a workbook is recorded as `unavailable`; the
2019 link did so on 2026-12-18.

The table holds counts only: no operator, contractor, vessel or facility names.
