# What the fields delivered through September 2026

[The field table](../../../data/modules/cost/promised_delivered.csv) covers 12 US Gulf and
15 Norwegian developments. Of the 23 with a comparable volume, Atlantis, Shenzi
and Skogul had already produced more than the recorded estimate. Atlantis and
Shenzi had further investment. The figures include output from later work,
so the original budget alone cannot explain what the fields produced.

## Host medians

A tieback uses the receiving platform's type. Each row counts once, even where
two fields share an approval. Each median needs at least five usable rows.
The other groups have four floating production, storage and offloading vessels
(FPSOs), three tension-leg platforms and one spar. They have no medians.

| Host group | Fields | Measure | Fields used | Median |
|---|---:|---|---:|---:|
| Fixed platform | 7 | Produced (million boe) | 7 | 30.61 |
| Fixed platform | 7 | Years | 7 | 5.33 |
| Fixed platform | 7 | Promised (million boe) | 5 | 48.00 |
| Fixed platform | 7 | Share | 5 | 33.6% |
| Fixed platform | 7 | Best full year (boe/day) | 6 | 49,643.25 |
| Fixed platform | 7 | Cost (million 2026 USD) | 6 | 672.65 |
| Fixed platform | 7 | 2026 USD/promised boe | 5 | 17.01 |
| Semisubmersible | 12 | Produced (million boe) | 12 | 35.89 |
| Semisubmersible | 12 | Years | 12 | 3.50 |
| Semisubmersible | 12 | Promised (million boe) | 11 | 300.00 |
| Semisubmersible | 12 | Share | 11 | 28.0% |
| Semisubmersible | 12 | Best full year (boe/day) | 9 | 67,118.49 |
| Semisubmersible | 12 | Best / design | 6 | 71.5% |
| Semisubmersible | 12 | Cost (million 2026 USD) | 9 | 1,768.82 |
| Semisubmersible | 12 | 2026 USD/promised boe | 8 | 13.57 |

These groups mix new hosts and tiebacks. A tieback budget can exclude most of
the receiving platform. Ages, geology, currency years and amounts of later
work also differ. These medians describe this sample. They do not establish
a performance or safety ranking.

## Check against the 30 December hand run

The check uses the same field codes and 6,000 cubic feet per boe. The two
volume columns on the left are sums of oil barrels and thousands of cubic
feet of gas. Add oil to gas divided by six and divide by a million. The
difference is the calculated value less the hand figure, in million boe.

| Field and code | Oil (bbl) | Gas (Mcf) | Calculated | Hand | Difference |
|---|---:|---:|---:|---:|---:|
| Atlantis GC743 | 578,352,732 | 406,451,213 | 646.095 | 644 | +2.095 |
| Shenzi GC654 | 420,442,601 | 166,415,186 | 448.178 | 445 | +3.178 |
| Jack WR759 and St. Malo WR678 | 454,213,701 | 108,643,274 | 472.321 | 472 | +0.321 |
| Appomattox MC392 alone | 183,161,848 | 116,796,269 | 202.628 | 203 | −0.372 |
| Big Foot WR029 | 84,650,240 | 21,735,824 | 88.273 | 88 | +0.273 |
| Stampede GC468 | 81,873,062 | 42,740,896 | 88.997 | 88 | +0.997 |

Jack and St. Malo, Appomattox and Big Foot agree to the nearest million.
A separate sum of the raw OGOR-A records reproduced the three larger
differences. Including all pre-start reports would give 646.117 for Atlantis,
472.531 for Jack and St. Malo and 202.633 for MC392. It would leave Shenzi,
Big Foot and Stampede unchanged. The extra records cannot explain the gaps.
The start and end months matter. Atlantis includes 1.680 million boe in
October–December 2007. Shenzi includes 1.902 million before the platform's
March 2009 startup. Stampede includes 0.926 million in September 2026 alone,
bringing its August total of 88.071 to 88.997. These amounts show the effect
of changing the window. The hand totals alone do not identify the records or
filters behind the differences.

## Which fields count

The selection uses the [curated register](../../../data/modules/cost/curated/sanctioned_projects_2026.csv)
and the [regional lists](../../../data/modules/cost/staging/). The project name
selects an exact approval. The regulator supplies the field code. A published
whole-field resource or design rate and reported production are both required.
Some design figures are documented in later descriptions of the initial project.
The scope notes identify the later design reports for Castberg and Shenandoah.

- Jack and St. Malo share a single resource and budget. Shell's
  [Appomattox decision](https://www.prnewswire.com/news-releases/shell-takes-final-investment-decision-for-the-appomattox-deep-water-development-in-gulf-of-mexico-300107393.html)
  covers Vicksburg too. MC393 contributes 53.730 million boe, making 256.358
  for that comparison. Adding the months before finding the best year avoids
  treating two different annual highs as simultaneous.
- **Shared codes excluded.** BSEE calls GC640 Tahiti/Cae/Tong. It includes
  Caesar and Tonga. GC826 includes the original Mad Dog development as well
  as Argos. Their field histories cannot be assigned to the listed projects.
- **No separate Norwegian series for the listed development.** Oseberg
  Vestflanken 2, Snorre Expansion, Valhall Flank West and PWP, Troll Phase 3,
  Balder Future and VI, Hod B, Njord Future and Kristin South cover additions
  or redevelopments. Frosk, Kobra East and Gekko, Hasselmus and Gråsel have
  no stand-alone monthly series under those names. No parent field's output
  was allocated to them. Johan Sverdrup's phase 2 release gives a **full-field**
  plateau, so the full-field rate can be compared. Its phase-only cost stays blank.
- No qualifying production by September was found for Sparta, Kaskida,
  Tiber-Guadalupe, Fenris, Yggdrasil, Fram Sør, Berling or Irpa. Rows with
  neither a volume nor a rate, such as Julia, cannot enter the comparison.

## Reading the columns

`project` identifies the input row. `codes` is the unique key for this snapshot.
A plus sign joins codes and their respective `by_code_mmboe` values in the same order.
`country`, `development_type`, `receiving_host` and `host_group` describe the
project and the inferred host classification. `through` is inclusive.
`source` links to the published estimate or design. `accessed` is the date of
this comparison. The input registers retain original access dates and quotes.
Blank means unknown, outside scope or insufficient coverage. Calculations
below are derived. Bounds and range midpoints carry through to the results.

- **Output.** `first_production` is the first nonzero month from the field
  start, including signed adjustments. BSEE's field start removes early
  tests of 0.023 million boe at Atlantis, 0.210 at Jack and St. Malo and
  0.005 at Appomattox. Where that date is blank, the first reported output
  is used, except for Shenandoah's February test before its documented July
  2025 start. Sodir records an initial negative adjustment for Breidablikk
  in October 2023. `years_on_production` counts elapsed months including
  shutdowns, divided by 12. `oil_million_bbl` is oil alone.
  `produced_mmboe` adds gas at six Mcf per boe. For Norway it also includes
  NGL and condensate. The common unit library uses 6.2898 barrels per standard
  cubic metre of liquid and 35.3147 cubic feet per standard cubic metre of gas.
  Sodir saleable volumes and Gulf well production have different reporting bases.
- **Volume.** `promised_million` is in the stated `volume_unit`. `share` divides
  cumulative production by that figure without capping it. Breidablikk uses oil
  alone on both sides. [Utgard spans the UK boundary](https://www.norskpetroleum.no/en/facts/field/utgard/).
  Its Norwegian series cannot measure the whole development's share.
  The [Oda plan](https://www.centrica.com/media-centre/news/2016/centrica-submits-development-plan-for-oda-field/)
  gives 48 million boe and 35,000 boe/day. The
  [Utgard approval](https://www.equinor.com/news/archive/utgard-byrding-approved-authorities)
  gives 56 million boe. The staging list's later 32.7 and 40 million and
  Utgard's startup plateau of 43,000 boe/day are outside that approval basis.
- **Rates.** `best_year` and `best_per_day` use the highest calendar-year
  average with all 12 months reported for every included code, dividing by
  365 or 366. `rate_basis` distinguishes oil barrels from boe.
  `peak_ratio` divides that average by `design_peak_per_day` on the same basis.
  `best_boepd` always uses all products. A yearly mean need not reach an
  instantaneous design limit. The oil capacities for Atlantis, Shenzi,
  Big Foot and Jack/St. Malo come from the linked project disclosures.
  [Johan Castberg's startup release](https://www.equinor.com/news/20250331-johan-castberg-strengthens-norway-as-long-term-energy-exporter)
  supplies its oil capacity. The Castberg and Sverdrup plans state resource
  ranges of 450–650 and 2,200–3,200 million boe respectively. No single
  estimate is assigned to those ranges or to Tubular Bells' peak range.
- **Cost.** `cost_2026_usd_m` is the gross initial budget in millions of
  2026 US dollars. `usd_per_promised` divides it by the promised millions of
  barrels in the row's unit. The boe medians exclude oil-only amounts.
  The script takes the curated 2026 value or uses the same cost index on the
  staging budget. Where only kroner were given it divides by the
  [Federal Reserve annual rate](https://fred.stlouisfed.org/series/AEXNOUS)
  in `cost_base_year` before applying `escalation_factor`. `nok_per_usd`
  records that conversion. The original Castberg and Breidablikk budgets
  come from the register's quoted plans. The index uses available upstream
  capital cost data and a machinery and drilling price blend. Partial 2026
  index observations are provisional. See the [index inputs](../../../data/modules/cost/curated/COST_COMPONENT_TIMESERIES.md).
- **Scope.** `scope` records exceptions and `later_phases` flags known
  additional work or a staged plan. A blank makes no claim that investment
  ended. [Atlantis Phase 3](https://www.offshore-mag.com/production/article/14185829/atlantis-phase-3-starts-up-ahead-of-schedule),
  [Shenzi North](https://www.woodside.com/docs/default-source/media-releases/shenzi-north-production-start-up.pdf)
  and [St. Malo water injection](https://www.ogj.com/drilling-production/production-operations/article/55137332/chevron-starts-waterflood-project-to-boost-gulf-of-mexico-production)
  added wells or equipment. Their budgets are outside the initial cost.

## Rebuild and sources

From the repository root, use the project environment and a new input directory.

```sh
python scripts/cost/promised_delivered.py "$TMPDIR/field-inputs" --fetch
```

Omit `--fetch` to reuse the same files. The script writes the field CSV and
prints the median rows checked above. Keep the downloaded inputs to reproduce
the exact vintage. Regulators may revise past months.

The public files were read on 30 December 2026. [BSEE OGOR-A](https://www.data.bsee.gov/Main/Production.aspx)
for 2006–2025 and the rolling 2026 file, plus the
[BSEE deepwater field list](https://www.data.bsee.gov/Other/DataTables/DeepQualFields.aspx),
are US government data. The Norwegian Offshore Directorate publishes
[monthly saleable output](https://factpages.sodir.no/en/field/TableView/Production/Saleable/Monthly)
and [facility types](https://factpages.sodir.no/en/facility/TableView/Fixed)
under the Norwegian Licence for Open Government Data. The Federal Reserve
series is public domain. Project disclosures retain their publishers' terms.

## Continual improvement

Keep dated monthly extracts for revision checks. Link phase budgets and
incremental production when regulators report both at the same scope.
