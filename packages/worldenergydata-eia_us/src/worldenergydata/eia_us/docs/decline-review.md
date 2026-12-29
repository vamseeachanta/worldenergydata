# Independent review of the EIA US decline forecast

All three checks in [#1604](https://github.com/vamseeachanta/worldenergydata/issues/1604)
passed on main at `fcf774de`. The largest remaining error in a fitted well
came from treating four shut-ins as flowing observations. That overstated the
next 120 months by 158,567 bbl (28.85%). Excluding the idle observations while
keeping elapsed time removed that error in this example.

## Derivation and limits

Let `q` be a positive rate in bbl/day, `t` elapsed months and
`D = -q'/q` nominal decline per month. Assume `D(0) = Di > 0` and a constant
dimensionless slope `b = d(1/D)/dt`. Integrating once gives
`1/D = 1/Di + bt`. Integrating `d log(q) = -D dt` from zero to t gives

- **Hyperbolic** for positive b, `log(q/qi) = -log(1 + b Di t)/b`, so
  `q = qi (1 + b Di t)^(-1/b)`.
- **Harmonic** at b = 1, `q = qi/(1 + Di t)`.
- **Exponential** at b = 0, D stays constant and `q = qi exp(-Di t)`.
  This is also the limit since `log(1+x)/x → 1`. Zero decline gives a flat rate.

For continuous time, substituting `u = 1 + b Di t` in the rate integral
gives cumulative production through T, before any switch. With k days per
normalized month the result is `k qi [1 - u(T)^((b-1)/b)] / [Di (1-b)]`
for b other than 0 or 1. At 1 it is `k qi log(1 + Di T)/Di`, at 0 it is
`k qi [1 - exp(-Di T)]/Di`. The unlimited integral diverges for b ≥ 1.

[EIA's AEO 2020 method](https://www.eia.gov/analysis/drilling/curve_analysis/2020/)
describes a 0.8% monthly transition and 30.4-day normalization. Here the monthly
loss is interpreted as effective, so tail retention r = 0.992 and nominal
`L = -log(r)`. This is a modelling choice. For positive b and Di > L, solve
`D(s) = L` to get `s = (1/L - 1/Di)/b`. Continue with `q(s) r^(t-s)`.
Both derivatives at s equal `-L q(s)`. There is no rounding to a whole month
or dependence on forecast length. For Di ≤ L the exponential starts at zero
with decline Di. Pure exponentials keep Di. After the crossing, the tail
gives lower volumes than unrestricted hyperbolic continuation because its
decline stays higher.

[Harmony's decline theory](https://www.ihsenergy.ca/support/documentation_ca/Harmony/content/html_files/reference_material/analysis_method_theory/decline_theory.htm)
discusses nominal and effective decline, boundary-dominated flow and stable
flowing pressure. Both public references were checked on 2026-12-29.
An exponent above one is empirical here. Basin totals may include new wells.
Actual downtime, flow regime, economic recovery and field reserves accuracy
are **not established** by this review.

## Independent forecast calculation

These are constructed wells. The inputs below define their truth. Fit months
0–35 and score only 36–155. Each sample represents the mean rate for a
30.4-day month, so the volume is `30.4 × sum(q[36:156])` bbl. This convention
matches monthly data. Treating instantaneous start rates as monthly means
would bias a continuous declining volume high. No past production enters
the comparison.

For the reference, sum the reduced formulas below through the last integer
month at or before s. From the first subsequent month j, add the geometric
sum `q(s) r^(j-s) (1-r^(156-j))/(1-r)` if j < 156. For example, the harmonic
well switches at `1/L - 12 ≈ 112.49933`, so j = 113. The exponential starts
the forecast at 150 bbl/day. Its volume is
`30.4 × 150 × (1 - 2^(-10))/(1 - 2^(-1/12)) = 81,166.8791` bbl.

All wells start at 1,200 bbl/day. Except where specified, Di = 1/12 per month.

- Exponential, Di = log(2)/12 and b = 0, uses `1200 × 2^(-t/12)`.
  The b = 0.5 case uses `1200 × (24/(24+t))²`. Both fit b in [0, 1].
  The b = 2 case uses `1200 × sqrt(6/(6+t))` with bounds [1.75, 2.25].
- Other fits use the default b bounds [0.5, 3]. The harmonic base is
  `14400/(12+t)`. Replace positions 5, 8, 9 and 20 with NaN for gaps or zero
  for shut-ins. The late observation case uses `1200/(1+t)` with Di = 1 and
  positions 0–11 missing.
- For noise, add independent normal draws to the harmonic history only,
  mean zero, standard deviation 12 bbl/day, NumPy `default_rng(1604)`.
- For a slope change, the harmonic well reaches 400 bbl/day at month 24
  with D = 1/36. Continue at `400 τ/(τ+t-24)` with τ = 18 or 72 months.
  This doubles or halves D at constant rate. Use this new segment for future
  truth and its own crossing `24 + 1/L - τ`.

## Signed errors after correction

Errors are estimate minus truth. Positive volume means reserves would be high
if these barrels were counted, negative means low. Parameter differences
refer to the initial segment. A single true triple across a slope change is
**not established**. Zeros below denote roundoff under 1e-7 in the listed units.

| History | Δqi (bbl/day) | ΔDi (/month) | Δb | Reference bbl | Forecast bbl | Δbbl | Δvolume |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Exponential | +1.05e-5 | +2.83e-9 | +6.83e-8 | 81,166.879 | 81,166.896 | +0.017 | +0.000021% |
| b = 0.5 | 0 | 0 | 0 | 236,081.75 | 236,081.75 | 0 | 0% |
| b = 2 | 0 | 0 | 0 | 1,033,421.90 | 1,033,421.90 | 0 | 0% |
| Harmonic | 0 | 0 | 0 | 549,655.39 | 549,655.39 | 0 | 0% |
| Gaps | 0 | 0 | 0 | 549,655.39 | 549,655.39 | 0 | 0% |
| Shut-ins | 0 | 0 | 0 | 549,655.39 | 549,655.39 | 0 | 0% |
| Late observation | 0 | 0 | 0 | 53,027.97 | 53,027.97 | 0 | 0% |
| Noise | +10.9794 | +0.004939 | +0.05905 | 549,655.39 | 563,800.23 | +14,144.84 | +2.57% |
| Steeper | −19.5789 | −0.012635 | −0.34481 | 354,978.77 | 396,061.50 | +41,082.73 | +11.57% |
| Flatter | +10.8650 | +0.009051 | +0.22268 | 761,066.35 | 637,579.29 | −123,487.07 | −16.23% |

Holding the other parameters fixed, higher qi or b raises future volume,
and higher Di lowers it. The fitted parameters move together, so use the
net volume error. The last three fits scored R² of 0.998095, 0.997324 and
0.998468 respectively. One noise draw establishes no general bias. A change
of slope calls for reviewing the producing regime before extrapolating.

For an independent numerical check on those three fits, write q = qi f(Di,b).
Differentiating the sum of squared residuals with respect to qi gives
`qi = sum(y f)/sum(f²)`. The test minimizes the remaining two-dimensional
objective with Nelder–Mead using powers directly. It checks bounded
three-parameter least squares within 1e-5 relative per parameter and
1e-5 of reference volume. These are numerical tolerances, with no claim
about uncertainty in measured data.

## What changed from main

- Four shut-ins previously raised qi by 71.756 bbl/day, Di by 0.221946/month
  and b by 1.31108. Removing their residuals reduced the forecast from
  708,222.61 to 549,655.39 bbl (−158,567.22). The old fit had an RMSE of
  202.547 bbl/day over 36 calendar months (R² = 0.511954). Scoring that same
  fit only on flowing observations gives 94.035 bbl/day over 32 producing months
  (R² = 0.853854). Refitting on those 32 months gives zero RMSE and R² = 1.
  NaN gaps previously stopped fitting. Both now preserve original positions.
  Supply one slot per month and at least six positive rates. Use Python or
  NumPy integers or floats, zero for shut-ins and numeric NaN for gaps.
  Negative, infinite, masked and nonnumeric observations raise an input error.
  The basin label must be nonblank printable text. Both exponent bounds must
  be finite numbers with `0 ≤ b_min < b_max`. The tenfold initial-rate cap applies
  only when month zero is observed, since 10 × q(12) in the late case is
  just 923.08 bbl/day. Extrapolating back through gaps can be poorly constrained.
  This assumes decline continues during downtime and future months flow.
  Counting idle months as producing in a future schedule would bias reserves high.
- All three custom bounds previously excluded the fixed initial b of 1.5
  and raised a fit error. The midpoint now supplies a feasible guess in that
  case. When there was no forecast its error direction was **not established**.
- A separate rate check sets b = 1e-18 on the exponential fixture.
  `0 ≤ log(q/q_exp) ≤ b(Di t)²/2 < 5e-17` through month 155, from integrating
  `x/(1+x) ≤ x`. Forming `1 + b Di t` rounded to 1. Using `log1p` restores the
  month-12 rate from 1,200 to 600 bbl/day and cuts 4,377,600 to 81,166.88 bbl,
  removing a 4,296,433.12 bbl overestimate. Other previously successful fits
  except shut-ins changed by less than 0.003 bbl.

## Late observations at basin scale

For a separate synthetic basin, set `q(t) = 500000 / (1 + 0.0075 t)²` bbl/day.
Fit months 0–23 with the first 12 slots missing. The terminal switch is at
`s = (1/L − 1/0.015)/0.5`, about month 115.665. For months 24–143, sum the
rates through month 115 and the exponential tail from month 116, then multiply
by 30.4 days. This gives 746,459,301 bbl. The fit at `dd94ed04` forecast
820.854 million bbl, 9.97% high. Scaling the optimizer steps by the Jacobian
gives 746,459,339 bbl, about 38 bbl high. These are rounded results from the
versions below. The test uses relative tolerance 1e-6 to allow for solver variation.

## Checks already passing on main

- **Horizon.** Zero differing samples in the existing 30 comparisons against
  360 months, including horizons on either side of the transition. Each
  reviewed volume also checks all 156 rates against a 276-month request.
- **Failure.** Both injected optimizer failures raise `DeclineFitError`
  with the original cause. Zero unmarked fallbacks. A guess could err either way.
- **Diagnostics.** For residual sum of squares SSE over n fitted rates, use
  `RMSE = sqrt(SSE/n)` and `R² = 1 - SSE/SST`, with SST measured about their mean.
  At Di = 1/200 and b = 1 the immediate exponential forecast differs from
  harmonic history while the fitted harmonic residuals vanish. A decreasing
  fit to rising rates scores below zero. The hand case SSE = 16 and SST = 4
  retains R² = −3. For constant data R² is undefined and the existing convention
  returns 1 for exact agreement and 0 otherwise. Clipping would overstate fit
  quality. Its effect on reserve direction is **not established**.

Reproduce from the repository root with Python 3.12, NumPy 2.3.3 and SciPy
1.17.0. The new tests print the measurements with capture disabled.

```sh
python3.12 -m pytest -q -s --no-cov -p no:cacheprovider tests/unit/eia_us/test*decline*.py
```

## Continual improvement

Repeat the independent volume and residual checks when upgrading the optimizer.
