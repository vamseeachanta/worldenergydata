# How often US Gulf wells produced

**Median uptime was 74.64% for dry-tree wells and 81.39% for subsea wells.**
From January 2005 through September 2026, 10,162 wells reported oil or gas
production in the US federal Gulf. Of these, 4,111 had no clear tree label.
The last year covers nine months.

| Tree | Wells | P10 | Median | P90 | Median without selected storm months | Median with separate producing periods |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dry | 5,137 | 36.41% | 74.64% | 90.65% | 75.62% | 79.39% |
| Subsea | 914 | 43.90% | 81.39% | 95.12% | 82.61% | 83.35% |
| Unlabelled | 4,111 | 25.43% | 71.74% | 91.21% | 72.63% | 76.24% |

As a historical check, these observed medians of 74.64% and 81.39% are below
the roughly 98% dry and 90% subsea uptime modelled for six wells in 4,000 ft
of water in [BSEE TAP 331ab, tables 2 and 4 (2001)](https://www.bsee.gov/sites/bsee.gov/files/tap-technical-assessment-program/331ab.pdf).

[Wells](wells.csv) gives each well's full window. [Annual results](annual.csv)
give the count and percentiles by tree, water depth band and year for each
scenario. [Overall results](overall.csv) give each well one vote over its
whole window. All percentages, counts, bands, flags and tree labels are
derived from the published fields below. The groups differ in depth and
coverage. For example, 4,607 dry wells and 62 subsea wells were in less
than 500 ft of water.

## How days count

The [OGOR-A field definitions](https://www.data.bsee.gov/Main/HtmlPage.aspx?page=ogorA)
give `DAYS_ON_PROD` for each completion in each month. We group by the full
12-digit `API_WELL_NUMBER`, including sidetrack digits, and month. Read the
ID as text to keep leading zeroes. All producing IDs matched Gulf boreholes
(`REGION_CODE` G). This covers federal reporting, outside state waters.

* **All months** (`all`). Start with the first month with positive
  `MON_O_PROD_VOL` or `MON_G_PROD_VOL` in the data window. End with the
  last such month. Both count in full. Later shut-ins contribute no days
  to either side of the fraction. The endpoints describe the observed
  period and may fall inside a longer well life.
* **Producing days**. Keep the largest valid day count among positive-volume
  rows per well-month. Multiple intervals or allocations can overlap, and
  dates of individual days are unknown. This gives a lower bound if intervals
  ran on different days. The loader removed one exact duplicate in 2009.
  There were 30,914 extra producing rows beyond one per producing well-month.
  We retained 32 reported zero-day values on positive-volume rows as zero.
* **Uptime**. Divide producing days by calendar days in the window and
  multiply by 100. An interior month with reported zero production counts
  as idle. An absent report or a blank, invalid or out-of-month day count
  on a producing row adds to `missing_months`. Keep the calendar days
  and use only known producing days. Gaps can therefore lower the result.
  Of 1,012,404 well-months, 1,537 had gaps, including one impossible day
  count. The `low_confidence` flag marks the 20 wells with gaps in more
  than 10% of their months. They remain in the tables.
* **Annual results**. Intersect each well's window with each year before
  dividing, even if an entire year is idle. Compute the 10th, 50th and
  90th percentiles across those well percentages by linear interpolation.
  A well with no retained calendar days contributes no observation.

## How the tree label is inferred

Join the [borehole](https://www.data.bsee.gov/Well/Borehole/FieldDefinitions.aspx)
and [end-of-operations reports](https://www.data.bsee.gov/Well/eWellEOR/FieldDefinitions.aspx)
by API number. The label applies to the well across all years. The records
cannot establish its configuration in every month.

| Evidence at the well | Assigned label |
| --- | --- |
| `SUBSEA_COMPLETION_FLAG` is YES on a [completed borehole](https://www.data.bsee.gov/Well/Borehole/FieldValues.aspx?domain=BOREHOLE_STAT_CDS) (`BOREHOLE_STAT_CD` COM), or [`UNDWTR_COMP_STUB`](https://www.data.bsee.gov/Well/Borehole/FieldValues.aspx?domain=UNDWTR_COMP_STUBS) is C or D, both underwater completions | Subsea |
| Completed report says NO, with no contrary evidence | Dry |
| Completed report says NO but any report says YES, any `SUBSEA_TREE_HEIGHT_AML` is positive, or the borehole says C or D | Unlabelled, 67 conflicts |
| Neither rule establishes a label | Unlabelled, 4,044 with insufficient evidence |

`tree_basis` identifies the source as `eor`, `borehole`, `both`, `conflict`
or `insufficient`. A blank flag, a stub alone, depth or a shared platform
lease cannot establish a dry tree. We use borehole `WATER_DEPTH` in feet
with the existing BSEE inventory bands. The cut points are 500, 3,000,
5,000 and 10,000 ft. Each cut point starts the next band. Missing depth
stays unknown.

## Two separate checks

**Storm months** (`no_storms`). Remove the following 14 whole months from
both counts, keeping the original endpoints. This selected set covers major
Gulf disruptions in [EIA's production history](https://www.eia.gov/todayinenergy/detail.php?id=41613)
and storms in [BSEE's hurricane updates](https://www.bsee.gov/resources-tools/planning-preparedness/hurricane/hurricane-history).
It leaves later recovery months in place. It cannot attribute individual
idle days to storms. The remaining sample has 5,130 dry, 914 subsea and
4,095 unlabelled wells.

| Year | Months removed and storms |
| --- | --- |
| 2005 | August Katrina, September Rita |
| 2008 | September Gustav and Ike |
| 2012 | August Isaac |
| 2017 | August Harvey, October Nate |
| 2018 | October Michael |
| 2019 | July Barry |
| 2020 | August Marco and Laura, September Sally, October Delta and Zeta |
| 2021 | August Ida |
| 2022 | September Ian |
| 2024 | September Francine and Helene |

**Separate producing periods** (`split_12m`). End a period at its last
producing month if at least 12 consecutive reported zero-volume months
precede a restart. Resume at the next producing month and combine the
periods for that well. A missing report breaks the run. This removes long
idle periods for 1,720 dry, 178 subsea and 961 unlabelled wells. Median
uptime changes by +4.75, +1.97 and +4.50 percentage points respectively.

## Sources and rebuild

Retrieved 30 December 2026 from the BSEE Data Center. [OGOR-A](https://www.data.bsee.gov/Main/OGOR-A.aspx)
supplied 21 annual delimited archives for 2005–2025 and the rolling
`ogoradelimit.zip` for 2026. [Raw data](https://www.data.bsee.gov/Main/RawData.aspx)
supplied `mv_boreholes_all` and `mv_eor_mainquery`. The
[manifest](sources.csv) records the 24 download addresses and SHA-256
digests. These are public US government data. The download pages state no
separate licence. The [BSEE disclaimer](https://www.data.bsee.gov/Main/HtmlPage.aspx?page=Disclaimer)
describes a working database subject to correction.

From the repository root with the project environment active, use a new
directory for downloads.

```bash
python scripts/bsee/build_gulf_uptime.py --download --raw-dir "$TMPDIR/gulf-inputs" --output "$TMPDIR/gulf-tables"
```

Omit `--download` to use saved archives. Omit `--output` to write here.
Compare the manifest before comparing values. Reproducing this snapshot
exactly requires matching archives. The rolling file changes as months
arrive and the script rejects a different year. The small offline fixture
in `tests/fixtures/bsee/gulf_uptime/` contains the 2026 OGOR-A records
for three wells and the matching borehole and report columns.

## Continual improvement

Retain dated copies of the BSEE releases outside Git so corrections can
be measured. Track how often conflicting labels resolve as new completion
reports arrive.
