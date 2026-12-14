"""Build the HSE2 r2.1 article page (src.html) from the r2.0 page: the owner's title, the extended series, the
owner's sentence and the factual pass. The house chrome (head styles, the ix_toggle v2.2 script, the road-map and
summary-graphic markup) is kept from the r2.0 page given as --template; the article body and every chart are
regenerated from the outputs of tables.py and the committed data.

    python examples/bsee/hse_incident_review/r21/build_r21.py --template <r2.0 src.html> --out <src.html> \
        --code-commit <sha>
"""
import argparse, csv, json, re, sys
from html import escape
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import charts, fig2  # noqa: E402

ap = argparse.ArgumentParser(description="Build the HSE2 r2.1 page")
ap.add_argument("--template", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--code-commit", required=True)
args = ap.parse_args()
IN, OUT = args.template, args.out
EX = str(HERE.parent)
D = f"{EX}/output"
TITLE = "Offshore (US) incidents"

WB = "https://www.bsee.gov/stats-facts/offshore-incident-statistics"
SL24 = "https://www.bsee.gov/system/files/2025-09/Performance%20Metrics%20Slides%20FY%202024.pdf"
IDX15 = "https://www.bsee.gov/sites/bsee.gov/files/reports/ocs-perf-meas-charts-cy-2015-1.pdf"
SUM0717 = "https://www.bsee.gov/sites/bsee.gov/files/summary-of-ocs-performance-measures-2007-2017.pdf"
TAB1021 = "https://www.bsee.gov/sites/default/files/2023-02/performance-data-table-2010-2021-10-26-2022.pdf"
FR2006 = "https://www.govinfo.gov/content/pkg/FR-2006-04-17/html/06-3611.htm"
FR2010 = "https://www.govinfo.gov/content/pkg/FR-2010-10-15/html/2010-25665.htm"
MMS5690 = "https://www.bsee.gov/sites/bsee.gov/files/reports/blowout-prevention/ocsincidents1956to1990-pdf.pdf"
CODE = f"https://github.com/vamseeachanta/worldenergydata/tree/{args.code_commit}/examples/bsee/hse_incident_review"
RUBRIC = f"https://github.com/vamseeachanta/worldenergydata/blob/{args.code_commit}/examples/bsee/hse_incident_review/data/mechanism_rubric.md"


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
    t = sum(mech[w][k].values())
    return f"{pct(mech[w][k][m], t)} %"


LT, OR, DE = (mech["2013_2024"][k] for k in ("lost_time", "other_injury", "deaths"))
nLT, nOR, nDE = sum(LT.values()), sum(OR.values()), sum(DE.values())
assert (nLT, nOR, nDE) == (730, 797, 23)
dart = {y: float(ser[y]["dart_per_million_hours_excl_covid"]) for y in range(1999, 2025)}
wbd = {y: float(ser[y]["workbook_lost_time_plus_restricted_per_million_hours"]) for y in Y13}
hrs = {y: float(ser[y]["work_hours_million"]) for y in range(2007, 2025)}
filers = {y: (int(ser[y]["filers"]), float(ser[y]["filers_share_of_boe_pct"])) for y in range(1999, 2011)}
occ = {y: int(ser[y]["occupational_deaths_bsee_purview"]) + int(ser[y]["occupational_deaths_additional"]) for y in range(2010, 2025)}
c13, c13lt = cc["2013_2024_all"], cc["2013_2024_lost_time"]

# ---------- charts ----------
tips = {(y, b): f"{y}, {n.lower()}: {int(ann[y][b]) / hours13[y]:.2f} per million hours ({ann[y][b]} people)" for y in Y13 for b, n, _ in bands}
svg1a = charts.stack("1", "Figure 1a. Injured people per million hours, offshore (US), 2013 to 2024",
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
Y07 = list(range(2007, 2025))
svg1d = charts.stack("1d", "Figure 1d. Work hours, offshore (US), 2007 to 2024",
                     "Bars of total work hours reported on Form BSEE-0131 by year, 2007 to 2024, with a break at 2010 when filing became mandatory.",
                     Y07, [("hours", "Work hours (Form BSEE-0131)", "#0b3d5c")], {y: [hrs[y]] for y in Y07},
                     {(y, "hours"): f"{y}: {hrs[y]:.1f} million work hours" for y in Y07}, "Million work hours", [130],
                     lambda t: f"{t:.1f}", breaks=[(Y07.index(2010), "Form required from 2010")])
Y10 = list(range(2010, 2025))
b3 = [("work_related", "Work-related death", "#0b3d5c"), ("other_recorded", "Medical or non-occupational death", "#9aa8b2"),
      ("occupational_slides", "Occupational death, BSEE slides", "#2BB2A6")]
v3 = {y: ([wr[y], med[y], 0] if y >= 2013 else [0, 0, occ[y]]) for y in Y10}


def dn(n):
    return f"{n} death{'' if n == 1 else 's'}"


t3 = {}
for y in Y10:
    if y >= 2013:
        t3[(y, "work_related")] = f"{y}, work-related: {dn(wr[y])}"
        t3[(y, "other_recorded")] = f"{y}, medical or non-occupational: {dn(med[y])}"
        t3[(y, "occupational_slides")] = f"{y}: not used (hand review from 2013)"
    else:
        t3[(y, "work_related")] = f"{y}: no row-level workbook"
        t3[(y, "other_recorded")] = f"{y}: no row-level workbook"
        t3[(y, "occupational_slides")] = f"{y}, occupational deaths in the BSEE performance slides: {dn(occ[y])}"
svg3 = charts.stack("3", "Figure 3. Deaths recorded by BSEE, offshore (US), 2010 to 2024",
                    "Stacked bars of deaths by year: from 2013, work-related deaths and the medical or non-occupational deaths the BSEE fatality field also counts; for 2010 to 2012, occupational deaths from the BSEE performance slides; a dashed rule marks the change of source.",
                    Y10, b3, v3, t3, "Deaths", [130, 320, 610], lambda t: f"{t:.0f}", integer=True,
                    years_before_tot=False, hide_zero_tot=True, breaks=[(Y10.index(2013), "Hand review of workbooks from 2013")])
svg2, title2 = fig2.svg(mech["2013_2024"], "2013 to 2024")


def figure(fid, svg, notes, hint):
    title = re.search(r"<title[^>]*>(.*?)</title>", svg).group(1)
    lis = "".join(f"<li>{n}</li>" for n in notes)
    return (f'<figure class="fg" id="{fid}"><div style="overflow-x:auto">{svg}</div><figcaption><p class="fig-title">{title}</p>'
            f'</figcaption><ol class="fn">{lis}<li class="ix-hint">{hint}</li></ol></figure>')


SRC_WB = f"Source: {a(WB, 'BSEE Offshore Incident Statistics workbooks')}, fiscal year (FY) 2013 to calendar year (CY) 2024"
SRC_HRS = a(SL24, "BSEE performance measures (work hours)")
f1a = figure("figure-1", svg1a, [
    f"The injury rate was {rate[2013]:.2f} per million hours in 2013 and {rate[2024]:.2f} in 2024; the number above each bar is the annual total. Five-year trailing means are in <a href=\"#figure-1b\">Figure 1b</a>.",
    "Each injured person is counted once, under the most severe category reported for that person: lost-time (days away from work), restricted-work (restricted duty or job transfer), other recordable (medical treatment beyond first aid). The bars stack because the categories do not overlap.",
    "The series starts in 2013, the first year of the row-level incident workbooks on the BSEE Offshore Incident Statistics page.",
    "Work hours are the totals operators report on Form BSEE-0131 (the operator performance-measures form); the incident workbooks cover every reported incident, so a rate is an approximation where an operator did not report hours.",
    f"{SRC_WB}, and {SRC_HRS}, read 3 Dec 2026."],
    "Select a legend item to hide or show that series; hover a bar for its value.")
f1b = figure("figure-1b", svg1b, [
    f"Each point is the unweighted mean of the five annual rates to that year: all injuries {m_all[2017]:.2f} (2017) to {m_all[2024]:.2f} (2024); lost-time injuries {m_lt[2017]:.2f} to {m_lt[2024]:.2f}. The yearly rates are in <a href=\"#figure-1\">Figure 1a</a>.",
    "2017 is the first year with five years of data from 2013.",
    f"{SRC_WB}, and {SRC_HRS}, read 3 Dec 2026."],
    "Select a legend item to hide or show that line; hover a point for its value.")
f1c = figure("figure-1c", svg1c, [
    "Form BSEE-0131 DART rate: days-away, restricted or transfer cases reported by operators on their annual form, per million work hours. BSEE publishes the rate per 200,000 hours to two decimals; the values here are those rates multiplied by 5.",
    f"Before 2010 the form was voluntary: {min(f[0] for y, f in filers.items() if y < 2010)} to {max(f[0] for y, f in filers.items() if y < 2010)} operators filed, producing {min(f[1] for y, f in filers.items() if y < 2010):g} % to {max(f[1] for y, f in filers.items() if y < 2010):g} % of OCS oil-equivalent output (1999 to 2009); the line is broken at 2010, when filing became mandatory. BSEE labels the 1999 to 2015 series \"Lost Workday/DART\".",
    "2020 to 2022 exclude the COVID-19 illnesses that operators reported on the form; including them, BSEE gives 2.80 (2020), 4.05 (2021) and 5.00 (2022) per million hours.",
    "Incident workbooks: lost-time plus restricted-work injured people per million hours, the categories in <a href=\"#figure-1\">Figure 1a</a> that correspond to DART cases, from the incident reports operators file with BSEE (2013 onward).",
    f"Source: {a(IDX15, 'BSEE OCS Performance Measures 2015 Index Charts')} (1999 to 2009), {a(SL24, 'BSEE performance metrics slides, calendar year 2024')} (2010 to 2024) and {a(WB, 'BSEE Offshore Incident Statistics workbooks')} (2013 to 2024), read 3 and 4 Dec 2026."],
    "Select a legend item to hide or show that line; hover a point for its value.")
f1d = figure("figure-1d", svg1d, [
    f"Work hours reported on Form BSEE-0131: {hrs[2007]:.1f} million in 2007, {hrs[2009]:.1f} million in 2009, {hrs[2014]:.1f} million in 2014 (the highest year), {hrs[2020]:.1f} million in 2020 and {hrs[2024]:.1f} million in 2024.",
    "2007 to 2009 cover the operators that filed the voluntary form (47.2 % to 70.9 % of OCS oil-equivalent output); filing has been required since 2010 (84.5 % in 2010 and 96.1 % or more from 2011 to 2017). BSEE publishes no total hours before 2007.",
    f"Source: {a(SUM0717, 'BSEE Summary of Results for OCS Performance Measures 2007-2017')} (2007 to 2017), {a(TAB1021, 'BSEE performance data table 2010-2021')} (2018 to 2021) and {a(SL24, 'BSEE performance metrics slides, calendar year 2024')}, slide 8 (2022 to 2024), read 3 and 4 Dec 2026."],
    "Select the legend item to hide or show the bars; hover a bar for its value.")
unclassified = ("four in 2020 whose public release gives no detail, one in 2018 whose summary names the activity (firewater piping and support removal) but not the mechanism, "
                "and a diver in 2024 with whom communication was lost during jetting")
f2 = figure("figure-2", svg2, [
    f"Struck-by events ({mshare('2013_2024', 'lost_time', 'struck_by')}) and falls ({mshare('2013_2024', 'lost_time', 'fall_slip_trip')}) are the largest groups among the {nLT} lost-time incidents. Among the {nDE} work-related deaths, falls or entry into the water account for {DE['fall_slip_trip']} and struck-by events for {DE['struck_by']}; {DE['other_or_unstated']} are other or not stated. Strain or overexertion accounts for {mshare('2013_2024', 'lost_time', 'overexertion')} of lost-time incidents and no deaths.",
    f"Classification method: BSEE records no injury mechanism. Each lost-time and other recordable summary was labelled blind by one AI language model against fixed definitions, with second-model checks on samples (Appendix A). Each fatal summary was reviewed by hand.",
    "Lost-time and other recordable incidents are counted once each; deaths are counted per person. Restricted-work incidents (restricted duty or job transfer) are not classified here. Work-related deaths exclude the medical and non-occupational deaths recorded in the workbooks (see <a href=\"#s3\">Section 3</a>).",
    f"Other or not stated, shown paler below the rule, covers summaries that state no mechanism or fall outside the six named classes ({OR['other_or_unstated']} other recordable, {LT['other_or_unstated']} lost-time) and {DE['other_or_unstated']} deaths: {unclassified}. The 2013 and 2014 summaries are shorter: 39 % of their lost-time and 38 % of their other recordable incidents are other or not stated, against 11 % and 26 % for 2015 to 2024.",
    f"Source: {a(WB, 'BSEE Offshore Incident Statistics workbooks')}, 2013 to 2024 incidents, read 3 Dec 2026."],
    "Select a legend item to hide or show that panel's bars; hover a bar for its count.")
f3 = figure("figure-3", svg3, [
    f"From 2013, work-related deaths exclude the medical and non-occupational deaths that the workbook fatality field also counts: {sum(wr.values()) + sum(med.values())} deaths recorded against {sum(wr.values())} work-related from 2013 to 2024; in 2021, {wr[2021] + med[2021]} recorded against {wr[2021]}.",
    f"2010 to 2012 have no public row-level workbook. Their bars are the occupational deaths in the BSEE performance slides: {occ[2010]}, {occ[2011]} and {occ[2012]}, the sum of deaths under BSEE purview and additional occupational deaths in OCS operations (diving, helicopter and lifeboat incidents, which other federal agencies investigate); non-occupational deaths are excluded. The dashed rule marks the change of source.",
    "No deaths were recorded in 2023, so that year has no bar.",
    f"Source: {a(SL24, 'BSEE performance metrics slides, calendar year 2024')}, slide 12 (2010 to 2012), and {a(WB, 'BSEE Offshore Incident Statistics workbooks')}, FY2013 to CY2024 (2013 to 2024), read 3 and 4 Dec 2026."],
    "Select a legend item to hide or show that series; hover a bar for its value.")

# ---------- body ----------
d_lt, d_rw, d_or = (round(x[2024], 2) - round(x[2013], 2) for x in (lt, rw, orr))
facts = f"""<section class="intro" aria-label="Key facts">
<h2>Three facts from the public record</h2>
<ul>
<li>Reported offshore (US) injuries per million work hours were {rate[2013]:.2f} in 2013 and {rate[2024]:.2f} in 2024 in the BSEE incident workbooks; other recordable injuries (medical treatment beyond first aid) went from {orr[2013]:.2f} to {orr[2024]:.2f} and lost-time injuries from {lt[2013]:.2f} to {lt[2024]:.2f}. On Form BSEE-0131, the operators' own days-away, restricted or transfer (DART) rate was {dart[1999]:.2f} per million hours in 1999 (voluntary filers) and {dart[2024]:.2f} in 2024.</li>
<li>In Bureau of Safety and Environmental Enforcement (BSEE) incident summaries from 2013 to 2024, struck-by events ({LT['struck_by']}, {mshare('2013_2024', 'lost_time', 'struck_by')}) and falls ({LT['fall_slip_trip']}, {mshare('2013_2024', 'lost_time', 'fall_slip_trip')}) are the largest groups among the {nLT} lost-time incidents; among the {nDE} work-related deaths, falls or entry into the water account for {DE['fall_slip_trip']} and struck-by events for {DE['struck_by']} ({DE['other_or_unstated']} have other or unstated mechanisms).</li>
<li>BSEE leaves its coded cause fields blank on {pct(c13lt['no_coded_cause'], c13lt['incidents'])} % of lost-time incidents (2013 to 2024), and its fatality field counts work-related and medical or non-occupational deaths together ({sum(wr.values()) + sum(med.values())} recorded from 2013 to 2024, of which {sum(wr.values())} are work-related); every fatal, lost-time and other recordable summary was read directly.</li>
</ul>
</section>

<section class="intro" aria-label="Introduction">
<p>This is Part 2 of the series Learning from failures and incidents. Part 1, released first, counts the public offshore (US) incident record for people, the environment and equipment. In part 2, we investigate how often people are hurt per hour worked, and by what mechanism.</p>
<h2>Why it matters</h2>
<ul>
<li>Work hours reported to BSEE ranged from {min(hrs.values()):.1f} million (2020) to {max(hrs.values()):.1f} million (2014) between 2007 and 2024, so injury counts and injury rates per million hours can move differently.</li>
<li>BSEE records no injury mechanism; the mechanisms here were read from all {nLT + nOR:,} lost-time and other recordable incident summaries from 2013 to 2024.</li>
<li>The fatal record includes two helicopter crashes, a lifeboat launch and retrieval test and a unit toppling into the water; strain or overexertion accounts for {mshare('2013_2024', 'lost_time', 'overexertion')} of lost-time incidents and no deaths.</li>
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
<p>Injuries are counted per person, each under the most severe category reported: lost-time (days away from work), restricted-work (restricted duty or job transfer) or other recordable (medical treatment beyond first aid). Each count is divided by the work hours operators report to BSEE. <a href="#figure-1">Figure 1a</a> stacks the three injury rates by year from 2013, the first year of the row-level incident workbooks. <a href="#figure-1b">Figure 1b</a> plots the five-year trailing means of all injuries ({m_all[2017]:.2f} in 2017 to {m_all[2024]:.2f} in 2024) and of lost-time injuries ({m_lt[2017]:.2f} to {m_lt[2024]:.2f}). <a href="#figure-1c">Figure 1c</a> extends the record to 1999 with the operators' DART rate, and <a href="#figure-1d">Figure 1d</a> shows work hours from 2007. Annual deaths are in <a href="#figure-3">Figure 3</a>.</p>
<ul>
<li>From 2013 to 2024 the injury rate changed by {round(rate[2024], 2) - round(rate[2013], 2):+.2f} per million hours: other recordable injuries {d_or:+.2f} ({orr[2013]:.2f} to {orr[2024]:.2f}), restricted-work injuries {d_rw:+.2f} ({rw[2013]:.2f} to {rw[2024]:.2f}) and lost-time injuries {d_lt:+.2f} ({lt[2013]:.2f} to {lt[2024]:.2f}).</li>
<li>Whether the rise reflects more harm or fuller reporting of less severe injuries is not established from the public data. Total reported offshore incidents of all types, injuries and non-injury events together, were {int(ann[2016]['incidents']):,} in 2016 ({hours13[2016]:.1f} million hours) and {int(ann[2024]['incidents']):,} in 2024 ({hours13[2024]:.1f} million hours).</li>
<li>Form BSEE-0131 also carries each operator's count of days-away, restricted or transfer (DART) cases. BSEE publishes the DART rate from 1999: {dart[1999]:.2f} per million hours in 1999, {dart[2009]:.2f} in 2009, {dart[2010]:.2f} in 2010 and {dart[2024]:.2f} in 2024 (<a href="#figure-1c">Figure 1c</a>). The 1999 to 2009 values cover voluntary filers only ({min(f[0] for y, f in filers.items() if y < 2010)} to {max(f[0] for y, f in filers.items() if y < 2010)} operators), so the series is broken at 2010, when filing became mandatory under the 2010 safety and environmental management systems rule.</li>
<li>For 2013 to 2024 the incident workbooks give the corresponding count, lost-time plus restricted-work injuries per million hours: {wbd[2013]:.2f} in 2013 and {wbd[2024]:.2f} in 2024, against {dart[2013]:.2f} and {dart[2024]:.2f} on Form BSEE-0131. The two series come from different reports: incident reports filed with BSEE, and the operators' annual form.</li>
<li>Work hours were {hrs[2007]:.1f} million in 2007, {hrs[2009]:.1f} million in 2009, {hrs[2014]:.1f} million in 2014 (the highest year), {hrs[2020]:.1f} million in 2020 and {hrs[2024]:.1f} million in 2024 (<a href="#figure-1d">Figure 1d</a>). Before 2010 they cover the voluntary filers only.</li>
</ul>
{f1a}
{f1b}
{f1c}
{f1d}

<h2 id="s2">2 How people were injured or killed</h2>
<p>BSEE records no injury mechanism. One AI language model classified each of the {nLT} lost-time and {nOR} other recordable incident summaries from 2013 to 2024 into seven mechanisms (definitions and checks in Appendix A); the {nDE} work-related deaths in the same years were reviewed by hand (<a href="#figure-2">Figure 2</a>). The classification starts in 2013, the first year of the row-level workbooks, as the injury rates do.</p>
<ul>
<li>Lost-time incidents: struck by an object or load {mshare('2013_2024', 'lost_time', 'struck_by')}, falls, slips and trips {mshare('2013_2024', 'lost_time', 'fall_slip_trip')}, caught or crushed between {mshare('2013_2024', 'lost_time', 'caught_between')}, strain or overexertion {mshare('2013_2024', 'lost_time', 'overexertion')}, burns and exposure {mshare('2013_2024', 'lost_time', 'burn_exposure')}, personnel transfer or transport {mshare('2013_2024', 'lost_time', 'transport')}, other or not stated {mshare('2013_2024', 'lost_time', 'other_or_unstated')}.</li>
<li>Other recordable incidents: struck by {mshare('2013_2024', 'other_injury', 'struck_by')}, caught between {mshare('2013_2024', 'other_injury', 'caught_between')}, falls {mshare('2013_2024', 'other_injury', 'fall_slip_trip')}, strain {mshare('2013_2024', 'other_injury', 'overexertion')}, burns and exposure {mshare('2013_2024', 'other_injury', 'burn_exposure')}, transfer or transport {mshare('2013_2024', 'other_injury', 'transport')}; {mshare('2013_2024', 'other_injury', 'other_or_unstated')} are other or not stated.</li>
<li>Deaths: falls or entry into the water {DE['fall_slip_trip']}, struck by an object or load {DE['struck_by']}, burn, exposure or energy release {DE['burn_exposure']}, personnel transport {DE['transport']} (two helicopter crashes), caught between {DE['caught_between']}, other or not stated {DE['other_or_unstated']}.</li>
<li>The 2013 and 2014 summaries state a mechanism less often: 39 % of their lost-time incidents are other or not stated, against 11 % from 2015 to 2024. For 2015 to 2024 alone, falls ({mshare('2015_2024', 'lost_time', 'fall_slip_trip')}) and struck-by events ({mshare('2015_2024', 'lost_time', 'struck_by')}) lead the lost-time incidents; for 2013 and 2014, struck-by events ({mshare('2013_2014', 'lost_time', 'struck_by')}) and falls ({mshare('2013_2014', 'lost_time', 'fall_slip_trip')}).</li>
<li>No death from 2013 to 2024 is recorded as strain or overexertion, which accounts for {mshare('2013_2024', 'lost_time', 'overexertion')} of lost-time incidents.</li>
</ul>
{f2}

<h2 id="s3">3 Deaths: work-related and not</h2>
<p><a href="#figure-3">Figure 3</a> shows deaths by year from 2010: occupational deaths from the BSEE performance slides for 2010 to 2012, and from 2013 the work-related deaths and the medical or non-occupational deaths the BSEE fatality field also counts.</p>
<ul>
<li>The workbooks record {sum(wr.values()) + sum(med.values())} deaths from 2013 to 2024; {sum(wr.values())} are work-related and {sum(med.values())} are medical or non-occupational (heart attack, illness, found unresponsive in quarters). The fatality field counts both, so 2021 reads {wr[2021] + med[2021]} deaths in the workbook against {wr[2021]} work-related.</li>
<li>For 2010 to 2012 no row-level workbook is public; the BSEE performance slides give {occ[2010]}, {occ[2011]} and {occ[2012]} occupational deaths. Where the two sources overlap, they differ in some years: the slides give {occ[2013]} in 2013 (hand review {wr[2013]}), {occ[2021]} in 2021, including three COVID-19 deaths (hand review {wr[2021]} work-related), and {occ[2024]} in 2024 (hand review {wr[2024]}).</li>
<li>The BSEE Offshore Incident Statistics summary table gives fatalities by fiscal year (FY, October to September) for 2007 to 2017 and by calendar year (CY) from 2018; the hand review matches it in CY2018, 2019, 2021, 2022 and 2023, counts 2 work-related deaths where the table lists 1 in 2024, and the table lists 6 deaths for 2020, equal to the 4 work-related and 2 non-occupational deaths in the 2020 workbook.</li>
<li>Work-related deaths per 100 million hours range from 0 (2023) to 8.4 (6 deaths in 71.2 million hours in 2019); because the annual counts are small, a single death changes the rate by 0.8 to 2.0 from 2013 to 2024, so no trend is drawn.</li>
</ul>
{f3}

<h2 id="s4">4 What the coded causes can and cannot show</h2>
<ul>
<li>BSEE codes nine cause fields, among them equipment failure, human error, slip trip and fall, and weather; {pct(c13['no_coded_cause'], c13['incidents'])} % of the {c13['incidents']:,} incidents from 2013 to 2024 carry none.</li>
<li>Of the {c13lt['incidents']} lost-time incidents, {c13lt['no_coded_cause']} ({pct(c13lt['no_coded_cause'], c13lt['incidents'])} %) carry no coded cause; the coded counts are human error {c13lt['human_error']}, slip trip fall {c13lt['slip_trip_fall']}, equipment failure {c13lt['equipment_failure']}, other cause {c13lt['other_cause']}, weather {c13lt['weather']}, leak {c13lt['leak']}.</li>
<li>More than one cause can be coded on one incident ({c13['multiple']} of {c13['incidents']:,} incidents; {c13lt['multiple']} of {c13lt['incidents']} lost-time incidents). The investigation reports, which this article does not read, give the contributing causes.</li>
</ul>

<h2 id="s5">5 Conclusions and way forward</h2>
<ul>
<li>Reported injury rates in the incident workbooks were {rate[2013]:.2f} per million hours in 2013 and {rate[2024]:.2f} in 2024; most of the change is in other recordable and restricted-work injuries, and the lost-time rate was {lt[2013]:.2f} and {lt[2024]:.2f}. The operators' DART rate on Form BSEE-0131 was {dart[1999]:.2f} per million hours in 1999 (voluntary filers) and {dart[2024]:.2f} in 2024.</li>
<li>Struck-by events and falls are the largest named mechanisms among lost-time incidents and among work-related deaths from 2013 to 2024; personnel transport and energy release account for {DE['transport'] + DE['burn_exposure']} of the {nDE} work-related deaths.</li>
<li>Five limits apply:<ul>
<li>The public data does not separate more harm from fuller reporting.</li>
<li>Work hours cover only operators that filed Form BSEE-0131; before 2010, filing was voluntary.</li>
<li>Each series starts where its public source starts: the DART rate in 1999, work hours in 2007, deaths in 2010, injury counts and mechanisms in 2013. The changes of source or definition are marked on Figures 1c, 1d and 3 and are not joined.</li>
<li>{DE['other_or_unstated']} of {nDE} deaths ({pct(DE['other_or_unstated'], nDE)} %), {LT['other_or_unstated']} of {nLT} lost-time incidents ({pct(LT['other_or_unstated'], nLT)} %) and {OR['other_or_unstated']} of {nOR} other recordable incidents ({pct(OR['other_or_unstated'], nOR)} %) fall under other or not stated, and the injury mechanisms are model readings checked by a second model on samples (deaths were reviewed by hand).</li>
<li>Annual death counts are too small to establish a statistical trend.</li>
</ul></li>
<li>Way forward: Part 3 reads equipment failure from the incident summaries and the investigation reports.</li>
</ul>
"""

appendix = f"""<h2 id="appA">Appendix A. Method and data</h2>
<ul>
<li>Series and first years. Each series starts at the earliest year its public source supports:<ul>
<li>DART rate, 1999: {a(IDX15, 'BSEE OCS Performance Measures 2015 Index Charts')} (June 2016), slide 3, for 1999 to 2009, and the {a(SL24, 'BSEE performance metrics slides, calendar year 2024')}, slide 13, for 2010 to 2024 (rates per 200,000 hours, read from the data labels; the 2010 to 2015 values agree in both decks). Form MMS-131, now BSEE-0131, was a voluntary survey until the {a(FR2010, '2010 safety and environmental management systems rule (75 FR 63610)')} required annual filing, first on 31 March 2011 with calendar year 2010 data. 1999 is the first year BSEE charts.</li>
<li>Work hours, 2007: {a(SUM0717, 'BSEE Summary of Results for OCS Performance Measures 2007-2017')} (2007 to 2017, exact hours), {a(TAB1021, 'BSEE performance data table 2010-2021')} (2018 to 2021) and the calendar year 2024 slides, slide 8 (2022 to 2024, millions to one decimal). The 2015 index charts give filer counts and the filers' share of OCS output from 1999, but no hours before 2007.</li>
<li>Injury counts, rates and mechanisms, 2013: 13 BSEE incident workbooks, fiscal years 2013 to 2017, the fourth quarter of calendar year 2017 and calendar years 2018 to 2024, 8,102 rows, read 3 Dec 2026 from the {a(WB, 'BSEE Offshore Incident Statistics page')}. The FY2013 workbook is the earliest row-level file on that page. Every row is assigned to a calendar year by its incident date; the 144 rows dated October to December 2012 fall outside the period and are dropped. Injury and fatality counts before FY2013 appear on that page only as category totals by fiscal year from FY2007.</li>
<li>Deaths, 2010: the calendar year 2024 slides, slide 12, for 2010 to 2012 (occupational deaths under BSEE purview plus additional occupational deaths); the hand review of the workbooks from 2013. The FY2007 to FY2009 fatality counts on the BSEE Offshore Incident Statistics page carry footnote markers that could not be read reliably, so they are not used. MMS reports list fatal incidents from 1956 ({a(MMS5690, 'OCS Report MMS 92-0058, 1956 to 1990')}) as individual events, not as annual counts; they are not tallied here.</li>
<li>Reporting rule: the {a(FR2006, 'incident reporting rule of 17 April 2006 (71 FR 19640)')}, effective 17 July 2006, replaced the requirement to report serious injuries with reports of every injury causing one or more days away from work or on restricted work or job transfer. All the incident series used here postdate it; earlier MMS incident records follow the older rule and are not joined to them.</li>
</ul></li>
<li>Rates: injured people per million work hours; the five-year trailing mean is the unweighted mean of the five annual rates (the stated year and the four preceding years). DART rates published per 200,000 hours are multiplied by 5.</li>
<li>Classification method, 2015 to 2024: one model first labelled all 540 lost-time summaries blind against six fixed definitions (no transport class). On those first-reading labels, two readings of the same 60 summaries by the same model agreed on 58 (Cohen's kappa 0.96), and a second model labelling a random 30 blind agreed on 25 (kappa 0.79), with the disagreements mostly where the summary states no mechanism. Every lost-time summary first labelled fall or other or not stated (218 of 540) was then re-read blind against all seven definitions, adding personnel transfer or transport, and 52 moved on that re-read; the other 322 lost-time summaries were not re-read and keep their first-reading labels, so a few of them could be transport under the seven definitions (a person struck during a personnel transfer, for example). A second model labelled all 52 moved summaries blind, agreeing on 28 (including all 17 moves to transport) and disputing 24; a third model read those 24 blind, and the majority of the three seven-definition readings (the re-read, the second model and the third model) settled each one: 17 returned to their first-reading label, 2 kept the re-read label and 5 settled on another named mechanism (35 of the 52 differ from the first reading). All 646 other recordable summaries were labelled blind once against the seven definitions; the second model agreed on 27 of a random 30 (kappa 0.87). Both rubrics and the move table are in {a(RUBRIC, 'data/mechanism_rubric.md')}.</li>
<li>Classification method, 2013 and 2014: all 190 lost-time and 151 other recordable summaries were labelled blind once by one model against the seven definitions. A second model labelled a random 30 of each blind and agreed on 24 of 30 lost-time labels (kappa 0.75) and 28 of 30 other recordable labels (kappa 0.91). All the models read the same definitions, so agreement shows the definitions are applied consistently, not that a terse summary is read correctly.</li>
<li>Worked example (8 Jan 2019, lost-time): "While using a swing rope to transfer from the M/V to the facility, the IP lost his grip and fell into water." (M/V: motor vessel; IP: injured person.) The person fell, but during a personnel transfer between vessel and facility, and the definitions place any injury during a transfer under personnel transfer or transport. Under the first six-mechanism reading, which had no transport class, it was labelled a fall.</li>
<li>Deaths: hand review of all 30 fatal incident summaries from 2013 to 2024, 32 people, classed work-related or medical and non-occupational, and by mechanism.</li>
<li>Code, inputs and outputs: {a(CODE, 'worldenergydata, examples/bsee/hse_incident_review')} (commit {args.code_commit[:12]}).</li>
</ul>
"""

# ---------- assemble ----------
s = open(IN, encoding="utf-8").read()
old = "Offshore (US) injuries and deaths: rates and mechanisms, 2013 to 2024"
assert s.count(old) == 3, s.count(old)  # <title>, h1, road map
s = s.replace(f"<title>{old}</title>", f"<title>{TITLE}</title>")
s = s.replace(f"Part 2: {old} (this article).", f"Part 2: {TITLE} (this article).")
s = s.replace(old, TITLE)
s = re.sub(r'<meta name="description" content="[^"]*">',
           '<meta name="description" content="Offshore (US) incidents from public BSEE records: injury rates per million work hours (2013 to 2024), the operators\' DART rate (1999 to 2024), work hours (2007 to 2024), deaths (2010 to 2024) and injury and death mechanisms (2013 to 2024).">', s)
# summary graphic, tile 2 and the aria label
s = s.replace("245 of 540</text>", f"{LT['fall_slip_trip'] + LT['struck_by']} of {nLT}</text>")
s = s.replace(">lost-time incidents from 2015 to 2024</text>", ">lost-time incidents from 2013 to 2024</text>")
s = s.replace("245 of 540 lost-time incidents from 2015 to 2024 were falls or struck-by injuries",
              f"{LT['fall_slip_trip'] + LT['struck_by']} of {nLT} lost-time incidents from 2013 to 2024 were falls or struck-by injuries")
i, j = s.index('<section class="intro" aria-label="Key facts">'), s.index('<section class="rm" id="road"')
s = s[:i] + facts + "\n" + s[j:]
i, j = s.index('<h2 id="appA">'), s.index("</main>")
s = s[:i] + appendix + s[j:]
open(OUT, "w", encoding="utf-8").write(s)
print("written", OUT, len(s))
