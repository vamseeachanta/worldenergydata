# Operator 00002 (OPERATOR BETA SYNTHETIC): well screen, 2024-03

Descriptive screen of public monthly production. It ranks wells; it
predicts no production gain.

## Summary

| Item | Value |
| --- | --- |
| Oil wells in extract | 4 |
| Wells screened / excluded | 3 / 1 |
| Wells at or over a threshold | 1 |
| BOEM fields | BSEE:XX001 (3 wells), BSEE:XX002 (1 well) |
| Oil rate at 2024-03 | 23.2 bopd from 4 reporting wells, 3 above zero |
| Oil, 2024-01 to 2024-03 | 2,230 bbl (2 of 12 well-months missing) |
| Operator rank in screen | 2 of 2 (score 0.89, field HHI 0.56) |
| Validation gate | NOT_EVALUATED |

## Production trend vs peers

Peers: 1 oil well of 1 other operator in the same fields (BSEE:XX001, BSEE:XX002). Each well's history is assigned to its operator of record at the cutoff. Rates are calendar-day oil rates from monthly volumes.

| Month | 2024-01 | 2024-02 | 2024-03 |
| --- | --- | --- | --- |
| Operator total, bopd | 30.0 | 20.0 | 23.2 |
| Operator wells reporting | 3 | 3 | 4 |
| Operator wells missing | 1 | 1 | 0 |
| Operator median per well, bopd | 10.0 | 10.0 | 6.6 |
| Peer median per well, bopd | 10.0 | 5.0 | 2.0 |
| Peer wells reporting | 1 | 1 | 1 |

## Idle wells

| Well (API) | Field | Last month with oil | Rate that month | Zero months to cutoff | Idle signal |
| --- | --- | --- | --- | --- | --- |
| 608000000004 | BSEE:XX002 | 2024-01 | 10.0 bopd | 2 | triggered |

## Top wells in the screen

Showing 3 of 3 screened wells. Each signal cell reads: value ≥/< threshold; own value vs peer median, n = peers (rates in bopd, other metrics are fractions). Idle reads: zero months ≥/< threshold months; rate before the zero run.

| Rank | Well (API) | Field | First prod. year | Rate at cutoff | Score | Rate deficit vs peers | Decline excess | Step-change excess | CV excess | Idle months |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | 608000000004 | BSEE:XX002 | 2020 | 0.0 bopd | 1.0 | not evaluated; 0 peers | not evaluated; 0 peers | not evaluated; 0 peers | not evaluated; 0 peers | 2 ≥ 1; prior 10.0 bopd |
| 3 | 608000000002 | BSEE:XX001 | 2020 | 10.0 bopd | 0.0 | 0.00 < 0.40; 10.0 vs 6.0, n=2 | 0.00 < 0.30; 0.00 vs 0.40, n=2 | 0.00 < 0.30; 0.00 vs 0.30, n=2 | 0.00 < 0.20; 0.00 vs 0.36, n=2 | not evaluated; not idle at cutoff |
| 4 | 608000000003 | BSEE:XX001 | 2023 | 10.0 bopd | 0.0 | 0.00 < 0.40; 10.0 vs 6.0, n=2 | 0.00 < 0.30; 0.00 vs 0.40, n=2 | 0.00 < 0.30; 0.00 vs 0.30, n=2 | 0.00 < 0.20; 0.00 vs 0.36, n=2 | not evaluated; not idle at cutoff |

Excluded from the screen: 608000000006 (missing_field_or_vintage).

## What this data cannot tell you

- Whether any work on a well would raise its rate, by how much, or at what cost. The screen predicts no uplift and contains no economics.
- Reservoir pressure, water cut trend, artificial-lift type or well condition. OGOR-A lift codes are not decoded in this repository.
- Whether two operator numbers are one company. Mergers and name changes are not reconciled.
- The operator's full portfolio. Counts cover wells in the supplied extract only.
- How well the ranking finds wells that were later reworked. The validation gate needs documented cases; recall and false-positive rate are not claimed unless the validation gate in the summary reads PASS.
- Public production rates cannot distinguish reservoir depletion from mechanical failure, curtailment or reporting effects; mechanical addressability remains a hypothesis requiring operating evidence.
- Operator of record does not establish working interest or ownership.
- Calendar daily oil rates are not operating-day rates; no lease allocation.
- Correlated signal weights are policy inputs, not calibrated probabilities.
- Field grouping requires a jurisdiction-qualified stable identifier.

## Data sources and dates

- BSEE OGOR-A monthly production by completion (public), https://www.data.bsee.gov/Main/OGOR-A.aspx. Retrieved: not captured.
- ogor_small_sample.csv: 19 rows, production months 2024-01 to 2024-04, SHA-256 a2ee4ab299e15de45fd8560f99aed2ce8790a92ecb34b78cc84859ab355a695e
- Screen cutoff 2024-03, lookback 3 months. Policy: Synthetic arithmetic example in test docstrings, 2026.
- Method: docs/data-sources/onshore/operator-onepager.md. Screen input SHA-256 (policy and extracts): 0000000000000000000000000000000000000000000000000000000000000000
