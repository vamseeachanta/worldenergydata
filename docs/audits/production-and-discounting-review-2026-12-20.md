# Independent review of #2518, #2522 and #2523

No published number changed in the samples checked. The field dashboard
understated the value of a positive monthly stream. Production reports could
move oil between leases, lose a completion or turn a gap into a measured zero.

The baseline was main at `fcf774de`. The repository search included packages,
shared code, scripts, examples and notebooks. It covered discount factors and
their callers, missing-value defaults, sums, ranking and record keys. The
compatibility import for the old well detail view resolves to the package.
The unused archived API12 calculator was left alone. The review excluded
#2411 and the SODIR and dashboard payback functions.

## Numerical checks

These are synthetic cases. Amounts are in arbitrary units. The change is the
corrected result less the baseline. Where an input is unknown, the magnitude
and direction of the difference are not established.

| Case | Main | Corrected | Change and direction |
|---|---:|---:|---|
| Field rollup NPV | −25.049 | 14.914 | +39.963, main low |
| Dashboard headline NPV, wells A then B | −90.024 | 14.914 | +104.938, main low |
| Dashboard headline NPV, wells B then A | −90.055 | 14.914 | +104.969, main low |
| Measured field oil in the header, bbl | 0 | 10 | +10, main low |
| Three well completions in one month, bbl | 93 | 186 | +93, main low in the original row order |
| Same case, bbl/day | 3 | 6 | +3, main low |
| First and second leases sharing a well name, bbl | omitted, 93 | 31, 62 | 31 moved from the second to the first. Reversing the lookup used to move 62 the other way |
| Same data in API columns, bbl | 93 unmapped | 31 and 62 assigned | −93 unmapped, total unchanged |
| Drilling and completion days retained | 3 and 4 | 5 and 5 | +2 and +1, main low. Two wells were counted as one |
| Block reported by two overlapping groups, bbl | 5 | 6 | +1, main low |
| Month-end volumes supplied in a date column, bbl | 0 | 31 and 29 | +60, main low |
| Allocation rows plus one exact copy, bbl | rejected | 93 | 31 + 62, one copy dropped. No former numeric result |

The field projection retains the rollup's twelve monthly rows, with the first
at time zero. A contributes 7 and B contributes 3 each month. The opening
outlay is 100. The independent calculation is
`-100 + sum(10 / 1.10 ** (t / 12) for t in range(12))`. The old rollup applied
10% each month. The old headline treated the second well as the second month.
Both now use the monthly equivalent of 10% per year, about 0.7974%.

## Results withdrawn for lack of evidence

- Missing revenue or costs produced field NPVs of 74.951 or 149.901.
  An absent expense gave a 100% margin and a blank monthly expense gave 95%.
  Assuming no expense was optimistic. Missing production, costs and revenue
  now identify the affected wells or rows. A supplied zero remains valid.
- API12 unreported or symbol-only cells gave synthetic NPVs of 10, 68,453.137
  or 966.942. The calculation now refuses the incomplete month. A subtotal
  alone cannot establish an NPV.
- A missing well or block left a subtotal of 1. An incomplete lease or
  interval showed 31. A missing well report left cumulative oil of 31 then
  60 bbl. Those totals are now unknown. The FieldEcon pivot keeps the gap.
- An empty production frame counted as one reporting well and now counts
  as zero. An unreported field tied a reported zero for first place.
  It is now unranked. Missing expenses, drilling differences and empty
  cash-flow results no longer supply numeric zeros.

## Replay

The 67 regression cases failed against the main implementations and passed
with the changes. The three cases from `scripts/bsee/build_dca_sample.py`
had identical monthly histories, forecast rates and recovery results on
both revisions. The 669 source rows still give 93,756,334 bbl. The 35
GC478 rows still give 10,010,908 bbl. The full offshore archive was not
available, so its effect is not established.

The full OGOR-A key distinguishes records within a month. Changes in product
or allocation between months do not establish a gap in a physical completion.
An extract missing key columns still rejects indistinguishable rows.
