# BP Gulf of America valuation study

Engineering-economics study from public data. It is not investment advice, a
reserves report or an estimate by BP.

| File | Content |
|---|---|
| `well_month.csv.gz` | BSEE OGOR-A oil, gas and water by well and month, 1996 to September 2026, for leases where BP is a current record title owner |
| `leases.csv` | BP working interest, partners and royalty rate per lease (BSEE/BOEM lease owner and lease data files) |
| `paleogene_wells.csv` | Producing Paleogene wells of other operators: cumulative oil, months on line, best 12-month rate |
| `boem_field_reserves.csv` | BOEM year-end field estimates by vintage: ultimate, produced and remaining oil |
| `disclosures.yml` | BP statements used, each with its source |
| `assumptions.yml` | Every modelling assumption, marked sourced, measured or judgement |
| `sources_bsee.json` | Archive URLs, sizes and SHA-256 of the files retrieved |
| `results.json`, `RESULTS.md`, `figures/` | Generated outputs |

```bash
# Refresh inputs (archives stay outside the repository; needs openpyxl)
python scripts/economics/bp_gulf/extract.py --archives DIR --download
# Run the study, or check that saved results still match
python scripts/economics/bp_gulf/bp_gulf_study.py
python scripts/economics/bp_gulf/bp_gulf_study.py --check
```

## Method in short

1. **Volumes.** Oil net to BP is lease production times working interest times
   one minus royalty. It lands 4 to 5% below the crude BP reports for the Gulf
   in 2023 to 2025; no correction is applied.
2. **Decline.** Wells already on line at the start of each year from 2017 to
   2024 are followed as a cohort. The pooled fit is exponential, then steepened
   by one factor so hindcasts from 2018 and 2020 match what followed.
3. **Infill.** Wells are added only to offset decline, at no more than the
   2019 to 2026 pace, and taper to zero by 2037.
4. **Low and high volume cases.** Low produces BOEM's remaining oil with no new
   wells. High uses the best-fit hyperbolic curve.
5. **Cash flow.** Flat real prices and costs, 21% federal tax, mid-year
   discounting to 1 January 2027. Kaskida and Tiber spend before 2027 is sunk
   in NPV and included in the full-cycle return.

## Known limits

- Well cost, operating cost split, spend phasing and new-hub decline are
  judgement. BP does not publish them by hub.
- BP's US tax position is not public by asset. No existing tax basis is
  credited, which understates value.
- BOEM field totals include a few leases BP does not own.
- Deepwater Horizon payments, exploration acreage and later Paleogene phases
  are outside the totals.
