# Disclosure control for HSE tables

Use these functions before publishing a table in which a small count, or a single
operator, could be recognised. They are in `worldenergydata.common.disclosure_control`.
Every threshold is the caller's choice and has no default.

| You have | Function | What is published |
| --- | --- | --- |
| One list of counts | `release_counts` | Every count and the total, or nothing |
| Rows by columns of counts | `release_table` | All totals, with small cells and some others hidden |
| One value per operator | `release_size_bands` | Number of operators and their total per size band; no names |

## HSE functions that use them

- `hse.enforcement.annual_inc_table(rows, threshold=...)`: INCs by year and action.
- `hse.enforcement.operator_inc_bands(rows, edges=..., min_members=..., max_share=...)`: INC
  totals by operator size band.
- `bsee.analysis.intervention.hse_patterns`: withholds its tables when a cell is below 5.

## Example

Invented counts, threshold 5:

| Year | Component shut-in | Facility shut-in | Warning | Total |
| --- | ---: | ---: | ---: | ---: |
| 2021 | 20 | **2** | 40 | 62 |
| 2022 | 30 | 10 | 50 | 90 |
| Total | 50 | 12 | 90 | 152 |

Hiding only the 2 would not help, because 62 - 20 - 40 = 2. `release_table` hides four cells:

| Year | Component shut-in | Facility shut-in | Warning | Total |
| --- | ---: | ---: | ---: | ---: |
| 2021 | hidden | hidden | 40 | 62 |
| 2022 | hidden | hidden | 50 | 90 |
| Total | 50 | 12 | 90 | 152 |

From the totals, the small cell could now be anything from 0 to 12. The output does not say which
of the four cells is the small one.

## Method

The Handbook on Statistical Disclosure Control, second edition, describes the rules:

- [Section 5.3](https://sdctools.github.io/HandbookSDC/05-frequency-tables.html#sec-Methods_freq):
  hiding small cells, and further cells so that totals do not reveal them.
- [Chapter 4](https://sdctools.github.io/HandbookSDC/04-magnitude-tabular-data.html), section 4.2.2:
  the range a reader can work out for a hidden cell. `release_table` makes that range at least
  as wide as the threshold. The width is this repository's policy, not the handbook's.
- Chapter 4, Table 4.2: the minimum number of members, and the limit on the largest member's share.
- A band is also withheld when every member sits at its lowest value or highest whole number. Five
  members totalling 50 in a band that starts at 10 must all be 10. This rule is this repository's own.

## What it does not protect against

- A reader who already knows some hidden values, such as an operator that subtracts its own.
- A second table that shares cells or totals with the first, or the same table for overlapping periods.
- Tables with three or more dimensions.

If a row or column total is below the threshold, the whole table is withheld. Merge categories and
try again.
