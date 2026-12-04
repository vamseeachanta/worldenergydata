"""Render the Part 3 annual charts from the saved completion series."""

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[2] / "packages/worldenergydata-bsee/src"))
from worldenergydata.bsee.series import BANDS, make_figure
from worldenergydata.bsee.series import write_figures as write_series_figures
from worldenergydata.bsee.series.charts import MEASURE_COLORS

ALL = "All water depths"
CUTOFF = "Hollow markers show partial 2026 through 23 November 2026. Means end in 2025."
BAR_CUTOFF = "Hollow bars show partial 2026 through 23 November 2026."
MEAN_CUTOFF = "Partial 2026 through 23 November 2026 enters no mean. Means end in 2025."
YEARLY_CUTOFF = "Hollow markers show partial 2026 through 23 November 2026."
WELLS = "Wells first drilled per year"
WITH_APPROVAL = "With an initial completion approval"
WITHOUT_APPROVAL = "Without one by the file date"
APPROVAL_YEAR = "Calendar year of approval"
SPUD_YEAR = "Calendar year of first drilling (spud year)"
PERMITS = "Approved permits per year"
SHARE = "Share of drilled wells (%)"
INITIAL = "Initial completion"
OTHER = "Other completion work"
RECOMPLETION = "Recompletion"
EXPLORATORY = "Exploratory wells"
DEVELOPMENT = "Development wells"
SHARE_NOTE = (
    "Each well counts in its first spud year. The numerator counts wells with an initial "
    "completion approval by the file date. Recent cohorts have shorter follow up. A blank "
    "shows that no wells of this type were first drilled in that band and year."
)


def specifications():
    """Declare the article order, identities, axes and denominators separately from drawing."""
    figures = []

    def add(
        number,
        title,
        ylabel,
        xlabel,
        measure,
        metrics,
        note,
        *,
        bands=False,
        appendix=False,
        cutoff=CUTOFF,
        **options,
    ):
        series = [
            (f"{metric}|{band}", band if bands and not appendix else label)
            for metric, label in metrics
            for band in (BANDS if bands else (ALL,))
        ]
        fig = make_figure(
            number,
            title,
            ylabel,
            measure,
            series,
            note + " " + cutoff,
            by_depth=bands and not appendix,
            **options,
        )
        fig["xlabel"] = xlabel
        if measure == "share_of_drilled_wells":
            fig["empty_denominator_label"] = "No wells first drilled"
        if appendix:
            fig.update(role="appendix", layout="4x1_shared_x", panel_by="depth_band")
            del fig["interactive"]
            # Owner r5.7.1: every chart interactive; the panels give values on hover.
            fig["hover"] = True
            if measure == "approvals_per_well":
                fig["empty_denominator_label"] = "No January standing wells"
        figures.append(fig)

    initial = ("initial", INITIAL)
    other = ("other", OTHER)
    recompletion = ("recompletion", RECOMPLETION)
    approval = "approvals_per_year"
    add(
        "1A",
        "Completion approvals across all water depths",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [initial, other],
        "Each approved permit counts once. Solid lines show initial completion "
        "(INITCOMP). Dashed lines show other completion work without a change of zone.",
        # Owner r5.7.1 note 1: four legend entries, one per line type.
        legend="split",
    )
    # Owner r5.7.1 notes 2, 3 and 5: a depth figure with more than four line types
    # becomes one figure of yearly values and one of 5 year trailing means.
    initcomp = "Each approved completion permit carrying INITCOMP counts once."
    add(
        "1B",
        "Initial completion approvals by water depth, yearly",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [initial],
        initcomp + " Figure 1C shows the 5 year trailing means.",
        bands=True,
        cutoff=YEARLY_CUTOFF,
        means=False,
        # Owner note N3: the depth chart keeps its own 500 axis (peak 429).
        own_scale=True,
    )
    add(
        "1C",
        "Initial completion approvals by water depth, 5 year means",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [initial],
        initcomp + " Each line is the 5 year trailing mean of the yearly values in "
        "Figure 1B.",
        bands=True,
        cutoff=MEAN_CUTOFF,
        annual=False,
        # As N3 for 1B: the initial depth means keep their own axis (peak 301.6).
        own_scale=True,
    )
    other_note = (
        "Each approved permit for other completion work without a change of zone "
        "counts once."
    )
    add(
        "1D",
        "Other completion approvals by water depth, yearly",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [other],
        other_note + " Figure 1E shows the 5 year trailing means.",
        bands=True,
        cutoff=YEARLY_CUTOFF,
        means=False,
    )
    add(
        "1E",
        "Other completion approvals by water depth, 5 year means",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [other],
        other_note + " Each line is the 5 year trailing mean of the yearly values in "
        "Figure 1D.",
        bands=True,
        cutoff=MEAN_CUTOFF,
        annual=False,
    )
    add(
        "1F",
        "Initial and other completion approvals per year",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [initial, other],
        "All water depths. Each approved permit counts once, so the two segments add to "
        "all completion "
        "approvals without a change of zone. Figure 1A shows the same counts as lines.",
        cutoff=BAR_CUTOFF,
        kind="stacked_bar",
    )
    zone = "Each approved permit classed as a change of zone counts once."
    add(
        "2A",
        "Recompletion approvals across all water depths",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [recompletion],
        zone,
    )
    add(
        "2B",
        "Recompletion approvals by water depth, yearly",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [recompletion],
        zone + " Figure 2C shows the 5 year trailing means.",
        bands=True,
        cutoff=YEARLY_CUTOFF,
        means=False,
    )
    add(
        "2C",
        "Recompletion approvals by water depth, 5 year means",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [recompletion],
        zone + " Each line is the 5 year trailing mean of the yearly values in "
        "Figure 2B.",
        bands=True,
        cutoff=MEAN_CUTOFF,
        annual=False,
    )
    add(
        "2D",
        "Recompletion approvals stacked by water depth",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [recompletion],
        zone + " Every counted permit has a depth band, so the bands add to the "
        "all depth count in Figure 2A.",
        bands=True,
        cutoff=BAR_CUTOFF,
        kind="stacked_bar",
    )
    wells = "share_of_drilled_wells"
    exploration = ("exploratory_share", EXPLORATORY)
    development = ("development_share", DEVELOPMENT)
    add(
        "3A",
        "Percentage of drilled wells with an initial completion approval",
        SHARE,
        SPUD_YEAR,
        wells,
        [exploration, development],
        "All water depths. Solid lines show exploratory wells. Dashed lines "
        "show development wells. " + SHARE_NOTE,
    )
    add(
        "3B",
        "Exploratory wells with an initial approval by water depth",
        SHARE,
        SPUD_YEAR,
        wells,
        [exploration],
        # r5.8: eight line types exceed the owner's limit of four, and Figure 3F
        # already draws these means, so 3B shows yearly values only, like 3C.
        SHARE_NOTE + " Figure 3F shows the trend in each band.",
        bands=True,
        cutoff=YEARLY_CUTOFF,
        means=False,
    )
    add(
        "3C",
        "Development wells with an initial approval by water depth",
        SHARE,
        SPUD_YEAR,
        wells,
        [development],
        SHARE_NOTE + " Figure 3F shows the trend in each band.",
        bands=True,
        cutoff="Hollow markers show partial 2026 through 23 November 2026.",
        means=False,
    )
    drilled = (
        "Each well counts once in its first spud year, including wells with an "
        "unresolved depth. The lower segment counts wells with an initial "
        "completion approval by the file date; the two segments add to the wells "
        "first drilled. Recent cohorts have shorter follow up."
    )
    for number, cohort, title in (
        (
            "3D",
            "exploratory",
            "Exploratory wells first drilled across all water depths",
        ),
        (
            "3E",
            "development",
            "Development wells first drilled across all water depths",
        ),
    ):
        add(
            number,
            title,
            WELLS,
            SPUD_YEAR,
            "wells_first_drilled_per_year",
            [
                (f"{cohort}_with_initial", WITH_APPROVAL),
                (f"{cohort}_without_initial", WITHOUT_APPROVAL),
            ],
            drilled,
            cutoff=BAR_CUTOFF,
            kind="stacked_bar",
        )
    cohorts = (
        ("exploratory_share", "Exploratory"),
        ("development_share", "Development"),
    )
    means = make_figure(
        "3F",
        "Five year mean percentages by water depth",
        SHARE,
        wells,
        [
            (f"{metric}|{band}", f"{name}, {band}")
            for metric, name in cohorts
            for band in BANDS
        ],
        "Each line is the 5 year trailing mean of the annual shares in Figures 3B and "
        "3C. Solid lines show exploratory wells. Broken lines, one pattern per band, "
        "show development wells. "
        + SHARE_NOTE
        + " "
        + MEAN_CUTOFF
        + " Select a legend entry in the interactive chart to switch that series "
        "off or on.",
        annual=False,
        bands=[*BANDS, *BANDS],
        # Eight series in one panel: four categorical colours, one per band, solid
        # for exploratory wells and a distinct dash pattern for each development band.
        colors=[*MEASURE_COLORS[:4], *MEASURE_COLORS[:4]],
        dashed=dict(
            zip(
                (f"development_share|{band}" for band in BANDS),
                ("10 6", "1 7", "12 5 2 5", "4 4"),
            )
        ),
    )
    means.update(xlabel=SPUD_YEAR, empty_denominator_label="No wells first drilled")
    figures.append(means)
    add(
        "E3",
        "Completion approvals per January standing well",
        "Approved permits per January well",
        APPROVAL_YEAR,
        "approvals_per_well",
        [("approvals_per_well", "Completion approvals")],
        "The denominator is the number of wells standing on 1 January. The numerator includes "
        "approvals for wells first drilled later in the year. An empty denominator gives a blank.",
        bands=True,
        appendix=True,
    )
    add(
        "E4",
        "Other completion approvals with perforation flags",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [
            ("modify_perforations", "Modify Perforations"),
            ("reperforation", "Reperforation"),
        ],
        "Flags are counted on permits for other completion work without a change of zone. "
        "A permit may carry both flags.",
        bands=True,
        appendix=True,
    )
    add(
        "E5",
        "Completion approvals stacked by water depth",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [("completion_approvals", "Completion approvals")],
        "These are the numerators of Figure E3: initial and other completion approvals "
        "in each band. No counted approval lacks a band, so each bar equals the bar "
        "in Figure 1F.",
        bands=True,
        cutoff=BAR_CUTOFF,
        kind="stacked_bar",
    )
    add(
        "E6",
        "Perforation flags on other completion approvals",
        PERMITS,
        APPROVAL_YEAR,
        approval,
        [
            ("modify_perforations", "Modify Perforations"),
            ("reperforation", "Reperforation"),
        ],
        "Each bar counts the permits carrying one flag, summed over the four bands of "
        "Figure E4. A permit may carry both flags, so the two bars do not add to a "
        "permit count.",
        cutoff=BAR_CUTOFF,
        kind="grouped_bar",
    )
    return figures


def write_figures(output):
    figures = specifications()
    # Saved CSVs may include all-depth observations beyond the plotted groups.
    selected = {key for fig in figures for key in fig["groups"]}
    metrics = {key.split("|")[0] for key in selected}
    with (output / "annual_trends.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if (
                row["group"] != f"{row['metric']}|{row['band']}"
                or row["metric"] not in metrics
                or row["band"] not in (ALL, *BANDS)
            ):
                raise ValueError(f"Invalid COMP series identity: {row['group']}")
    write_series_figures(output, figures, xlabel=APPROVAL_YEAR)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "output/yearly")
    write_figures(parser.parse_args().out)
