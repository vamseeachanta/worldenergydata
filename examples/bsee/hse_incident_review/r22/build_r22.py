"""Build HSE2 r2.2 (src.html) from the r2.1 page and the data files: the fixes from the Gemini review of r2.1
(PASS-WITH-FIXES), as listed in ../CHANGES.md. Chrome (head styles, kit script, road map, summary-graphic
geometry) is kept from the r2.1 page given as --template; the article body, the appendix and every chart are
regenerated from the outputs of r21/tables.py and the committed data.

    python examples/bsee/hse_incident_review/r22/build_r22.py --template <r2.1 src.html> --out <src.html> \
        --code-commit <sha>
"""
import argparse, csv, json, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import charts, fig2_split  # noqa: E402

ap = argparse.ArgumentParser(description="Build the HSE2 r2.2 page")
ap.add_argument("--template", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--code-commit", required=True)
args = ap.parse_args()
IN, OUT = args.template, args.out
EX = str(HERE.parent)
D = f"{EX}/output"
OLD_TITLE = "Offshore (US) incidents"
TITLE = "US Offshore Injury Rates and Causes, 2013 to 2024"   # Gemini's first title (owner rule: titles from Gemini)
COMMIT = args.code_commit

WB = "https://www.bsee.gov/stats-facts/offshore-incident-statistics"
SL24 = "https://www.bsee.gov/system/files/2025-09/Performance%20Metrics%20Slides%20FY%202024.pdf"
IDX15 = "https://www.bsee.gov/sites/bsee.gov/files/reports/ocs-perf-meas-charts-cy-2015-1.pdf"
SUM0717 = "https://www.bsee.gov/sites/bsee.gov/files/summary-of-ocs-performance-measures-2007-2017.pdf"
TAB1021 = "https://www.bsee.gov/sites/default/files/2023-02/performance-data-table-2010-2021-10-26-2022.pdf"
FR2006 = "https://www.govinfo.gov/content/pkg/FR-2006-04-17/html/06-3611.htm"
FR2010 = "https://www.govinfo.gov/content/pkg/FR-2010-10-15/html/2010-25665.htm"
MMS5690 = "https://www.bsee.gov/sites/bsee.gov/files/reports/blowout-prevention/ocsincidents1956to1990-pdf.pdf"
GH = f"https://github.com/vamseeachanta/worldenergydata/blob/{COMMIT}/examples/bsee/hse_incident_review"
CODE = f"https://github.com/vamseeachanta/worldenergydata/tree/{COMMIT}/examples/bsee/hse_incident_review"
RUBRIC = f"{GH}/data/mechanism_rubric.md"
METHOD = f"{GH}/README.md#method"
R21 = f"{GH}/README.md#r21-series-extended-to-each-sources-first-public-year"
FATAL = f"{GH}/data/fatal_review.csv"
SOURCES = f"{GH}/data/sources_r21.csv"


def a(url, text):
    return f'<a href="{url}">{text}</a>'


# ---------- data ----------
ann = {int(r["year"]): r for r in csv.DictReader(open(f"{EX}/output/annual_counts.csv"))}
Y13 = list(range(2013, 2025))
hours13 = {y: float(ann[y]["work_hours_million"]) for y in Y13}
ser = {int(r["year"]): r for r in csv.DictReader(open(f"{D}/series_1999_2024.csv"))}
mech = json.load(open(f"{D}/mechanism_counts.json"))
cc = json.load(open(f"{D}/coded_causes.json"))
fatal = list(csv.DictReader(open(f"{EX}/data/fatal_review.csv")))
wr = {y: 0 for y in Y13}; med = dict(wr)
for r in fatal:
    (wr if r["work_related"] == "yes" else med)[int(r["date"][:4])] += int(r["persons"])

bands = [("lost_time_persons", "Lost-time injury", "#0b3d5c"), ("restricted_persons", "Restricted-work injury", "#2BB2A6"),
         ("other_injury_persons", "Other recordable injury", "#9aa8b2")]
vals = {y: [int(ann[y][b]) / hours13[y] for b, _, _ in bands] for y in Y13}
rate = {y: sum(vals[y]) for y in Y13}
lt = {y: vals[y][0] for y in Y13}; rw = {y: vals[y][1] for y in Y13}; orr = {y: vals[y][2] for y in Y13}


def pct(n, d):
    return round(100 * n / d)


def mshare(w, k, m):
    return f"{pct(mech[w][k][m], sum(mech[w][k].values()))} %"


def oshare(w, k):
    return pct(mech[w][k]["other_or_unstated"], sum(mech[w][k].values()))


LT, OR, DE = (mech["2013_2024"][k] for k in ("lost_time", "other_injury", "deaths"))
nLT, nOR, nDE = sum(LT.values()), sum(OR.values()), sum(DE.values())
assert (nLT, nOR, nDE) == (730, 797, 23)
nLT15 = sum(mech["2015_2024"]["lost_time"].values())
NOT_REREAD = 322  # lost-time summaries 2015-2024 outside the seven-definition re-read (README, Method; rubric move table)
assert nLT15 == 540 and NOT_REREAD == nLT15 - 218
dart = {y: float(ser[y]["dart_per_million_hours_excl_covid"]) for y in range(1999, 2025)}
# fix 1 (numbers): the workbook DART-equivalent rate from the exact counts, not from the 3-decimal CSV column,
# so 2014 reads 198 / 126.5 = 1.5652 -> 1.57 (r2.1 printed 1.56 from the pre-rounded 1.565)
wbd = {y: lt[y] + rw[y] for y in Y13}
assert f"{wbd[2014]:.2f}" == "1.57"
hrs = {y: float(ser[y]["work_hours_million"]) for y in range(2007, 2025)}
# fix 1 (numbers): one work-hours basis everywhere, million hours to one decimal; the 2013-2024 hours used for the
# injury rates are the same values as the Figure 1d series
assert all(abs(hrs[y] - hours13[y]) < 1e-9 for y in Y13)
filers = {y: (int(ser[y]["filers"]), float(ser[y]["filers_share_of_boe_pct"])) for y in range(1999, 2011)}
occ = {y: int(ser[y]["occupational_deaths_bsee_purview"]) + int(ser[y]["occupational_deaths_additional"]) for y in range(2010, 2025)}
c13, c13lt = cc["2013_2024_all"], cc["2013_2024_lost_time"]
gap = {y: wbd[y] - dart[y] for y in Y13}
assert max(gap, key=lambda y: abs(gap[y])) == 2022
# the dated fatal events named in "Why it matters" (fix 2, claims), from the hand review file
EV = {r["date"]: (int(r["persons"]), r["basis"]) for r in fatal}
for d, n in (("2013-10-09", 1), ("2019-12-07", 2), ("2019-06-30", 2), ("2013-10-27", 1), ("2022-03-25", 1)):
    assert EV[d][0] == n, d
assert "helicopter" in EV["2013-10-09"][1] and "helicopter" in EV["2019-12-07"][1]
assert "lifeboat" in EV["2019-06-30"][1] and "toppled" in EV["2013-10-27"][1] and "toppled" in EV["2022-03-25"][1]

# ---------- charts ----------
tips = {(y, b): f"{y}, {n.lower()}: {int(ann[y][b]) / hours13[y]:.2f} per million hours ({ann[y][b]} people)" for y in Y13 for b, n, _ in bands}
svg1a = charts.stack("1a", "Figure 1a. Injured people per million hours, offshore (US), 2013 to 2024",
                     "Stacked bars of injured people per million work hours by severity, with the annual total above each bar.",
                     Y13, bands, vals, tips, "Injured people per million hours", [130, 310, 490], lambda t: f"{t:.2f}")
m_all = {y: sum(sum(float(f"{v:.4f}") for v in vals[z]) for z in range(y - 4, y + 1)) / 5 for y in Y13 if y >= 2017}
m_lt = {y: sum(float(f"{vals[z][0]:.4f}") for z in range(y - 4, y + 1)) / 5 for y in Y13 if y >= 2017}
svg1b = charts.lines("1b", "Figure 1b. Five-year mean injury rates, offshore (US), 2017 to 2024",
                     "Lines of the five-year trailing mean of all injuries and of lost-time injuries per million work hours, 2017 to 2024.",
                     Y13, [("mean_all", "All injuries", "#26323a", True, m_all, "Five-year trailing mean of all injuries to {year}: {v:.2f} per million hours"),
                           ("mean_lost_time", "Lost-time injuries", "#0b3d5c", False, m_lt, "Five-year trailing mean of lost-time injuries to {year}: {v:.2f} per million hours")],
                     "Injured people per million hours", [130, 310], 4, 1)
Y99 = list(range(1999, 2025))
svg1c = charts.lines("1c", "Figure 1c. Days-away, restricted or transfer (DART) injury rates, offshore (US), 1999 to 2024",
                     "Lines of the DART rate per million work hours from operators' Form BSEE-0131, 1999 to 2024, broken at 2010, and of lost-time plus restricted-work injuries per million hours from the BSEE incident workbooks, 2013 to 2024.",
                     Y99, [("form_0131", "Form BSEE-0131 DART rate", "#0b3d5c", False, dart,
                            "{year}, Form BSEE-0131 DART rate: {v:.2f} per million hours"),
                           ("workbooks", "Incident workbooks, lost-time plus restricted-work", "#2BB2A6", True, wbd,
                            "{year}, incident workbooks, lost-time plus restricted-work: {v:.2f} per million hours")],
                     "DART cases per million hours", [130, 400], 5, 1, breaks=[(Y99.index(2010), "Form required from 2010")])
assert "2014, incident workbooks, lost-time plus restricted-work: 1.57 per million hours" in svg1c


def static(svg):
    """One-series chart: no legend toggle (house must; the kit would lock its only key)."""
    assert svg.count(' class="ix"') == 1
    return svg.replace(' class="ix" data-kind="stack"', ' class="fg-static"', 1)


Y07 = list(range(2007, 2025))
svg1d = static(charts.stack("1d", "Figure 1d. Work hours, offshore (US), 2007 to 2024",
                            "Bars of total work hours reported on Form BSEE-0131 by year, 2007 to 2024, with a break at 2010 when filing became mandatory.",
                            Y07, [("hours", "Work hours (Form BSEE-0131)", "#0b3d5c")], {y: [hrs[y]] for y in Y07},
                            {(y, "hours"): f"{y}: {hrs[y]:.1f} million work hours" for y in Y07}, "Million work hours", [130],
                            lambda t: f"{t:.1f}", breaks=[(Y07.index(2010), "Form required from 2010")]))


def dn(n):
    return f"{n} death{'' if n == 1 else 's'}"


# Figure 3 split (fix 3): 3a one source, two categories; 3b one source, one series
b3a = [("work_related", "Work-related death", "#0b3d5c"), ("other_recorded", "Medical or non-occupational death", "#9aa8b2")]
t3a = {}
for y in Y13:
    t3a[(y, "work_related")] = f"{y}, work-related: {dn(wr[y])}"
    t3a[(y, "other_recorded")] = f"{y}, medical or non-occupational: {dn(med[y])}"
svg3a = charts.stack("3a", "Figure 3a. Deaths in the BSEE incident workbooks, offshore (US), 2013 to 2024",
                     "Stacked bars of the deaths the BSEE workbook fatality field records each year: work-related deaths and medical or non-occupational deaths, with the recorded total above.",
                     Y13, b3a, {y: [wr[y], med[y]] for y in Y13}, t3a, "Deaths", [130, 330], lambda t: f"{t:.0f}", integer=True,
                     years_before_tot=False, hide_zero_tot=True)
Y10 = list(range(2010, 2025))
svg3b = static(charts.stack("3b", "Figure 3b. Occupational deaths in the BSEE performance slides, offshore (US), 2010 to 2024",
                            "Bars of the occupational deaths BSEE gives each year in its calendar year 2024 performance slides, 2010 to 2024.",
                            Y10, [("occupational_slides", "Occupational deaths, BSEE performance slides", "#2BB2A6")],
                            {y: [occ[y]] for y in Y10}, {(y, "occupational_slides"): f"{y}, occupational deaths in the BSEE performance slides: {dn(occ[y])}" for y in Y10},
                            "Deaths", [130], lambda t: f"{t:.0f}", integer=True, years_before_tot=False, hide_zero_tot=True,
                            ymax=12, step=4))
for s3 in (svg3a, svg3b):
    assert 'data-int="1"' in s3 and not re.search(r'>\d+\.\d+</text></g><text x="0"', s3)
svg2a, _ = fig2_split.svg_a("2013_2024", "2013 to 2024")
svg2b, _ = fig2_split.svg_b("2013_2024", "2013 to 2024")


def figure(fid, svg, notes, hint=None):
    title = re.search(r"<title[^>]*>(.*?)</title>", svg).group(1)
    lis = "".join(f"<li>{n}</li>" for n in notes)
    h = f'<li class="ix-hint">{hint}</li>' if hint else ""
    return (f'<figure class="fg" id="{fid}"><div style="overflow-x:auto">{svg}</div><figcaption><p class="fig-title">{title}</p>'
            f'</figcaption><ol class="fn">{lis}{h}</ol></figure>')


# fix 1 (numbers): one work-hours source line, used verbatim by Figures 1a, 1b, 1d and Appendix A
HRS_SRC = (f"work hours from {a(SUM0717, 'BSEE Summary of Results for OCS Performance Measures 2007-2017')} (2007 to 2017), "
           f"{a(TAB1021, 'BSEE performance data table 2010-2021')} (2018 to 2021) and "
           f"{a(SL24, 'BSEE performance metrics slides, calendar year 2024')}, slide 8 (2022 to 2024), in million hours to one decimal")
SRC_WB = f"{a(WB, 'BSEE Offshore Incident Statistics workbooks')}, fiscal year (FY) 2013 to calendar year (CY) 2024"
READ = "read 3 and 4 Dec 2026"
f1a = figure("figure-1a", svg1a, [
    f"The injury rate was {rate[2013]:.2f} per million hours in 2013 and {rate[2024]:.2f} in 2024; the number above each bar is the annual total. Five-year trailing means are in <a href=\"#figure-1b\">Figure 1b</a>.",
    "Each injured person is counted once, under the most severe category reported for that person: lost-time (days away from work), restricted-work (restricted duty or job transfer), other recordable (medical treatment beyond first aid). The bars stack because the categories do not overlap.",
    "The series starts in 2013, the first year of the row-level incident workbooks on the BSEE Offshore Incident Statistics page.",
    "Work hours are the totals operators report on Form BSEE-0131 (the operator performance-measures form); the incident workbooks cover every reported incident, so a rate is an approximation where an operator did not report hours.",
    f"Source: {SRC_WB}; {HRS_SRC}; {READ}."],
    "Select a legend item to hide or show that series; hover a bar for its value.")
f1b = figure("figure-1b", svg1b, [
    f"Each point is the unweighted mean of the five annual rates to that year: all injuries {m_all[2017]:.2f} (2017) to {m_all[2024]:.2f} (2024); lost-time injuries {m_lt[2017]:.2f} to {m_lt[2024]:.2f}. The yearly rates are in <a href=\"#figure-1a\">Figure 1a</a>.",
    "2017 is the first year with five years of data from 2013.",
    f"Source: {SRC_WB}; {HRS_SRC}; {READ}."],
    "Select a legend item to hide or show that line; hover a point for its value.")
f1c = figure("figure-1c", svg1c, [
    "Form BSEE-0131 DART rate: days-away, restricted or transfer cases reported by operators on their annual form, per million work hours. BSEE publishes the rate per 200,000 hours to two decimals; the values here are those rates multiplied by 5.",
    f"Before 2010 the form was voluntary: {min(f[0] for y, f in filers.items() if y < 2010)} to {max(f[0] for y, f in filers.items() if y < 2010)} operators filed, producing {min(f[1] for y, f in filers.items() if y < 2010):g} % to {max(f[1] for y, f in filers.items() if y < 2010):g} % of OCS oil-equivalent output (1999 to 2009); the line is broken at 2010, when filing became mandatory. BSEE labels the 1999 to 2015 series \"Lost Workday/DART\".",
    "2020 to 2022 exclude the COVID-19 illnesses that operators reported on the form; including them, BSEE gives 2.80 (2020), 4.05 (2021) and 5.00 (2022) per million hours.",
    f"Incident workbooks: lost-time plus restricted-work injured people per million hours, the categories in <a href=\"#figure-1a\">Figure 1a</a> that correspond to DART cases, from the incident reports operators file with BSEE (2013 onward). The two lines differ most in 2022: {dart[2022]:.2f} on the form (COVID-19 illnesses excluded) against {wbd[2022]:.2f} in the workbooks.",
    f"Source: {a(IDX15, 'BSEE OCS Performance Measures 2015 Index Charts')} (1999 to 2009), {a(SL24, 'BSEE performance metrics slides, calendar year 2024')}, slide 13 (2010 to 2024) and {SRC_WB} (2013 to 2024), {READ}."],
    "Select a legend item to hide or show that line; hover a point for its value.")
f1d = figure("figure-1d", svg1d, [
    f"Work hours reported on Form BSEE-0131: {hrs[2007]:.1f} million in 2007, {hrs[2009]:.1f} million in 2009, {hrs[2014]:.1f} million in 2014 (the highest year), {hrs[2020]:.1f} million in 2020 and {hrs[2024]:.1f} million in 2024. The injury rates in Figures 1a and 1b, and the workbook line in Figure 1c, use the same hours.",
    "2007 to 2009 cover the operators that filed the voluntary form (47.2 % to 70.9 % of OCS oil-equivalent output); filing has been required since 2010 (84.5 % in 2010 and 96.1 % or more from 2011 to 2017). BSEE publishes no total hours before 2007.",
    f"Source: {HRS_SRC}; {READ}."])
unclassified = ("four in 2020 whose public release gives no detail, one in 2018 whose summary names the activity (firewater piping and support removal) but not the mechanism, "
                "and a diver in 2024 with whom communication was lost during jetting")
REREAD_NOTE = (f"Transport may be undercounted among lost-time incidents: {NOT_REREAD} of the {nLT15} lost-time summaries from 2015 to 2024 "
               "were not re-read after the transport class was added and keep their six-definition labels (Appendix A).")
f2a = figure("figure-2a", svg2a, [
    f"Struck-by events ({mshare('2013_2024', 'lost_time', 'struck_by')}) and falls ({mshare('2013_2024', 'lost_time', 'fall_slip_trip')}) are the largest groups among the {nLT} lost-time incidents; struck-by events ({mshare('2013_2024', 'other_injury', 'struck_by')}) and caught-between events ({mshare('2013_2024', 'other_injury', 'caught_between')}) among the {nOR} other recordable incidents.",
    f"Classification method: BSEE records no injury mechanism. Each lost-time and other recordable summary was labelled blind by one AI language model against fixed definitions, with second-model checks on samples (Appendix A). {REREAD_NOTE}",
    "Each incident is counted once. Restricted-work incidents (restricted duty or job transfer) are not classified here.",
    f"Other or not stated, shown paler below the rule, covers summaries that state no mechanism or fall outside the six named classes ({LT['other_or_unstated']} lost-time, {OR['other_or_unstated']} other recordable). The 2013 and 2014 summaries are shorter: {oshare('2013_2014', 'lost_time')} % of their lost-time and {oshare('2013_2014', 'other_injury')} % of their other recordable incidents are other or not stated, against {oshare('2015_2024', 'lost_time')} % and {oshare('2015_2024', 'other_injury')} % for 2015 to 2024.",
    f"Source: {a(WB, 'BSEE Offshore Incident Statistics workbooks')}, 2013 to 2024 incidents, read 3 Dec 2026."],
    "Select a legend item to hide or show that panel's bars; hover a bar for its count.")
f2b = figure("figure-2b", svg2b, [
    f"Among the {nDE} work-related deaths, falls or entry into the water account for {DE['fall_slip_trip']}, struck-by events for {DE['struck_by']}, burn, exposure or energy release for {DE['burn_exposure']}, personnel transport for {DE['transport']} (two helicopter crashes) and caught-between events for {DE['caught_between']}; none is strain or overexertion.",
    f"Each of the 30 fatal summaries was read by hand; deaths are counted per person. Work-related deaths exclude the medical and non-occupational deaths recorded in the workbooks (see <a href=\"#s3\">Section 3</a>).",
    f"Other or not stated, shown paler below the rule: {DE['other_or_unstated']} deaths, {unclassified}.",
    f"Source: {a(WB, 'BSEE Offshore Incident Statistics workbooks')}, 2013 to 2024 incidents, read 3 Dec 2026; hand review in {a(FATAL, 'data/fatal_review.csv')}."])
f3a = figure("figure-3a", svg3a, [
    f"The workbook fatality field counts work-related and medical or non-occupational deaths together: {sum(wr.values()) + sum(med.values())} deaths recorded from 2013 to 2024, of which {sum(wr.values())} are work-related; in 2021, {wr[2021] + med[2021]} recorded against {wr[2021]}.",
    "Each death is classed from its incident summary by hand review.",
    "No deaths were recorded in 2023, so that year has no bar.",
    f"Source: {SRC_WB}, {READ}; hand review in {a(FATAL, 'data/fatal_review.csv')}."],
    "Select a legend item to hide or show that series; hover a bar for its value.")
f3b = figure("figure-3b", svg3b, [
    f"Occupational deaths: the sum of deaths under BSEE purview and additional occupational deaths in OCS operations (diving, helicopter and lifeboat incidents, which other federal agencies investigate; three COVID-19 deaths in 2021); non-occupational deaths are excluded. 2010 to 2012 have no public row-level workbook, so this is the only annual count for those years: {occ[2010]}, {occ[2011]} and {occ[2012]}.",
    f"The workbook counts in <a href=\"#figure-3a\">Figure 3a</a> differ in some years: {occ[2013]} here in 2013 against {wr[2013]} work-related in the hand review, {occ[2021]} against {wr[2021]} in 2021 and {occ[2024]} against {wr[2024]} in 2024.",
    f"Source: {a(SL24, 'BSEE performance metrics slides, calendar year 2024')}, slide 12, {READ}."])

# ---------- body ----------
facts = """<section class="intro" aria-label="Key facts">
<h2>Three facts from the public record</h2>
<ul>
<li>Reported US offshore injury rates rose from 2.30 per million work hours in 2013 to 3.19 in 2024 in BSEE workbooks; medical-treatment cases drove most of the rise (0.61 to 1.26), while lost-time rates stayed near 1.00.</li>
<li>Across 730 lost-time incidents (2013 to 2024), struck-by events (23 %) and falls (20 %) led; across 23 work-related deaths, falls or water entry accounted for 6 and struck-by events for 4.</li>
<li>BSEE leaves coded cause fields blank on 74 % of lost-time incidents and includes medical or non-occupational deaths in its fatality count (9 of 32 recorded deaths, 2013 to 2024).</li>
</ul>
</section>
"""
# the Gemini opening facts are used as written; check each number against the data
for got, want in ((f"{rate[2013]:.2f}", "2.30"), (f"{rate[2024]:.2f}", "3.19"), (f"{orr[2013]:.2f}", "0.61"), (f"{orr[2024]:.2f}", "1.26"),
                  (f"{lt[2013]:.2f}", "0.98"), (f"{lt[2024]:.2f}", "1.00"), (str(nLT), "730"), (mshare('2013_2024', 'lost_time', 'struck_by'), "23 %"),
                  (mshare('2013_2024', 'lost_time', 'fall_slip_trip'), "20 %"), (str(nDE), "23"), (str(DE['fall_slip_trip']), "6"), (str(DE['struck_by']), "4"),
                  (str(pct(c13lt['no_coded_cause'], c13lt['incidents'])), "74"), (str(sum(med.values())), "9"), (str(sum(wr.values()) + sum(med.values())), "32")):
    assert got == want, (got, want)
assert orr[2024] - orr[2013] > 0.5 * (rate[2024] - rate[2013])   # "drove most of the rise"

body = f"""
<section class="intro" aria-label="Introduction">
<p>This is Part 2 of the series Learning from failures and incidents. Part 1, released first, counts the public offshore (US) incident record for people, the environment and equipment. In part 2, we investigate how often people are hurt per hour worked, and by what mechanism.</p>
<h2>Why it matters</h2>
<ul>
<li>Work hours reported to BSEE ranged from {min(hrs.values()):.1f} million (2020) to {max(hrs.values()):.1f} million (2014) between 2007 and 2024, so injury counts and injury rates per million hours can move differently.</li>
<li>BSEE records no injury mechanism. One AI language model labelled all {nLT + nOR:,} lost-time and other recordable incident summaries from 2013 to 2024 against fixed definitions, with second-model checks on samples; the 30 fatal summaries were read by hand.</li>
<li>The hand review of the fatal summaries in the BSEE workbooks finds two helicopter crashes (9 Oct 2013, 1 death; 7 Dec 2019, 2 deaths), a lifeboat launch and retrieval test (30 Jun 2019, 2 deaths) a storage tank skid that toppled into the sea with a welder on its walkway (27 Oct 2013, 1 death) and a unit that toppled into the water with a worker tied off to it (25 Mar 2022, 1 death). Strain or overexertion accounts for {mshare('2013_2024', 'lost_time', 'overexertion')} of lost-time incidents and no deaths.</li>
</ul>
</section>

<nav class="toc" aria-label="In this article"><p class="hs-kicker">In this article</p>
<ul>
<li><a href="#s1">1 Injury rates per million hours</a></li>
<li><a href="#s2">2 How people were injured or killed</a></li>
<li><a href="#s3">3 Deaths: work-related and not</a></li>
<li><a href="#s4">4 What the coded causes can and cannot show</a></li>
<li><a href="#s5">5 Conclusions and way forward</a></li>
<li><a href="#road">The Deckhand Chronicles road map</a></li>
<li><a href="#appA">Appendix A. Method and data</a></li>
</ul></nav>

<h2 id="s1">1 Injury rates per million hours</h2>
<p>Injuries are counted per person, each under the most severe category reported: lost-time (days away from work), restricted-work (restricted duty or job transfer) or other recordable (medical treatment beyond first aid). Each count is divided by the work hours operators report to BSEE. <a href="#figure-1a">Figure 1a</a> stacks the three injury rates by year from 2013, the first year of the row-level incident workbooks. <a href="#figure-1b">Figure 1b</a> shows five-year rolling averages: all injuries rose from {m_all[2017]:.2f} per million hours in 2017 to {m_all[2024]:.2f} in 2024; lost-time injuries moved from {m_lt[2017]:.2f} to {m_lt[2024]:.2f}. <a href="#figure-1c">Figure 1c</a> extends the record to 1999 with the operators' DART rate, and <a href="#figure-1d">Figure 1d</a> shows work hours from 2007. Annual deaths are in <a href="#figure-3a">Figures 3a</a> and <a href="#figure-3b">3b</a>.</p>
<ul>
<li>From 2013 to 2024 the injury rate changed by {rate[2024] - rate[2013]:+.2f} per million hours: other recordable injuries {orr[2024] - orr[2013]:+.2f} ({orr[2013]:.2f} to {orr[2024]:.2f}), restricted-work injuries {rw[2024] - rw[2013]:+.2f} ({rw[2013]:.2f} to {rw[2024]:.2f}) and lost-time injuries {lt[2024] - lt[2013]:+.2f} ({lt[2013]:.2f} to {lt[2024]:.2f}). Each change is computed from the unrounded rates.</li>
<li>Whether the rise reflects more harm or fuller reporting of less severe injuries is not established from the public data. Total reported offshore incidents of all types, injuries and non-injury events together, were {int(ann[2013]['incidents']):,} in 2013 ({hours13[2013]:.1f} million hours) and {int(ann[2024]['incidents']):,} in 2024 ({hours13[2024]:.1f} million hours).</li>
<li>Form BSEE-0131 also carries each operator's count of days-away, restricted or transfer (DART) cases. BSEE publishes the DART rate from 1999: {dart[1999]:.2f} per million hours in 1999, {dart[2009]:.2f} in 2009, {dart[2010]:.2f} in 2010 and {dart[2024]:.2f} in 2024 (<a href="#figure-1c">Figure 1c</a>). From 1999 to 2009, only {min(f[0] for y, f in filers.items() if y < 2010)} to {max(f[0] for y, f in filers.items() if y < 2010)} operators filed voluntarily. A 2010 safety rule made filing mandatory, breaking comparability.</li>
<li>For 2013 to 2024 the incident workbooks give the corresponding count, lost-time plus restricted-work injuries per million hours: {wbd[2013]:.2f} in 2013 and {wbd[2024]:.2f} in 2024, against {dart[2013]:.2f} and {dart[2024]:.2f} on Form BSEE-0131. The two series differ most in 2022: {dart[2022]:.2f} on the form (COVID-19 illnesses excluded) against {wbd[2022]:.2f} in the workbooks. They come from different reports: incident reports filed with BSEE, and the operators' annual form.</li>
<li>Work hours were {hrs[2007]:.1f} million in 2007, {hrs[2009]:.1f} million in 2009, {hrs[2014]:.1f} million in 2014 (the highest year), {hrs[2020]:.1f} million in 2020 and {hrs[2024]:.1f} million in 2024 (<a href="#figure-1d">Figure 1d</a>). Before 2010 they cover the voluntary filers only.</li>
</ul>
{f1a}
{f1b}
{f1c}
{f1d}

<h2 id="s2">2 How people were injured or killed</h2>
<p>BSEE records no injury mechanism. One AI language model classified each of the {nLT} lost-time and {nOR} other recordable incident summaries from 2013 to 2024 against fixed mechanism definitions, with second-model checks on samples (<a href="#figure-2a">Figure 2a</a>; definitions and checks in Appendix A). The 30 fatal summaries, with {nDE} work-related deaths in the same years, were read by hand (<a href="#figure-2b">Figure 2b</a>). The classification starts in 2013, the first year of the row-level workbooks, as the injury rates do.</p>
<ul>
<li>Lost-time incidents: struck by an object or load {mshare('2013_2024', 'lost_time', 'struck_by')}, falls, slips and trips {mshare('2013_2024', 'lost_time', 'fall_slip_trip')}, caught or crushed between {mshare('2013_2024', 'lost_time', 'caught_between')}, strain or overexertion {mshare('2013_2024', 'lost_time', 'overexertion')}, burns and exposure {mshare('2013_2024', 'lost_time', 'burn_exposure')}, personnel transfer or transport {mshare('2013_2024', 'lost_time', 'transport')}, other or not stated {mshare('2013_2024', 'lost_time', 'other_or_unstated')}. {REREAD_NOTE}</li>
<li>Other recordable incidents: struck by {mshare('2013_2024', 'other_injury', 'struck_by')}, caught between {mshare('2013_2024', 'other_injury', 'caught_between')}, falls {mshare('2013_2024', 'other_injury', 'fall_slip_trip')}, strain {mshare('2013_2024', 'other_injury', 'overexertion')}, burns and exposure {mshare('2013_2024', 'other_injury', 'burn_exposure')}, transfer or transport {mshare('2013_2024', 'other_injury', 'transport')}; {mshare('2013_2024', 'other_injury', 'other_or_unstated')} are other or not stated.</li>
<li>Deaths: falls or entry into the water {DE['fall_slip_trip']}, struck by an object or load {DE['struck_by']}, burn, exposure or energy release {DE['burn_exposure']}, personnel transport {DE['transport']} (two helicopter crashes), caught between {DE['caught_between']}, other or not stated {DE['other_or_unstated']}.</li>
<li>The 2013 and 2014 summaries state a mechanism less often: {oshare('2013_2014', 'lost_time')} % of their lost-time incidents are other or not stated, against {oshare('2015_2024', 'lost_time')} % from 2015 to 2024. For 2015 to 2024 alone, falls ({mshare('2015_2024', 'lost_time', 'fall_slip_trip')}) and struck-by events ({mshare('2015_2024', 'lost_time', 'struck_by')}) lead the lost-time incidents; for 2013 and 2014, struck-by events ({mshare('2013_2014', 'lost_time', 'struck_by')}) and falls ({mshare('2013_2014', 'lost_time', 'fall_slip_trip')}).</li>
<li>No death from 2013 to 2024 is recorded as strain or overexertion, which accounts for {mshare('2013_2024', 'lost_time', 'overexertion')} of lost-time incidents.</li>
</ul>
{f2a}
{f2b}

<h2 id="s3">3 Deaths: work-related and not</h2>
<p><a href="#figure-3a">Figure 3a</a> shows the deaths in the BSEE incident workbooks from 2013, split into work-related deaths and the medical or non-occupational deaths the fatality field also counts. <a href="#figure-3b">Figure 3b</a> shows the occupational deaths in the BSEE performance slides from 2010, the only annual count for 2010 to 2012.</p>
<ul>
<li>The workbooks record {sum(wr.values()) + sum(med.values())} deaths from 2013 to 2024; {sum(wr.values())} are work-related and {sum(med.values())} are medical or non-occupational (heart attack, illness, found unresponsive in quarters). The fatality field counts both, so 2021 reads {wr[2021] + med[2021]} deaths in the workbook against {wr[2021]} work-related.</li>
<li>For 2010 to 2012 no row-level workbook is public; the BSEE performance slides give {occ[2010]}, {occ[2011]} and {occ[2012]} occupational deaths. Where the two sources overlap, they differ in some years: the slides give {occ[2013]} in 2013 (hand review {wr[2013]}), {occ[2021]} in 2021, including three COVID-19 deaths (hand review {wr[2021]} work-related), and {occ[2024]} in 2024 (hand review {wr[2024]}).</li>
<li>BSEE's summary table on the Offshore Incident Statistics page switched from fiscal to calendar years in 2018. The hand review matches five of the seven years since, differing in 2020 (includes two non-work deaths) and 2024 (two work-related deaths vs one listed).</li>
<li>Work-related deaths per 100 million hours range from 0 (2023) to 8.4 (6 deaths in 71.2 million hours in 2019); because the annual counts are small, a single death changes the rate by 0.8 to 2.0 from 2013 to 2024, so no trend is drawn.</li>
</ul>
{f3a}
{f3b}

<h2 id="s4">4 What the coded causes can and cannot show</h2>
<ul>
<li>BSEE codes nine cause fields, among them equipment failure, human error, slip trip and fall, and weather; {pct(c13['no_coded_cause'], c13['incidents'])} % of the {c13['incidents']:,} incidents from 2013 to 2024 carry none.</li>
<li>Of the {c13lt['incidents']} lost-time incidents, {c13lt['no_coded_cause']} ({pct(c13lt['no_coded_cause'], c13lt['incidents'])} %) carry no coded cause; the coded counts are human error {c13lt['human_error']}, slip trip fall {c13lt['slip_trip_fall']}, equipment failure {c13lt['equipment_failure']}, other cause {c13lt['other_cause']}, weather {c13lt['weather']}, leak {c13lt['leak']}.</li>
<li>More than one cause can be coded on one incident ({c13['multiple']} of {c13['incidents']:,} incidents; {c13lt['multiple']} of {c13lt['incidents']} lost-time incidents). The investigation reports, which this article does not read, give the contributing causes.</li>
</ul>

<h2 id="s5">5 Conclusions and way forward</h2>
<ul>
<li>Reported injury rates in the incident workbooks were {rate[2013]:.2f} per million hours in 2013 and {rate[2024]:.2f} in 2024; most of the change is in other recordable and restricted-work injuries, and the lost-time rate was {lt[2013]:.2f} and {lt[2024]:.2f}. On BSEE's annual operator form, injuries causing missed or restricted work were {dart[1999]:.2f} per million hours in 1999 (voluntary filers) and {dart[2024]:.2f} in 2024; the series breaks at 2010, when filing became mandatory ({dart[2009]:.2f} in 2009, {dart[2010]:.2f} in 2010).</li>
<li>Struck-by events and falls are the largest named mechanisms among lost-time incidents and among work-related deaths from 2013 to 2024; personnel transport ({DE['transport']}) and burn, exposure or energy release ({DE['burn_exposure']}) account for {DE['transport'] + DE['burn_exposure']} of the {nDE} work-related deaths.</li>
<li>Five limits apply:<ul>
<li>The public data does not separate more harm from fuller reporting.</li>
<li>Work hours cover only operators that filed Form BSEE-0131; before 2010, filing was voluntary.</li>
<li>Each series starts where its public source starts: the DART rate in 1999, work hours in 2007, occupational deaths in the BSEE slides in 2010, injury counts, workbook deaths and mechanisms in 2013. The 2010 change in filing is marked on Figures 1c and 1d, and the two death counts are shown separately in Figures 3a and 3b.</li>
<li>{DE['other_or_unstated']} of {nDE} deaths ({pct(DE['other_or_unstated'], nDE)} %), {LT['other_or_unstated']} of {nLT} lost-time incidents ({pct(LT['other_or_unstated'], nLT)} %) and {OR['other_or_unstated']} of {nOR} other recordable incidents ({pct(OR['other_or_unstated'], nOR)} %) fall under other or not stated. The injury mechanisms are model readings checked by a second model on samples, and {NOT_REREAD} lost-time labels predate the transport class; the fatal summaries were read by hand.</li>
<li>Annual death counts are too small to establish a statistical trend.</li>
</ul></li>
<li>Way forward: Part 3 reads equipment failure from the incident summaries and the investigation reports.</li>
</ul>
"""

# fix 3 (house musts): Appendix A as short bullets with links; the detail sits behind the links
appendix = f"""<h2 id="appA">Appendix A. Method and data</h2>
<ul>
<li>DART rate from 1999: {a(IDX15, '2015 Index Charts')}, slide 3 (1999 to 2009), and {a(SL24, 'calendar year 2024 slides')}, slide 13 (2010 to 2024); published per 200,000 hours, multiplied by 5.</li>
<li>Mandatory filing of Form BSEE-0131 from calendar year 2010 data: {a(FR2010, '75 FR 63610')} (2010).</li>
<li>Work hours from 2007: {HRS_SRC}. No total hours are published before 2007.</li>
<li>Injuries, workbook deaths and mechanisms from 2013: 13 {a(WB, 'BSEE incident workbooks')}, 8,102 rows; 144 rows dated late 2012 are dropped.</li>
<li>Occupational deaths from 2010: {a(SL24, 'calendar year 2024 slides')}, slide 12.</li>
<li>Incident reporting rule in force for all series: {a(FR2006, '71 FR 19640')} (2006). Earlier MMS listings ({a(MMS5690, 'OCS Report MMS 92-0058')}) are not tallied.</li>
<li>Rates: injured people per million work hours; five-year means are unweighted means of five annual rates.</li>
<li>Injury mechanisms: one AI model labelled all 1,527 lost-time and other recordable summaries blind against fixed definitions (seven mechanisms in the final set); {NOT_REREAD} of the {nLT15} lost-time labels for 2015 to 2024 predate the transport class. A second model checked random samples (Cohen's kappa 0.75 to 0.91). Details: {a(METHOD, 'method')}, {a(R21, '2013 and 2014 labels')}, {a(RUBRIC, 'definitions and move table')}.</li>
<li>Deaths: all 30 fatal summaries (32 people) read by hand: {a(FATAL, 'data/fatal_review.csv')}.</li>
<li>Source files and checksums: {a(SOURCES, 'data/sources_r21.csv')}. Code, inputs and outputs: {a(CODE, 'worldenergydata, examples/bsee/hse_incident_review')} (commit {COMMIT[:12]}).</li>
</ul>
"""

# ---------- assemble ----------
s = open(IN, encoding="utf-8").read()
s = re.sub(r'<meta name="description" content="[^"]*">',
           '<meta name="description" content="US offshore injury rates and causes from public BSEE records: injury rates per million work hours and injury and death mechanisms (2013 to 2024), with the operators\' DART rate (1999 to 2024), work hours (2007 to 2024) and deaths (2010 to 2024).">', s)
assert s.count(OLD_TITLE) == 3, s.count(OLD_TITLE)  # <title>, h1, road map
s = s.replace(OLD_TITLE, TITLE)
# summary figure: an SVG title and a figcaption (house must)
cap = "Summary. US offshore injury rate, lost-time mechanisms and deaths, 2013 to 2024"
old = '<figure class="sum-graphic" id="summary"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 910 170" role="img" aria-label="'
assert s.count(old) == 1
s = s.replace(old, '<figure class="sum-graphic" id="summary"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 910 170" role="img" aria-labelledby="summary-title" aria-label="')
i = s.index('<g transform="translate(10 10)">', s.index('id="summary"'))
s = s[:i] + f'<title id="summary-title">{cap}</title>' + s[i:]
j = s.index("</svg></figure>", i)
s = s[:j] + f'</svg><figcaption><p class="fig-title">{cap}</p></figcaption></figure>' + s[j + len("</svg></figure>"):]
assert s.count(".fg svg.ix{max-width:100%}") == 1
s = s.replace(".fg svg.ix{max-width:100%}", ".fg svg.ix,.fg svg.fg-static{max-width:100%}")
css = ".tagline{margin:.25rem 0 1.5rem;text-align:center}"
assert s.count(css) == 1
s = s.replace(css, css + '.sum-graphic figcaption{margin:.45em 0 0;font:700 1.05em/1.22 var(--hs-font-ui,"Segoe UI",Helvetica,Arial,sans-serif);color:var(--hs-heading,#0b3d5c);text-align:center}.sum-graphic figcaption .fig-title{margin:0}')
i, j = s.index('<section class="intro" aria-label="Key facts">'), s.index('<section class="rm" id="road"')
s = s[:i] + facts + body + "\n" + s[j:]
i, j = s.index('<h2 id="appA">'), s.index("</main>")
s = s[:i] + appendix + s[j:]
open(OUT, "w", encoding="utf-8").write(s)
print("written", OUT, len(s))
