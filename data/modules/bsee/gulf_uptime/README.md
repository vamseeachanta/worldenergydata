# US Gulf well uptime by water depth and tree

**Median uptime was higher for dry wells in two water-depth bands and
for subsea wells in the other two.** Dry and subsea medians were 81.4%
and 77.0% in 500–3,000 ft of water, then 82.5% and 83.3% in 3,000–5,000 ft.
In the latter band the 10th percentile (P10) differed more than the
medians did, at 61.6% for dry wells and 43.6% for subsea wells.

**Do not use the all-depth medians of 74.64% dry and 81.39% subsea to
compare trees.** The depth mixes differ. Of 5,137 dry wells, 4,607 were
in less than 500 ft of water. Only 62 of 914 subsea wells were that shallow.

## Whole-window uptime within each depth band

These results cover January 2005 through September 2026, including all
months in each well's observed window. Each well counts once for P10,
the median and P90. Pooled uptime divides total producing days by total
calendar days, giving longer windows more weight. Each upper depth limit
starts the next band.

| Water depth (ft) | Tree | Wells | Leases | P10 | Median | P90 | Pooled |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Under 500 | Dry | 4,607 | 1,161 | 35.8% | 73.8% | 90.0% | 69.7% |
| Under 500 | Subsea | 62 | 60 | 49.9% | 77.4% | 91.2% | 72.2% |
| 500–3,000 | Dry | 358 | 35 | 35.5% | 81.4% | 93.7% | 73.9% |
| 500–3,000 | Subsea | 218 | 103 | 42.7% | 77.0% | 93.1% | 70.6% |
| 3,000–5,000 | Dry | 142 | 15 | 61.6% | 82.5% | 92.6% | 78.3% |
| 3,000–5,000 | Subsea | 285 | 93 | 43.6% | 83.3% | 95.8% | 73.3% |
| 5,000–10,000 | Dry | 30 | 5 | 65.6% | 91.2% | 95.0% | 84.9% |
| 5,000–10,000 | Subsea | 349 | 98 | 46.0% | 84.5% | 95.3% | 76.6% |

The deepest 30 dry wells span just five surface leases. A lease count
cannot tell us how many host facilities served these wells. The data
cannot establish whether differences arose from repair access, reservoir
conditions, host facilities, well age or tree design. **They tell us
nothing about safety.**

## Wells first observed producing after January 2005

Wells producing in January 2005 may already have been online for years.
Excluding them leaves 21 dry wells on four leases in the deepest band,
a **small sample**. The remaining wells could also have produced before
the data window and restarted later.

| Water depth (ft) | Tree | Wells | Leases | P10 | Median | P90 | Pooled |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Under 500 | Dry | 2,715 | 868 | 35.4% | 75.0% | 91.2% | 70.7% |
| Under 500 | Subsea | 38 | 37 | 51.6% | 76.0% | 88.5% | 70.9% |
| 500–3,000 | Dry | 210 | 24 | 41.5% | 84.5% | 94.8% | 75.8% |
| 500–3,000 | Subsea | 158 | 77 | 44.6% | 77.3% | 93.1% | 70.5% |
| 3,000–5,000 | Dry | 109 | 13 | 60.3% | 82.3% | 93.9% | 79.3% |
| 3,000–5,000 | Subsea | 254 | 84 | 45.6% | 84.7% | 95.9% | 75.6% |
| 5,000–10,000 | Dry | 21 | 4† | 78.1% | 92.9% | 96.4% | 91.0% |
| 5,000–10,000 | Subsea | 330 | 95 | 47.7% | 85.2% | 95.5% | 77.7% |

† **Small sample** means fewer than five distinct surface leases in that
group. We count nonblank `SURF_LEASE_NUMBER` values from the
[BSEE boreholes](https://www.data.bsee.gov/Well/Borehole/FieldDefinitions.aspx)
among wells with retained calendar days. Every well in this snapshot has
a surface lease. One lease can contribute to more than one group.

## First observed production period

We use each well's first observed month with positive oil or gas volume.
BSEE defines [`FIRST_PROD_DATE`](https://www.data.bsee.gov/Main/HtmlPage.aspx?page=ogorA)
for a lease. It cannot date an individual well's first production. We keep
the original start month across scenarios. Later starts have less time
to accumulate production history.

In 5,000–10,000 ft every dry-tree period is a small sample. For 2020–2024
starts the medians were 83.9% dry and 92.6% subsea, with just eight dry
wells on four leases. A dash means no qualifying wells.

<details>
<summary>Median uptime, wells and surface leases by start period († small sample)</summary>

| Water depth (ft) | First observed | Dry median | Dry wells / leases | Subsea median | Subsea wells / leases |
| --- | --- | ---: | ---: | ---: | ---: |
| Under 500 | Jan 2005 | 72.1% | 1,892 / 705 | 78.5% | 24 / 24 |
| Under 500 | Feb 2005–Dec 2009 | 71.4% | 1,708 / 732 | 76.0% | 32 / 31 |
| Under 500 | 2010–2014 | 79.4% | 691 / 280 | 81.2% | 5 / 5 |
| Under 500 | 2015–2019 | 79.2% | 196 / 80 | 73.6% | 1 / 1† |
| Under 500 | 2020–2024 | 90.0% | 93 / 37 | — | — |
| Under 500 | Jan 2025–Sep 2026 | 92.2% | 27 / 17 | — | — |
| 500–3,000 | Jan 2005 | 76.3% | 148 / 26 | 76.0% | 60 / 41 |
| 500–3,000 | Feb 2005–Dec 2009 | 80.1% | 108 / 21 | 76.0% | 63 / 43 |
| 500–3,000 | 2010–2014 | 80.6% | 34 / 12 | 73.4% | 41 / 26 |
| 500–3,000 | 2015–2019 | 90.5% | 42 / 13 | 74.6% | 30 / 17 |
| 500–3,000 | 2020–2024 | 95.3% | 24 / 6 | 88.6% | 18 / 12 |
| 500–3,000 | Jan 2025–Sep 2026 | 78.4% | 2 / 2† | 92.7% | 6 / 6 |
| 3,000–5,000 | Jan 2005 | 82.6% | 33 / 9 | 64.3% | 31 / 24 |
| 3,000–5,000 | Feb 2005–Dec 2009 | 80.2% | 51 / 10 | 79.9% | 62 / 36 |
| 3,000–5,000 | 2010–2014 | 82.1% | 18 / 8 | 79.0% | 36 / 22 |
| 3,000–5,000 | 2015–2019 | 85.9% | 17 / 5 | 83.3% | 66 / 30 |
| 3,000–5,000 | 2020–2024 | 88.1% | 17 / 4† | 90.3% | 70 / 31 |
| 3,000–5,000 | Jan 2025–Sep 2026 | 92.1% | 6 / 3† | 93.2% | 20 / 16 |
| 5,000–10,000 | Jan 2005 | 82.4% | 9 / 2† | 65.7% | 19 / 11 |
| 5,000–10,000 | Feb 2005–Dec 2009 | 93.2% | 5 / 1† | 78.3% | 63 / 30 |
| 5,000–10,000 | 2010–2014 | 93.8% | 1 / 1† | 83.3% | 54 / 29 |
| 5,000–10,000 | 2015–2019 | 93.4% | 2 / 1† | 82.3% | 104 / 47 |
| 5,000–10,000 | 2020–2024 | 83.9% | 8 / 4† | 92.6% | 70 / 31 |
| 5,000–10,000 | Jan 2025–Sep 2026 | 93.9% | 5 / 2† | 86.0% | 39 / 22 |

</details>

## How to read the tables

[Whole-window results by depth](depth.csv) give the well and lease counts,
small-sample flag, percentiles, both day totals and pooled percentage for
each tree label under all three scenarios. Select one `scenario` and one
`first_period`. The `all` and `after_2005-01` rows overlap. Only the six
individual periods partition the wells. The last period (`2025+`) ends
in September 2026. Empty groups have no row.

[Wells](wells.csv) covers 10,162 producing wells in the US federal Gulf.
The 4,111 wells without a clear tree label stay separate in the CSVs.
[Annual results](annual.csv) use the production year, which can differ
from the start year. [All-depth results](overall.csv) describe each
population's own mix of depths. All percentages, counts, bands, flags
and tree labels are derived from the published fields below.

For historical context, [BSEE TAP 331ab, tables 2 and 4 (2001)](https://www.bsee.gov/sites/bsee.gov/files/tap-technical-assessment-program/331ab.pdf)
modelled roughly 98% dry and 90% subsea uptime for six wells in 4,000 ft
of water. That model estimates lost production from equipment failures.
These records measure days with production across many operating conditions.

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

In 3,000–5,000 ft the dry and subsea medians were 83.4% and 84.2%
when selected storm months were excluded. Separating long shut-ins
instead gave 84.8% and 84.6%. Both checks cover the same 142 dry wells
on 15 leases and 285 subsea wells on 93 leases in that band.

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

On 30 December 2026 we replaced the headline based on `overall.csv`
(`scenario=all`, `median_pct`) with the within-band comparisons in
`depth.csv` (`scenario=all`, `first_period=all`). The depth mix made
the previous headline misleading. The individual well results and
the original percentiles are unchanged.

## Continual improvement

Retain dated copies of the BSEE releases outside Git so corrections can
be measured. Track how often conflicting labels resolve as new completion
reports arrive.
