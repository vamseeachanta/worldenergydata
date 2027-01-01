# Which drilling safety patterns can BSEE investigations support?

**None of the four planned comparisons is testable from this snapshot.**
The drilling screen identifies 74 candidate records. Two comparisons fail
the minimum cell size even before matching investigations to well activity.
The other two lack the measurements needed to define the comparisons.

**Data as of: 2026-10-22** · [Statistics and test status](drilling-hse-patterns-2026-10-22-stats.json)
· [Interactive charts for all DRILL records](drilling-hse-patterns-2026-07-05.html)

> **Coverage gap.** BSEE investigates a subset of incidents. The separate
> [WRK-012 audit](wrk012_hse_data_audit.md) found incomplete offshore incident
> workbooks, including FY2007–2018. Neither series establishes complete coverage.
> This engineering assessment makes no regulatory finding and reports only
> aggregate counts, without operator, lease or well identifiers.

## Which records qualify for screening?

The [public refresh](../../docs/hse/public-refresh.md) classified 2,027
[BSEE investigation records](https://www.data.bsee.gov/Other/DataTables/IncidentInvestigations.aspx)
(INCINV) using accident-type text and the BSEE classifier. Of these, 85 had
activity code `DRILL`. The [phase table](drilling-phase-values.csv) counts
one subactivity per record. The [drilling plan](../../docs/plans/2026-05-18-issue-426-drilling-hse-patterns.md)
maps to the following classifier labels.

| DRILL subactivity | Investigation records | Interpretation |
| --- | ---: | --- |
| `well_control` | 68 | Well control can also occur outside initial drilling. |
| `drilling_operations` | 6 | Candidate comparison group for routine drilling. |
| `well_completion` | Absent | The classifier returned no such label in this snapshot. Completion exposure is unknown. |

The sum of the observed labels is 68 + 6 = 74. The screen excludes unknown,
casing and cementing, and logging labels. No individual record has a confirmed
drilling window here. The [source fields](https://www.data.bsee.gov/Other/DataTables/FieldDefinitions.aspx?page=incinv)
lack an API well number. The [join inventory](intervention-hse-patterns-2026-05-18-explore.json)
leaves the well activity report (WAR) match unevaluated. A shared lease and
date alone cannot establish which well was involved.

## Why the four comparisons stop

The [Phase 1A decision](https://github.com/vamseeachanta/worldenergydata/issues/416#issuecomment-6872490976)
requires at least 5 records per cell and Bonferroni p < 0.0125 (0.05 / 4).
No test ran. A missing p-value says nothing about whether an association exists.

| ID | Planned comparison | Why it is not testable |
| --- | --- | --- |
| d1 | Severity during well control versus routine drilling | Too few routine drilling records. Even two severity groups require 10 records in that arm. The [severity proxy](drilling-severity-values.csv) is also tabulated separately from phase. |
| d2 | Incident rate by water depth and drilling phase | Missing water depth and time at risk by phase. Area codes cannot supply either measure. |
| d3 | Equipment failure subtypes during drilling | Missing equipment failure labels by phase. A severity label cannot identify the equipment that failed. |
| d4 | Well control frequency versus rig count, 2017–2024 | Too few investigations across all DRILL labels combined. Even the full [year table](drilling-year-values.csv) sum for that window falls below 5. Rig counts and complete coverage are unverified. |

## Evidence and scope

The [aggregate file](drilling-hse-patterns-2026-07-05.json) retains its original
filename. The [manifest](incinv-manifest.json) records the October download.
The statistics file pins the SHA-256 of the extracted investigation text.
No source database was opened. The historical raw archive is unavailable for
reclassification. This screen leaves the [original cohort decision](https://github.com/vamseeachanta/worldenergydata/issues/416#issuecomment-6873086751)
open. Non-compliance notices (INC) require separate descriptive analysis and
contribute no investigation records here. No control change follows from these counts.

## Continual improvement

Retain versioned public inputs and document well matches, unmatched records
and phase exposure alongside future investigation counts.
