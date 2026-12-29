"""Print the public field development backtest as Markdown from the repo root."""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import median

from .field_development import METHODS, backtest, forecast, score
from .field_register import load_register

_LABELS = {
    "per_boe": "Median USD/boe",
    "by_type": "Median by predicted type",
    "regression": "Log-linear regression",
}


def _pct(value):
    return "—" if value is None else f"{value:.1%}"


def _best(trials):
    scores = score(trials)
    if not scores["scored"]:
        return "No comparable forecasts"
    errors = {key: scores[key]["median_ape"] for key in METHODS}
    winners = [key for key in errors if errors[key] == min(errors.values())]
    return " and ".join(_LABELS[key] for key in winners) + (
        f" ({min(errors.values()):.1%} median error on {scores['scored']} projects)"
    )


def _performance(label, trials):
    s = score(trials)
    cells = [label, f"{s['scored']}/{s['total']}"]
    for method in METHODS:
        m = s[method]
        cells.append(f"{_pct(m['median_ape'])} / {_pct(m['coverage'])}")
    for method in ("frequency", "nearest"):
        cells.append(" / ".join(map(_pct, s[method])))
    return "| " + " | ".join(cells) + " |"


def _validation(splits):
    yield "| Test | Scored / eligible | USD/boe | By type | Regression | Frequency | Neighbours |"
    yield "|---|---:|---:|---:|---:|---:|---:|"
    for label, trials in splits:
        yield _performance(label, trials)
        yield _performance(
            f"{label} · Over $5bn", [t for t in trials if t.project.cost > 5000]
        )
        yield _performance(
            f"{label} · Tiebacks",
            [t for t in trials if t.project.concept == "subsea_tieback"],
        )
    yield ""
    for label, trials in splits:
        errors = [
            abs(t.project.lead_years - t.forecast.years)
            for t in trials
            if t.forecast
            and t.forecast.years is not None
            and t.project.lead_years is not None
        ]
        if errors:
            unit = "year" if median(errors) == 1 else "years"
            yield f"- {label} median absolute schedule error was {median(errors):g} {unit} (n={len(errors)})."
        for t in trials:
            if not t.forecast:
                yield f"- {label} withheld {t.project.name} because {t.reason}."


def _insights(fields):
    costs = defaultdict(list)
    years = defaultdict(list)
    for p in fields:
        if p.cost and p.volume_mmboe and p.volume_mmboe > 0:
            costs[p.region, p.concept].append(p.cost / p.volume_mmboe)
        if p.lead_years is not None:
            years[p.concept].append(p.lead_years)

    yield "## Cost per recoverable barrel of oil equivalent"
    yield ""
    yield "Each cell includes all eligible cost and volume pairs, even if depth is missing."
    yield "The register includes resource bounds and midpoints. These ratios are indicative."
    yield ""
    yield "| Register region | Development type | Projects | Median 2026 USD/boe |"
    yield "|---|---|---:|---:|"
    for (region, kind), values in sorted(costs.items()):
        yield f"| {region} | {kind} | {len(values)} | {median(values):.2f} |"

    yield ""
    yield "## Sanction and actual columns"
    yield ""
    paired = [p for p in fields if p.sanction and p.actual]
    yield f"Both columns are populated on {len(paired)} projects. Amounts below are in 2026 USD millions."
    yield "An asterisk marks an assumed money year. Changes use unrounded amounts."
    yield ""
    yield "| Project | Sanction column (year) | Actual column (year) | Change |"
    yield "|---|---:|---:|---:|"
    for p in paired:
        cells = [
            f"{m.usd_mm_2026:,.0f} ({m.year}{'*' if m.year_assumed else ''})"
            for m in (p.sanction, p.actual)
        ]
        change = p.actual.usd_mm_2026 / p.sanction.usd_mm_2026 - 1
        yield f"| {p.name} | {cells[0]} | {cells[1]} | {change:+.1%} |"
    yield ""
    yield "Jubilee starts with a first-oil disclosure and lacks a dated actual. Its assumed"
    yield "actual price year precedes that disclosure. Kraken ends with a first-oil revision."
    yield "Balder has no USD sanction. These records cannot establish a final overrun rate."
    yield ""
    yield "## Sanction to first production"
    yield ""
    durations = [v for values in years.values() for v in values]
    yield f"The median was {median(durations):g} years across {len(durations)} register projects."
    yield "This uses first-oil year less sanction year across all scopes, including first gas."
    yield "It excludes 2026 and later starts. Earlier dates can still include plans."
    yield ""
    yield "| Development type | Projects | Median years |"
    yield "|---|---:|---:|"
    for kind, values in sorted(years.items()):
        yield f"| {kind} | {len(values)} | {median(values):g} |"


def report(fields):
    whole = backtest(fields)
    later = backtest(fields, cutoff=2020)
    splits = [("Whole project", whole), ("2020+", later)]
    validation = "\n".join(_validation(splits))
    insights = "\n".join(_insights(fields))
    # The per-boe factors do not depend on the query, only on training data.
    example = forecast(fields, 1500, 300)
    baseline = example.ranges["per_boe"]
    excluded = Counter(p.exclusion for p in fields if p.exclusion)
    reasons = "\n".join(
        f"| {reason[0].upper() + reason[1:]} | {count} |"
        for reason, count in sorted(excluded.items())
    )
    return f"""# Offshore field development from the public register

**Lowest whole-project error** — {_best(whole)}.
**Lowest error for 2020 and later** — {_best(later)}.
The later sample is too small to establish that the regression generalises.
Ballymore is the only scored tieback in either test. Its errors cannot establish
accuracy for other tiebacks.

The full-sample baseline is **{baseline.estimate/300:.2f} USD/boe** with a nominal
80% range of **{baseline.lower/300:.2f}–{baseline.upper/300:.2f} USD/boe**.
At an illustrative 1,500 m and 300 MMboe this gives **{baseline.lower/1000:.2f}–{baseline.upper/1000:.2f}
billion 2026 USD**. The leading concept is `{example.concepts[0]}` and the schedule
proxy is {example.years:g} years (n={example.schedule_count}). These are screening estimates.
This report provides no investment advice.

## Held-out results

Each cost column gives **median absolute percentage error / observed coverage
of the nominal 80% interval**. The last two columns give **top-1 / top-3**
development-type hit rates. All methods use the same scored projects.
Over $5bn uses observed gross cost in 2026 USD. Subgroups can overlap.

{validation}

## What went into the test

The only project input is `data/modules/cost/curated/sanctioned_projects.csv`.
The {len(fields)} rows include {sum(p.sanction is not None for p in fields)} USD sanction entries.
Of {sum(p.cost is not None for p in fields)} usable costs, {len(whole)} also have positive depth and recoverable volume.
The time test fits on {sum(t.project.fid < 2020 and t.project.sanction.year < 2020 for t in whole)} projects with both years before 2020.

| First reason for excluding a cost | Projects |
|---|---:|
{reasons}

- The model table retains the register source and access date. Blank values stay unknown.
  Host classes are inferred from the development type and host description. The concept
  target is the register development type. A tieback retains its receiving host class.
- Only gross offshore point estimates qualify. Project-wide commitments without explicit
  gross wording are flagged as inferred. The table preserves references to shares and
  leases within gross totals. Lease treatment, phase scope and resource definitions vary.
  Register midpoints and resource limits serve as volume proxies throughout.
- The existing escalation calculation uses `sanctioned_project_cost_years.csv` and
  `cost_component_timeseries.csv` beside the register. Statement years take precedence.
  Missing years fall back to sanction year. The 2026 indices are provisional.
- Each outer test removes a project from every calculation. The time test trains on
  sanctions and cost years before 2020 and scores sanctions from 2020. Only earlier
  starts enter its schedule estimate. These are retrospective tests. The register
  cannot establish when every physical input became available.
- The frequency baseline ranks training types by count, breaking ties alphabetically.
  The three nearest projects by Euclidean distance in log depth and log volume vote on the concept.
  Proximity breaks ties and fills the remaining ranks. Only the top choice feeds the
  cost and schedule medians for that type and the regression. The regression fits log cost on log
  depth, log volume and training type indicators. It never sees the held-out type.
- Per-boe cost is the median training ratio times volume. For each method, leave
  each training project out again and rank the absolute log errors on in-range cases.
  Use rank `ceil(0.8 × (n + 1))` to expand and contract the prediction on the log
  scale. The full fit has {example.calibration_count} calibration errors. Cross-fitted
  ranges have no guaranteed coverage. Coordinate ranges cannot ensure joint support.

{insights}

## Reproduce

From the repository root, run `python -m worldenergydata.cost.calibration.field_report`.
Run `python -m worldenergydata.cost.calibration.field_register` to print the project
table as CSV. The model cost column leaves every excluded cost blank. The nominal
columns preserve the original USD millions. Money years marked as assumed use the
sanction year. The derived cost columns use 2026 USD millions.

For a new offshore field, supply metres and million barrels of oil equivalent.
Both inputs must fall within the training ranges. The function names any input
outside its range and returns no forecast for that field.

```python
from worldenergydata.cost.calibration.field_register import load_register
from worldenergydata.cost.calibration.field_development import forecast

projects = load_register()
result = forecast(projects, depth_m=1500, volume_mmboe=300)
print(result.concepts, result.ranges["per_boe"], result.years)
```

## Continual improvement

Collect dated startup confirmations and final gross costs. Repeat the time test
as independent projects accrue, particularly tiebacks and deepwater developments.
"""


if __name__ == "__main__":
    print(report(load_register()), end="")
