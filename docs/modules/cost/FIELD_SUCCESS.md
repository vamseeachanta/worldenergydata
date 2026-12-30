No tested factor reliably predicted which approved fields would cover capital costs from discounted sales within five years. Across the US Gulf and Norway, larger fields had larger first-year shortfalls, an association that did not hold up at year five.

| Factor and outcome | Effect | Error against plain guess¹ | Fields |
|---|---|---:|---:|
| Size, first-year NPV at approval prices | Lower, ρ −0.87, adjusted p 0.039 | $2,020m vs $2,668m | 16 |
| Size, first-year NPV at historical prices | Lower, ρ −0.91, adjusted p 0.033 | $2,069m vs $2,699m | 16 |
| Norway, approval oil price and chance of positive five-year NPV at historical prices | not shown, ρ −0.29 | 0.206 vs 0.303 | 76 |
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
| Approval oil price | not shown, ρ +0.19 | 6.92 vs 6.96 pp | 21 |
| Region | not shown | 6.26 vs 6.96 pp | 21 |
| All factors, first-year share | not shown | 6.36 vs 6.96 pp | 21 |
| All factors, five-year share | not shown | 14.87 vs 16.82 pp | 10 |

## Gaps and regional evidence

**Survivorship bias.** Only approved projects enter the table. Requiring production also excludes unstarted projects. Fields can share hosts and market cycles. These associations cannot establish cause.

**Success** means positive net present value (NPV) over the window. Discounted sales exceed investment at an assumed 10% real discount rate. Operating costs, royalties, taxes, abandonment and later revenue remain unknown. This measures early capital recovery.

- **Norway.** With reported investment through the startup calendar year plus four, 58 of 76 fields cleared zero at first approval prices and 53 at historical real prices. No factor reliably predicted either outcome. Median NPVs were +$698m and +$836m respectively. Only two fields had comparable budget and well intensity figures.
- **US Gulf.** No reliable predictor emerged. Median first-year delivery was 4.1% across 11 developments against Norway’s 11.9% across 10. Only seven Gulf and three Norwegian fields had five years of output matched to promised volumes. Operator filings are needed to separate later phases and final costs.
- **Pooled.** Median delivery reached 7.0% of promised volume in 12 months (21 fields), 37.2% in 60 (10) and 75.4% in 120 (4). Samples change with age. Charging the budget at approval, 1 of 18 fields cleared zero at approval prices and none at historical prices after one year. After five years the counts were 4 and 3 of 8. Charging the whole budget upfront makes the dollar result sensitive to scale. Neither region alone showed a reliable size effect.
- **Five regions lack matches.** Link operator approvals, capital costs and reserves to [UK field returns](https://www.nstauthority.co.uk/data-and-insights/data/themes/production/), [Brazilian wells by field](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/producao-de-petroleo-e-gas-natural-por-poco), [West African production starting with Ghana](https://petrocom.gov.gh/production-volume/), [Guyana’s production by development](https://petroleum.gov.gy/charts/) and [Australia’s western field histories](https://wapims.dmp.wa.gov.au/WAPIMS/Search/FieldDetails). Separate phases sharing a host.

## Reading the estimates

¹ Each prediction leaves one field out. Compare mean absolute error with the remaining fields’ median on identical rows. Units are million 2024 USD or percentage points (pp). Probability errors are Brier scores. Predictions must also beat the score from using the other fields’ success rate (0.217 in Norway). Lower is better. ρ is Spearman rank correlation. A factor earns “not shown” if ridge regression fails to beat the guess or the improvement fails the 5% test after 49,999 shuffles and Bonferroni correction across 164 comparisons. Each test requires eight fields.

The [approval comparison](PROMISED_DELIVERED.md) supplies volume bounds, midpoints and startup months. Count joint approvals once. Sum complete months through September 2026 on matching oil or equivalent-barrel bases. The two price scenarios use the first approval year’s average or each year’s real benchmark (WTI and Henry Hub in the Gulf, Brent and European gas in Norway). On the same 64 Norwegian fields, using US benchmarks reduced positive outcomes from 45 to 41.

As of 30 December 2026 the [rebuild script](../../../scripts/cost/field_success.py) reads the open PR tables only from pinned branches. [#2955](https://github.com/vamseeachanta/worldenergydata/pull/2955) supplies the register and cost groups, [#2956](https://github.com/vamseeachanta/worldenergydata/pull/2956) Norwegian fields and investment. All 237 [#2980](https://github.com/vamseeachanta/worldenergydata/pull/2980) projects fall outside upstream fields.

## Continual improvement

Archive approval vintages, rejected proposals, phase costs and sales terms. Test later approval cohorts separately as they mature.
