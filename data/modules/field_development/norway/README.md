# Norway field development

[Fields](fields.csv) covers 142 field numbers. Of these, 129 have positive
recoverable volume and water depth, 122 also have a production year, and
105 have a complete, positive cost through the third year after production
started. [Annual investment](investment_yearly.csv) preserves all 3,650
field-year records. Both tables were read on 29 December 2026.

**Table note.** Contains data under the [Norwegian Licence for Open Government
Data (NLOD)](https://data.norge.no/nlod/en/2.0) distributed by the
[Norwegian Offshore Directorate (Sodir), FactPages](https://factpages.sodir.no/en/).
The annual CPI comes from [Statistics Norway](https://www.ssb.no/en/api)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
We joined the exports, converted units, restated investment, aggregated
facilities and calculated the comparisons below. All changes and
interpretations are ours. Blank cells mean unknown or incomplete. A published
zero stays zero.

## Columns and sources

Both CSVs use Sodir field numbers. The build records the UTC retrieval date
in `read_on` and the chosen price year in `money_year`. Monetary values are
in **million NOK**. The nominal series measures reported field investment.
It gives no sanction budget or ownership allocation.

| Published columns | Source and meaning |
| --- | --- |
| `field_id`, `field_name`, `year`, `nominal_mnok` | [Yearly investment](https://factpages.sodir.no/en/field/tableview/investment/yearlybyfield), `field_investment_yearly`. The columns are `prfNpdidInformationCarrier`, `prfInformationCarrier`, `prfYear` and `prfInvestmentsMillNOK`. |
| `reserves_version`, `reserves_as_of`, `recoverable_million_sm3_oe_hindsight` | [Reserves](https://factpages.sodir.no/en/field/TableView/Resources), `field_reserves`, by `fldNpdidField`. Use `fldVersion` 2025, the latest edition, with each record's `fldDateOffResEstDisplay` and `fldRecoverableOE` in million standard cubic metres of oil equivalent. This is the latest estimate of original recoverable volume. It includes hindsight and may differ from the estimate at sanction. No earlier edition fills a gap. |
| `cpi` | [Statistics Norway table 14711](https://www.ssb.no/en/statbank/table/14711/), annual average consumer price index, series `KpiAar` (2025 = 100). |

| Derived columns | Calculation and interpretation |
| --- | --- |
| `in_history`, `real_mnok` | Include years through the last completed calendar year with any nonzero investment across the export. Here that is 2024. For those 3,241 rows, multiply nominal investment by CPI in the money year divided by CPI in the spending year. Leave real investment blank outside history or without CPI. All 409 later nominal entries through 2100 are zero. |
| `first_spend_year`, `last_investment_year`, `gap_years` | First positive investment, last included reporting year for the field (including zero) and number of absent years between the first and last included records. |
| `first_production_year` | Earliest `prfYear` with positive `prfPrdOeNetMillSm3` in [yearly saleable production](https://factpages.sodir.no/en/field/TableView/Production/Saleable/Yearly), `field_production_yearly`, by `prfNpdidInformationCarrier`. This includes gas and can precede sustained output. |
| `to_date_nominal_mnok`, `to_date_real_mnok` | Sum the field's published history through `last_investment_year`, including negative adjustments. Where `gap_years` is positive this is a subtotal of observed years only. A blank amount or missing CPI makes the corresponding total blank. |
| `through_plus3_nominal_mnok`, `through_plus3_real_mnok` | Sum from the first reported investment row through `first_production_year + 3` inclusive. Leave blank without production or if any year or required value is missing in that window. All sums use unrounded inputs. The CSVs display up to six decimal places. |
| `recoverable_mmboe_hindsight` | Multiply published million standard cubic metres of oil equivalent by 6.2898 using the Sodir package's `FieldProcessor.SM3_TO_BARRELS`. The result is million barrels of oil equivalent. |
| `water_depth_m`, `host_kind` | Inferred from [fixed facilities](https://factpages.sodir.no/en/facility/TableView/Fixed), `facility_fixed`. Match `fclBelongsToS` to the field number only where `fclBelongsToKind` is `FIELD`. Depth is the median of positive `fclWaterDepth` in metres. The inventory spans all phases, including removed and planned facilities. |

Host classification uses `fclKind`, preferring surface facilities whose
`fclFunctions` includes processing. The mapped surface kinds are `fpso`,
`semisub_fps`, `tlp`, `spar`, `fixed_jacket`, `concrete_gravity` (Condeep),
`jack_up` and `monotower`. Multiple kinds at the same priority give
`mixed_surface`. A well template or subsea structure without a mapped
surface host gives `subsea_only`. The receiving host remains unknown.
Storage alone leaves the kind blank. These classifications describe
recorded equipment and can include changes since first production.

## Reconciliation and cost check

The investment export has a trailing empty line after 3,650 records.
The first listed field, ALBUSKJELL, starts in 1974. EKOFISK starts in 1970.
Of the 142 IDs, 141 show positive spend. HUGIN SATELLITTER has only zeros
and zero recoverable volume. Twelve IDs lack positive facility depths.

The join gives 122 producing fields with positive volume and depth.
BALDER's first positive output is 0.129 million Sm³ oe in 1991, which
sets its `first_production_year`. That was test output from the Petrojarl 1
production ship ([Norwegian Petroleum Museum](https://www.norskolje.museum.no/wp-content/uploads/2016/02/3467_4ab0bdf25ed942b6a08bd4a8980794c4.pdf#page=3)).
The field came on stream in 1999 and has been producing since 2 October
1999 ([Sodir status history](https://factpages.sodir.no/en/field/TableView/Status)).
Its first positive spend is in 1995, so its window through 1994 sums to zero.
Counting positive spending through year three wherever available gives 121.
Fifteen fields still lack the end of the window and GRANE lacks 1997 and 1998. Their full-window costs stay blank.

For each field in turn, hold it out and fit ordinary least squares to log
real cost using an intercept, log recoverable volume and log depth. Compare
its exponentiated prediction with training-set median real cost per boe
times held-out volume. Both fits use the same other fields. The metric is
the median absolute percentage error. The second row uses only spending
observed so far within each window, including incomplete histories.

| Cost through year three, in 2025 NOK | Fields | Log regression | Median cost per boe |
| --- | ---: | ---: | ---: |
| Complete positive windows | 105 | 45.4% | 63.5% |
| Positive subtotals including incomplete windows | 121 | 46.4% | 60.1% |

These retrospective errors use today's reserve estimates. They cannot
measure forecast accuracy at sanction.

## Rebuild

From the repository root with the project environment active, run
`python scripts/field_development/build_norway.py` to fetch all five sources.
Before replacing either CSV, the builder checks the proposed data against
the files in the output directory.

- Keep every saved investment field and year pair, including future zeros.
  Keep a CPI value for every historical year that previously had one.
  New rows, revised amounts and revised CPI values are allowed.
- Use the same or a newer reserve edition than the one in `fields.csv`.
- Compare coverage by field number for reserve date, recoverable volume,
  depth, host kind, first production year and real investment to date.
  Each column may lose one previously populated field. Losing two or more
  in any one column stops the refresh, even if new fields offset the count.

For a historical edition or a larger revision, use `--output DIRECTORY`
with an empty directory to review the change separately. A first build has
no saved coverage to compare against.

A refresh stops before writing if a source has no records, if any of
`prfInvestmentsMillNOK`, `fldRecoverableOE`, `fclWaterDepth` or
`prfPrdOeNetMillSm3` is absent or contains a nonnumeric or infinite value, or
if any investment row lacks a nonblank `prfInformationCarrier` name. It also
stops if the built `fields.csv` would have no value at all in
`reserves_as_of`, `water_depth_m`, `host_kind`, `first_production_year` or
`to_date_real_mnok`. The latest reserve edition must supply at least one
estimate date and at least one positive `recoverable_mmboe_hindsight` after
rounding to six decimal places for the investment fields. Individual missing
dates, blank measurements and published zeros are allowed. Reported CPI
values must be finite and positive and include the money year.

Both CSVs are staged in the output directory. If the second replacement
fails, the builder restores the previous `fields.csv` or removes the newly
created one on a first run. If restoration also fails, the tables can disagree.
The error gives the path to the retained `previous.csv`. Release any locks
and restore that file as `fields.csv` alongside the unchanged annual CSV
before using the tables.

Run `python scripts/field_development/build_norway.py --check` to repeat the
counts and cost check offline from the two CSVs. The check stops if
any held-out fit would have fewer than three independent training fields.

## Continual improvement

Retain successive reserve editions and facility histories so future
comparisons can use only information available at sanction.
