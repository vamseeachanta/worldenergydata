"""Print the public field development backtest as Markdown from the repo root."""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import median

from ..scope_crosscheck import _number
from .field_development import METHODS, backtest, forecast, score
from .field_register import _ATLANTA_BASIS, Project, load_register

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
    """Render labelled backtest results, including splits with no paired dates."""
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
        metric = f"- {label} median absolute schedule error"
        if errors:
            error = median(errors)
            unit = "year" if error == 1 else "years"
            yield f"{metric} was {error:g} {unit} (n={len(errors)})."
        else:
            yield f"{metric} is unavailable."
        for t in trials:
            if not t.forecast:
                yield f"- {label} withheld {t.project.name} because {t.reason}."


def _insights(fields: list[Project]):
    """Summarise register rows, retaining missing dates and zero sanctions."""
    costs = defaultdict(list)
    years = defaultdict(list)
    for p in fields:
        for key, amount in (("sanction", p.sanction), ("actual", p.actual)):
            if amount is not None:
                _number(amount.usd_mm_2026, key)
                _number(amount.year, f"{key} year", integer=True)
        if (
            p.cost
            and p.volume_mmboe is not None
            and _number(p.volume_mmboe, "volume_mmboe")
        ):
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
    yield f"Both columns are populated on {len(paired)} projects."
    yield "Amounts below are in 2026 USD millions."
    yield "An asterisk marks an assumed money year. Changes compare unrounded column values."
    yield "These columns can include first-oil disclosures and revisions."
    yield "They cannot establish a final overrun rate."
    yield ""
    yield "| Project | Sanction column (year) | Actual column (year) | Change |"
    yield "|---|---:|---:|---:|"
    for p in paired:
        cells = [
            f"{m.usd_mm_2026:,.0f} ({m.year}{'*' if m.year_assumed else ''})"
            for m in (p.sanction, p.actual)
        ]
        denominator = p.sanction.usd_mm_2026
        change = (
            f"{p.actual.usd_mm_2026 / denominator - 1:+.1%}" if denominator > 0 else "—"
        )
        yield f"| {p.name} | {cells[0]} | {cells[1]} | {change} |"
    yield ""
    for p in paired:
        if "first-oil release" in p.basis_text.casefold():
            yield f"- {p.name} uses a first-oil disclosure in the sanction column."
        if "restated at first oil" in p.basis_text.casefold():
            yield f"- {p.name} uses a first-oil revision in the actual column."
        if p.actual.year_assumed and p.actual.year < p.sanction.year:
            yield f"- {p.name} has an assumed actual price year that precedes the sanction column year."
    for p in fields:
        if p.actual and not p.sanction:
            yield f"- {p.name} has an actual or revised cost but no USD sanction."
    yield ""
    yield "## Sanction to first production"
    yield ""
    durations = [v for values in years.values() for v in values]
    if not durations:
        yield "No schedule evidence is available from the register."
        return
    yield f"The median was {median(durations):g} years across {len(durations)} register projects."
    yield "This uses first-oil year less sanction year across all scopes, including first gas."
    yield "It excludes 2026 and later starts. Earlier dates can still include plans."
    yield ""
    yield "| Development type | Projects | Median years |"
    yield "|---|---:|---:|"
    for kind, values in sorted(years.items()):
        yield f"| {kind} | {len(values)} | {median(values):g} |"


def report(fields: list[Project]):
    """Render unique register projects, including empty or incomplete samples."""
    whole = backtest(fields)
    later = backtest(fields, cutoff=2020)
    splits = [("Whole project", whole), ("2020+", later)]
    validation = "\n".join(_validation(splits))
    insights = "\n".join(_insights(fields))
    tiebacks = sorted(
        {
            t.project.name
            for _, trials in splits
            for t in trials
            if t.forecast and t.project.concept == "subsea_tieback"
        }
    )
    if not tiebacks:
        tieback_note = "No tiebacks were scored in either test."
    elif len(tiebacks) == 1:
        tieback_note = (
            f"{tiebacks[0]} is the only scored tieback across both tests. "
            "Its errors cannot establish accuracy for other tiebacks."
        )
    else:
        tieback_note = (
            "The tests scored these distinct tiebacks — " + ", ".join(tiebacks) + "."
        )

    calibration = ""
    try:
        example = forecast(fields, 1500, 300)
    except ValueError as exc:
        illustration = f"No forecast is available at 1,500 m and 300 MMboe ({exc})."
    else:
        baseline = example.ranges["per_boe"]
        concept = example.concepts[0]
        schedule = (
            f"No schedule evidence is available for `{concept}`."
            if example.years is None
            else f"The schedule proxy is {example.years:g} years (n={example.schedule_count})."
        )
        calibration = (
            f"The full fit has {example.calibration_count} calibration errors. "
        )
        illustration = f"""The full-sample baseline is **{baseline.estimate/300:.2f} USD/boe** with a nominal
80% range of **{baseline.lower/300:.2f}–{baseline.upper/300:.2f} USD/boe**.
At an illustrative 1,500 m and 300 MMboe this gives **{baseline.lower/1000:.2f}–{baseline.upper/1000:.2f}
billion 2026 USD**. The leading concept is `{concept}`. {schedule}"""
    training_count = sum(
        t.project.fid is not None
        and t.project.fid < 2020
        and t.project.sanction.year < 2020
        for t in whole
    )
    approval = ""
    if any(p.basis_text == _ATLANTA_BASIS and p.cost for p in fields):
        approval = """- For Atlanta, the gross-cost inference uses [Enauta’s full-field approval](https://api.mziq.com/mzfilemanager/v2/d/58581687-ef6b-4185-99f8-7189e4d08a71/3a656281-59e9-d1f0-6c77-746d7af946c7?origin=1)
  of 22 February 2022, checked 30 December 2026. The approved investment included
  the production unit. The charter option described a separate cost scenario.
"""
    excluded = Counter(p.exclusion for p in fields if p.exclusion)
    reasons = "\n".join(
        f"| {reason[0].upper() + reason[1:]} | {count} |"
        for reason, count in sorted(excluded.items())
    )
    return f"""# Offshore field development from the public register

**Lowest whole-project error** — {_best(whole)}.
**Lowest error for 2020 and later** — {_best(later)}.
The time split alone cannot establish that the regression generalises.
{tieback_note}

{illustration}
This report provides no investment advice.

## Held-out results

Each cost column gives **median absolute percentage error / observed coverage
of the nominal 80% interval**. The last two columns give **top-1 / top-3**
development-type hit rates. All methods use the same scored projects.
Over $5bn uses observed gross cost in 2026 USD. Subgroups can overlap.

{validation}

## What went into the test

The published report uses `data/modules/cost/curated/sanctioned_projects.csv`.
The {len(fields)} rows include {sum(p.sanction is not None for p in fields)} USD sanction entries.
Of {sum(p.cost is not None for p in fields)} usable costs, {len(whole)} also have positive depth and recoverable volume.
The time test fits on {training_count} projects with both years before 2020.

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
{approval}- The existing escalation calculation uses `sanctioned_project_cost_years.csv` and
  `cost_component_timeseries.csv` beside the register. Statement years take precedence.
  Missing statement years fall back to sanction year. The 2026 indices are provisional.
  Other disclosures and index values are taken as supplied in the curated files.
- Each outer test removes a project from every calculation. The time test trains on
  sanctions and cost years before 2020 and scores sanctions from 2020. Only earlier
  starts enter its schedule estimate. Missing sanction years exclude projects from
  both sides of the time split. These are retrospective tests. The register
  cannot establish when every physical input became available.
- The frequency baseline ranks training types by count, breaking ties alphabetically.
  The three nearest projects by Euclidean distance in log depth and log volume vote on the concept.
  Proximity breaks ties and fills the remaining ranks. Only the top choice feeds the
  cost and schedule medians for that type and the regression. The regression fits log cost on log
  depth, log volume and training type indicators. It never sees the held-out type.
- Per-boe cost is the median training ratio times volume. For each method, leave
  each training project out again and rank the absolute log errors on in-range cases.
  Use rank `ceil(0.8 × (n + 1))` to expand and contract the prediction on the log
  scale. {calibration}Cross-fitted
  ranges have no guaranteed coverage. Coordinate ranges cannot ensure joint support.

{insights}

## Reproduce

From the repository root, run `python -m worldenergydata.cost.calibration.field_report`.
Run `python -m worldenergydata.cost.calibration.field_register` to print the project
table as CSV. The model cost column leaves every excluded cost blank. The nominal
columns preserve the original USD millions. Money years marked as assumed use the
sanction year. The derived cost columns use 2026 USD millions.

For a new offshore field, supply metres and million barrels of oil equivalent.
Both inputs must be positive finite real numbers within the training ranges.
Omit `cutoff` for all years or supply a nonnegative whole year. Python and NumPy
numeric scalars are accepted. The function names any input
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
