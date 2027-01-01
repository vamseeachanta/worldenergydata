No tested factor met the adjusted significance threshold for five-year gross capital coverage. The small samples leave substantial predictive effects unresolved.

**Gross capital coverage** means discounted gross sales exceeded discounted investment at an assumed 10% real rate. The margin is the difference in 2024 US dollars. It excludes royalties, operating costs, taxes and abandonment. A positive margin alone cannot establish profitability.

## How much did the sales window matter in Norway?

| Sales window | Historical prices | Approval-year prices |
|---|---:|---:|
| 60 months from startup | 56/76 | 60/76 |
| Startup year plus four | 53/76 | 58/76 |

The **headline test** uses the original 76-field calendar sample. It counts sales through December of the fourth year after startup, giving 49 to 60 months (median 54.5). The median margins were +$836m at historical prices and +$698m at approval-year prices.

The **60-month comparison** starts with the first positive liquids or gas month in the startup year and includes reported shut-ins. All 76 fields are in both rows. Brynhild and Jette shut down before month 60, with last reports in May 2018 and July 2017; Sodir lists both as shut down, so their later months count as zero sales. Neither covered capital in either window. Like for like, the longer window adds 3 fields at historical prices (69.7% to 73.7%) and 2 at approval-year prices (76.3% to 78.9%). The rebuild discounts sales by calendar year and keeps reported investment fixed from first spend through startup year plus four. Extra sales months can therefore extend beyond the investment cutoff, so the difference in counts is a sensitivity, not the effect of time alone.

The second reader also prorated investment for those extra months. That calculation required another year of investment data for Dvalin and Skogul, which was unavailable. Among the other 72 fields, which also left out Brynhild and Jette, 54 covered capital at historical prices and 59 at approval-year prices.

**Power was limited.** For the 53 of 76 historical outcomes, a simulation reached about 80% power only for an odds ratio near 0.28 per standard deviation of predictor rank. This illustrates how large an effect could escape detection. The simulation uses one complete predictor without ties, draws logistic outcomes conditional on 53 covered fields and repeats the adjusted prediction test. It does not estimate power for the smaller samples.

## What did size predict?

Larger fields had larger first-year dollar shortfalls when the whole budget was charged at approval. Shuffling across regions gave adjusted p values of 0.039 at approval-year prices and 0.033 at historical prices. Shuffling only within regions gave **0.686 and 0.948** in the rebuild with 49,999 shuffles. The second reader obtained 0.657 and 1.000 with 5,000,000 shuffles. Neither within-region test passed. The pooled result may reflect differences between regions or the scale of the upfront budget.

Only seven Gulf fields had both a budget and a size estimate for that comparison. The Gulf size test was ineligible under the eight-field minimum. The Norwegian test did not meet the adjusted threshold.

| Factor and outcome | Effect | Error against plain guess¹ | Fields |
|---|---|---:|---:|
| Size, first-year coverage margin at approval-year prices | Lower, ρ −0.87, adjusted p 0.039 | $2,020m vs $2,668m | 16 |
| Size, first-year coverage margin at historical prices | Lower, ρ −0.91, adjusted p 0.033 | $2,069m vs $2,699m | 16 |
| Norway, approval-year oil price and chance of calendar-window coverage at historical prices | not shown, ρ −0.29 | 0.206 vs 0.303 | 76 |
| Norway, all factors and that chance | not shown | 0.210 vs 0.303 | 76 |
| Size, first-year share delivered | not shown, ρ −0.73 | 5.84 vs 6.96 pp | 21 |
| Water depth, same share | not shown, ρ −0.63 | 6.04 vs 7.30 pp | 20 |
| Cost per barrel | not shown, ρ +0.10 | 7.93 vs 7.71 pp | 16 |
| Wells per million barrels | not shown, ρ +0.64 | 7.43 vs 8.17 pp | 14 |
| Host type | not shown | 6.49 vs 6.96 pp | 21 |
| Distance to host | not shown, ρ −0.02 | 12.52 vs 11.14 pp | 9 |
| Years from approval to first production | not shown, ρ −0.23 | 6.84 vs 6.96 pp | 21 |
| Operator experience in basin | not shown, ρ −0.13 | 7.00 vs 6.96 pp | 21 |
| Reservoir age | not shown | 9.95 vs 9.64 pp | 10 |
| Approval-year oil price | not shown, ρ +0.19 | 6.92 vs 6.96 pp | 21 |
| Region | not shown | 6.26 vs 6.96 pp | 21 |
| All factors, first-year share | not shown | 6.36 vs 6.96 pp | 21 |
| All factors, five-year share | not shown | 14.87 vs 16.82 pp | 10 |

## Gaps and regional evidence

**Survivorship bias.** Only approved projects enter the table. Requiring production also excludes unstarted projects. Fields can share hosts and market cycles. These associations cannot establish cause.

**Timing of predictors.** The comparisons are retrospective. The approval-year average price and Norway’s year-end reserve estimate can include information learned after the approval month. The reserve estimate is a size proxy only in the investment sample. The matched developments use promised volumes. Actual startup dates, lead times and reported facilities may also reflect later knowledge. The tests cannot establish what an analyst could have predicted at approval.

- **Norway.** Only two fields had comparable budget and well intensity figures.
- **US Gulf.** Median first-year delivery was 4.1% across 11 developments against Norway’s 11.9% across 10. Only seven Gulf and three Norwegian fields had five years of output matched to promised volumes. Operator filings are needed to separate later phases and final costs.
- **Pooled.** Median delivery reached 7.0% of promised volume in 12 months (21 fields) and 37.2% in 60 (10). The ten-year sample comprised four Gulf fields and no Norwegian fields, too few for a pooled estimate. Charging the budget at approval, 1 of 18 fields covered capital at approval-year prices and none at historical prices after one year. After five years the counts were 4 and 3 of 8.
- **Five regions lack matches.** Link operator approvals, capital costs and reserves to [UK field returns](https://www.nstauthority.co.uk/data-and-insights/data/themes/production/), [Brazilian wells by field](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/producao-de-petroleo-e-gas-natural-por-poco), [West African production starting with Ghana](https://petrocom.gov.gh/production-volume/), [Guyana’s production by development](https://petroleum.gov.gy/charts/) and [Australia’s western field histories](https://wapims.dmp.wa.gov.au/WAPIMS/Search/FieldDetails). Separate phases sharing a host.

## Reading the estimates

¹ Each prediction leaves one field out. Compare mean absolute error with the remaining fields’ median on identical rows. Units are million 2024 USD or percentage points (pp). Probability errors are Brier scores. Predictions must also beat the score from using the other fields’ coverage rate (Brier score 0.217 for Norway’s historical calendar result). Lower is better. ρ is Spearman rank correlation. “Not shown” means that ridge regression fails to beat the guess or the improvement fails the 5% test after 49,999 shuffles and Bonferroni correction across 164 comparisons. Each test requires eight fields.

The [approval comparison](PROMISED_DELIVERED.md) supplies volume bounds, midpoints and startup months. Count joint approvals once. Sum complete months through September 2026 on matching oil or equivalent-barrel bases. The two price scenarios use the first approval year’s average or each year’s real benchmark (WTI and Henry Hub in the Gulf, Brent and European gas in Norway). On the same 64 Norwegian fields, using US benchmarks reduced calendar-window coverage from 45 to 41.

The [rebuild script](../../../scripts/cost/field_success.py) uses [Sodir production histories](https://factmaps.sodir.no/api/rest/services/DataService/Data/FeatureServer/7300) and pinned tables for the 30 December 2026 study. It writes the original tests to `comparisons.csv` and repeats the family with 60 months of Norwegian sales and the same investment cutoff in `comparisons60.csv`. Run with `--check` to verify the price headings and both rows together in the table above, along with the calendar window lengths. The two shuffle schemes use the same correction within each run. Simulated p values can vary with the random draws.

The register and cost groups come from merged [#2955](https://github.com/vamseeachanta/worldenergydata/pull/2955). [#2956](https://github.com/vamseeachanta/worldenergydata/pull/2956) supplies Norwegian fields and investment. All 237 [#2980](https://github.com/vamseeachanta/worldenergydata/pull/2980) projects fall outside upstream fields.

## Continual improvement

Archive approval vintages, rejected proposals, phase costs and sales terms. Test later approval cohorts separately as they mature.
