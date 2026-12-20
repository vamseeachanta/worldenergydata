# Input sweep · 20 December 2026

**147 of 1,691 candidate public functions returned a finite number or a pass after a NaN or negative input.**
57 did so for NaN and 143 for a negative value; the sets overlap.
The [CSV](input-sweep-2026-12-20.csv) holds 849 findings from 1,570 substitutions.
Two substitutions reversed a verdict: a NaN latitude passed `is_valid_mexico_coordinates` and `is_valid_texas_coordinates`.

The sweep is `scripts/audits/input_sweep.py`, adapted from digitalmodel (digitalmodel #5364).
It reads `src/worldenergydata` and every `packages/*/src/worldenergydata`, takes literal calls from the tests as inputs, and replaces one numeric input at a time with NaN or with a negative value.
It runs offline and opt-in, outside the pull request gate, and it has no tests of its own:

```bash
uv run python scripts/audits/input_sweep.py --workers 8
uv run python scripts/audits/input_sweep.py --module worldenergydata.economics --output /tmp/economics.csv
```

## Coverage

Only 172 functions received a working baseline call. Most public functions here take a DataFrame, a file or a database session, which the sweep cannot build.
The CSV therefore shows functions with scalar, list or dataclass inputs.
It does not establish that the DataFrame aggregations are free of the same defect.
`cost` had no function with a baseline. A sweep of DataFrame inputs needs a separate tool that injects NaN rows into fixture frames.

## Status on 20 December 2026

71 findings in 17 functions are fixed (PRO-74), 89 are marked harmless with a reason, and 689 are open.

| Function | Defect on main | Correction |
|---|---|---|
| `economics.dcf.CashFlowSchedule` | A NaN net flow fell out of both MIRR sums and gave a finite MIRR | Capex, revenue, opex, carbon cost and emissions must be finite |
| `economics.dcf.build_cash_flow_schedule` | Negative production, opex rate, carbon price or emission intensity was accepted | Refused; a negative price stays allowed |
| `economics.field_valuation.economic_life` | A NaN year ended the economic life early | Refused |
| `economics.field_valuation.modified_hyperbolic_rate` | b < 0 returned a rate of 0.0; a NaN terminal decline was ignored | Refused |
| `economics.field_valuation.tax_deductions` | amortisation_years < 1 deducted nothing of the capitalised part | Refused, as is an expensed fraction outside 0 to 1 |
| `fdas.core.financial` NPV, trimmed NPV, MIRR, payback | Trimming dropped a NaN month at either end like a zero month | `FinancialCalculationError` names the entry |
| `fdas.core.financial.validate_cashflow_stream` | A NaN entry was not counted | Counted as an entry and reported in `missing_count` |
| `brazil_anp` PSA government take and `PSARegime` | `max(0.0, NaN)` reported zero profit oil | Refused, as are negative amounts and a share outside 0 to 1 |
| `marine_safety.importers.imo_parser.calculate_severity` | A NaN fatality count gave severity 1 or 2 | Refused; the importer already logs and skips that record |
| `common.decline.hyperbolic_rate` | b < 0 returned a rate of 0.0 | Refused |
| Mexico and Texas coordinate validators | A NaN coordinate passed every bounds check | Reported as missing |

Harmless rows carry their reason: signed cash-flow amounts, period labels the calculation does not read, negative prices and rates that are valid scenario inputs, and a missing water depth that is already counted as unknown.

Open work, in order: the 69 open rows whose effect is `zero`, mostly in `bsee` (44) and `field_development` (12), then the other open rows.
Mark a row harmless only with a reason.
