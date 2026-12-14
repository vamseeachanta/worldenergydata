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
python examples/bsee/hse_incident_review/build.py --raw <folder with the 13 workbooks> --out <output folder> \
    [--kit <ix_toggle v2 folder>] [--head <house-style head> --code-commit <sha>]
```

The build checks that the hand review of fatal incidents accounts for every death in the
workbooks, year by year, and that every lost-time and other recordable incident from 2015 to 2024
carries a mechanism label; it stops if either fails. `--kit` inlines the ix_toggle v2 legend
toggles into `preview.html`; with `--head`, `article.py` also writes the article page
(`src.html`) and its post (`post.txt`) from the outputs, pinned to `--code-commit`.

## Method

- Each incident is read through one header map, so every release, including the CY2020 onward
  split into operator and contractor columns, gives the same fields.
- Each injured person is counted once, under the most severe category recorded:
  lost time (any days away), restricted work, other recordable injury.
- Rates are per million work hours. The hours cover operators that filed BSEE-0131; the
  workbooks cover every reported incident, so a rate is an approximation.
- The five-year trailing mean is the unweighted mean of the five annual rates: the year and the four before it. FY workbook rows are assigned to calendar years by incident date; the 144 rows dated October to December 2012 are dropped.

## What is assumed

- **Deaths.** The fatality field counts every reported death, medical and non-occupational
  deaths included (8 in 2021, of which 2 are work-related). `data/fatal_review.csv` holds a hand
  review of all 30 fatal incident summaries (32 people): 23 work-related, 9 medical or
  non-occupational. The work-related counts match the BSEE summary table in 2018, 2019, 2021,
  2022 and 2023; 2024 reads 2 against the table's 1, and the 2020 table value of 6 appears to
  include the two non-occupational deaths.
- **Injury mechanism.** BSEE codes no mechanism, and 77 % of lost-time incidents carry no coded
  cause. One model labelled each incident summary blind against fixed definitions
  (`data/mechanism_rubric.md`); labels are in `data/lost_time_mechanism_labels.csv` (540
  lost-time incidents, 2015 to 2024) and `data/other_recordable_mechanism_labels.csv` (646 other
  recordable incidents). The lost-time labels were first read against six definitions with no
  transport class; every `fall_slip_trip` and `other_or_unstated` label (218) was then read again
  blind against the seven definitions, and 52 moved (12 falls during a personnel transfer to
  transport; the rubric file lists every move). The other recordable labels used the seven
  definitions from the start. A keyword-rule classifier was tried first and agreed with the blind
  reading on only 31 of 60 unseen summaries, so it is not used.
- **Checks on the labels.** A second model labelled a random 30 of the 540 lost-time summaries
  blind and agreed on 25 (83.3 %; Cohen's kappa 0.79 against 20.1 % chance agreement); three of
  the five disagreements went to other or not stated where the summary gives no mechanism, and
  one to transport, which the re-read now gives. Two readings of the same 60 summaries by the same
  model agree on 58 (kappa 0.96), which measures consistency, not accuracy. Both checks were made
  on the six-definition labels. A second model then read the 52 moved labels blind against the
  seven definitions: it confirmed all 17 moves to transport and disputed 24 moves. A third model
  read those 24 blind, and the majority of the three readings settled each: 17 returned to their
  first label, so 35 moves stand (`data/mechanism_rubric.md` lists them). The second model agreed
  on 27 of a random 30 other recordable labels (kappa 0.87). All three models read the same
  definitions, so agreement shows the definitions are applied consistently, not that a terse
  summary is read correctly. The 322 lost-time labels outside the re-read keep their
  six-definition labels. Read the mechanism shares as approximate, to within a few percentage
  points.

## Outputs

| File | Content |
|---|---|
| `output/annual_counts.csv` | Incidents, people harmed and incident types by year |
| `output/rates.csv` | Rates per million hours and five-year trailing means |
| `output/coded_cause_shares.csv` | Share of incidents carrying each BSEE coded cause, by outcome |
| `output/coded_cause_counts.csv` | The same as counts, with incidents carrying more than one cause |
| `output/mechanism_by_outcome.csv` | Other recordable and lost-time incidents and work-related deaths by mechanism |
| `output/figure-1.html`, `output/figure-2.html` | SVG charts in the ix_toggle v2 markup (legend toggles once the kit is loaded; readable with scripts off) |

## Presentation options considered

1. Stacked bars of people injured per million hours by severity, with the trailing mean and the
   deaths under each year (built: Figure 1).
2. Three aligned panels on one mechanism axis: other recordable and lost-time incidents as shares,
   work-related deaths as counts, so one death does not read like 5 % of a large group (built:
   Figure 2; it replaced paired percentage bars).
3. A heat map of mechanism by outcome: compact, but the death column holds 19 people, so most
   cells would be 0 or 1 and colour would overstate them.
4. Small multiples of each incident type by year (lifting, fires, gas releases, musters): useful
   for an appendix; the types overlap, so they cannot be stacked.
5. A Pareto of coded causes: not used, because 88 % of incidents carry no coded cause and the
   chart would show the gap more than the causes.

## r2.1: series extended to each source's first public year

The r2.1 article ("Offshore (US) incidents") starts each series at the earliest year its public source
supports, and marks every change of source or definition on the chart instead of joining across it.

| Series | First year | Source | Break |
|---|---|---|---|
| DART rate, Form BSEE-0131 | 1999 | 2015 Index Charts (1999 to 2009), CY2024 performance slides (2010 to 2024) | 2010: filing mandatory from the CY2010 data year (75 FR 63610); 2020 to 2022 exclude COVID-19 illnesses |
| Work hours | 2007 | Summary of Results 2007-2017, performance data table 2010-2021, CY2024 slides | 2010, as above |
| Deaths | 2010 | CY2024 slides, slide 12 (2010 to 2012); hand review of the workbooks (2013 on) | 2013: change of source |
| Injury rates, mechanisms, coded causes | 2013 | the 13 incident workbooks (FY2013 is the earliest row-level file) | none |

- `data/lost_time_mechanism_labels_2013_2014.csv`, `data/other_recordable_mechanism_labels_2013_2014.csv`:
  190 lost-time and 151 other recordable summaries from 2013 and 2014, labelled blind once by one model
  against the seven definitions in `data/mechanism_rubric.md`. `data/mechanism_check_2013_2014.csv`: a
  second model's blind labels for a random 30 of each (52 of 60 agree; Cohen's kappa 0.75 lost-time, 0.91
  other recordable).
- `data/sources_r21.csv`: every performance-measure and Federal Register document used, with URL and SHA-256.
- `r21/tables.py --raw <workbooks> [--cache <records.json>]` writes `output/series_1999_2024.csv`,
  `output/mechanism_counts.json`, `output/mechanism_by_outcome_2013_2024.csv` and `output/coded_causes.json`.
  The performance-measure values are typed in with the slide or table each was read from; the 2007 to 2017
  DART rates are checked against the published case counts divided by hours.
- `r21/build_r21.py --template <r2.0 page> --out <src.html> --code-commit <sha>` regenerates the article
  body and all six charts (`r21/charts.py`, `r21/fig2.py`), keeping the house chrome of the r2.0 page.
- `r21/test_r21.py --page <src.html> --post <post.txt> --template <r2.0 page>` checks the owner's edits,
  house rules and numbering, and that the chart generators reproduce the r2.0 charts byte for byte.

## r2.2: fixes from the independent review of r2.1

The r2.2 article ("US Offshore Injury Rates and Causes, 2013 to 2024") applies the fixes from a second-model
review of r2.1. The data are unchanged; only the article and its charts change.

- Numbers: the workbook DART-equivalent line is computed from the exact counts (2014 reads 1.57, not a
  twice-rounded 1.56); rate changes come from unrounded rates; one work-hours source line serves Figures 1a,
  1b, 1d and Appendix A.
- Claims: the page states which summaries were read by hand (30 fatal) and which were model-labelled with
  sample checks (1,527 injury); it notes the 322 lost-time labels that predate the transport class, shows the
  2010 reporting break wherever the 1999 and 2024 DART values are paired, and dates and counts the named
  fatal events from `data/fatal_review.csv`.
- Figures: one comparison per figure. Figure 2 splits into 2a (lost-time against other recordable shares) and
  2b (work-related deaths); Figure 3 into 3a (workbook deaths, work-related against medical) and 3b (BSEE
  slide occupational deaths, 2010 to 2024). Single-series charts are static; death axes use integer ticks.
- `r22/build_r22.py --template <r2.1 page> --out <src.html> --code-commit <sha>` builds the page
  (`r22/charts.py` adds an explicit tick step and `data-int`; `r22/fig2_split.py` reuses the `r21/fig2.py`
  helpers).
- `r22/test_r22.py --page <src.html>` checks each fix and the house rules (49 checks).
