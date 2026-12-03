# US offshore incident review, 2013 to 2024

Counts, rates and injury mechanisms from the BSEE public incident workbooks, one row per reported
incident. The analysis code is `worldenergydata.hse.incident_review`; this folder holds the build
script, the committed inputs that are not in the workbooks, and the outputs.

## Period and sources

- Incidents: 8,102 rows from 13 BSEE workbooks, FY2013 to FY2017, CY2017 fourth quarter and CY2018
  to CY2024. The files join end to end, so calendar years 2013 to 2024 are complete. The ten-year
  window used for shares is 2015 to 2024.
- Work hours: BSEE-0131 totals as labelled on slide 8 of the BSEE FY2024 performance metrics deck,
  read from the slide image (`data/work_hours.csv`; company plus contractor equals the total to
  0.1 million hours in every year).
- Read 3 Dec 2026. URLs and SHA-256 digests: `data/sources.csv`. The workbooks are public and
  are not committed (the CY2021 to CY2024 files are 36 to 38 MB each).

## Reproduce

```
python examples/bsee/hse_incident_review/build.py --raw <folder with the 13 workbooks> --out <output folder>
```

The build checks that the hand review of fatal incidents accounts for every death in the
workbooks, year by year, and stops if it does not.

## Method

- Each incident is read through one header map, so every release, including the CY2020 onward
  split into operator and contractor columns, gives the same fields.
- Each injured person is counted once, under the most severe category recorded:
  lost time (any days away), restricted work, other recordable injury.
- Rates are per million work hours. The hours cover operators that filed BSEE-0131; the
  workbooks cover every reported incident, so a rate is an approximation.
- The five-year mean is trailing: the year and the four before it.

## What is assumed

- **Deaths.** The fatality field counts every reported death, medical and non-occupational
  deaths included (8 in 2021, of which 2 are work-related). `data/fatal_review.csv` holds a hand
  review of all 30 fatal incident summaries (32 people): 23 work-related, 9 medical or
  non-occupational. The work-related counts match the BSEE summary table in 2018, 2019, 2021,
  2022 and 2023; 2024 reads 2 against the table's 1, and the 2020 table value of 6 appears to
  include the two non-occupational deaths.
- **Injury mechanism.** BSEE codes no mechanism, and 77 % of lost-time incidents carry no coded
  cause. `data/lost_time_mechanism_labels.csv` holds a label for each of the 540 lost-time
  incidents from 2015 to 2024, from a blind reading of its summary against six fixed
  definitions. Two separate readings of the same 60 summaries agree on 58 (Cohen's kappa 0.96);
  both readings came from the same reading instructions, so this measures consistency, not
  accuracy. A keyword-rule classifier was tried first and agreed with the blind reading on only
  31 of 60 unseen summaries, so it is not used.
- **Second-provider check of the mechanism labels.** A reader from a different model provider
  labelled 30 of the 540 summaries blind and agreed with the committed labels on 25 (83.3 %;
  Cohen's kappa 0.79 against 20.1 % chance agreement). Of the five disagreements (S05, S13,
  S15, S20 and S27 in the review sample), three moved to other or not stated where the summary
  gives no mechanism, and S13 moved to transport (a fall on landing during a vessel transfer).
  The 540 labels are not changed on this basis; read the mechanism shares as approximate, to
  within a few percentage points.

## Outputs

| File | Content |
|---|---|
| `output/annual_counts.csv` | Incidents, people harmed and incident types by year |
| `output/rates.csv` | Rates per million hours and five-year trailing means |
| `output/coded_cause_shares.csv` | Share of incidents carrying each BSEE coded cause, by outcome |
| `output/mechanism_by_outcome.csv` | Lost-time incidents and work-related deaths by mechanism |
| `output/figure-1.html`, `output/figure-2.html` | Interactive SVG charts (legend toggles; readable with scripts off) |

## Presentation options considered

1. Stacked bars of people injured per million hours by severity, with the trailing mean and the
   deaths under each year (built: Figure 1).
2. Paired bars of mechanism share for lost-time injuries against deaths (built: Figure 2).
3. A heat map of mechanism by outcome: compact, but the death column holds 19 people, so most
   cells would be 0 or 1 and colour would overstate them.
4. Small multiples of each incident type by year (lifting, fires, gas releases, musters): useful
   for an appendix; the types overlap, so they cannot be stacked.
5. A Pareto of coded causes: not used, because 88 % of incidents carry no coded cause and the
   chart would show the gap more than the causes.
