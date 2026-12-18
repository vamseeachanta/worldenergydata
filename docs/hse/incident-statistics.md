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
`robots.txt` and stops without writing if a category, column, mark or date is not
recognised, or if a workbook's own totals row disagrees with the recount. A link
that serves something other than a workbook is recorded as `unavailable`; the
2019 link did so on 2026-12-18.

The table holds counts only: no operator, contractor, vessel or facility names.
