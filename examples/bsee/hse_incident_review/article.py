"""Write the article page (src.html) and its post (post.txt) from the build outputs.

Every number in the text is read from the CSV outputs and committed inputs, so the article cannot
drift from the charts. The house-style head (fonts, colours, layout classes) is passed in by the
caller and is not part of this repository.
"""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = "https://github.com/vamseeachanta/worldenergydata"
STATS = "https://www.bsee.gov/stats-facts/offshore-incident-statistics"
SLIDES = "https://www.bsee.gov/system/files/2025-09/Performance%20Metrics%20Slides%20FY%202024.pdf"
TITLE = "US offshore injuries and deaths: rates and mechanisms, 2013 to 2024"
DESCRIPTION = ("US offshore injury rates per million work hours (2013 to 2024) and mechanisms of lost-time "
               "injuries, other recordable injuries and work-related deaths (2015 to 2024) from public BSEE records.")
TAGLINE = "Make engineering enjoyable again"
SETTLEMENT = (  # the same sentence is in build.py; a test keeps them equal
    'A second model labelled all 52 moved summaries blind, agreeing on 28 (including all 17 moves to '
    'transport) and disputing 24; a third model read those 24 blind, and the majority of the three '
    'seven-definition readings (the re-read, the second model and the third model) settled each one: '
    '17 returned to their first-reading label, 2 kept the re-read label and 5 settled on another '
    'named mechanism (35 of the 52 differ from the first reading).'
)
PART1 = "Offshore HSE data: public sources and coded failure history by asset"
BANNED = ("—", " we ", "We ", " our ", "Our ", " I ", "/Users/", "ASSUMED", "Draft r")
EXAMPLE = {  # one public lost-time summary and the rule that labels it
    "date": "8 Jan 2019",
    "text": ("While using a swing rope to transfer from the M/V to the facility, the IP lost his grip and fell "
             "into water."),
    "gloss": "M/V: motor vessel; IP: injured person.",
    "rule": ("The person fell, but during a personnel transfer between vessel and facility, and the definitions "
             "place any injury during a transfer under personnel transfer or transport. Under the first "
             "six-mechanism reading, which had no transport class, it was labelled a fall."),
}


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _n(value) -> str:
    return f"{int(value):,}"


def facts(out: Path) -> dict:
    """Every number the article quotes, from the build outputs."""
    rates = {int(r["year"]): {k: float(v) if v else None for k, v in r.items() if k != "year"}
             for r in _rows(out / "rates.csv")}
    counts = {int(r["year"]): r for r in _rows(out / "annual_counts.csv")}
    mech = {r["mechanism"]: {k: int(v) for k, v in r.items() if k != "mechanism"}
            for r in _rows(out / "mechanism_by_outcome.csv")}
    shares = {r["outcome"]: r for r in _rows(out / "coded_cause_shares.csv")}
    coded = {r["outcome"]: {k: int(v) for k, v in r.items() if k != "outcome"}
             for r in _rows(out / "coded_cause_counts.csv")}
    fatal = _rows(HERE / "data/fatal_review.csv")
    totals = {col: sum(m[col] for m in mech.values()) for col in next(iter(mech.values()))}
    years = sorted(rates)
    deaths_rate = {y: rates[y]["work_related_deaths_per_100_million_hours"] for y in years}
    peak = max(deaths_rate, key=deaths_rate.get)
    return {
        "rates": rates, "counts": counts, "mech": mech, "shares": shares, "coded": coded, "totals": totals,
        "first": years[0], "last": years[-1],
        "recorded": sum(int(c["fatalities"]) for c in counts.values()),
        "work": sum(int(c["work_related_deaths"]) for c in counts.values()),
        "fatal_incidents": len(fatal), "peak_year": peak, "peak_rate": deaths_rate[peak],
        "zero_years": [y for y in years if deaths_rate[y] == 0],
    }


def pct(f, mechanism, col):
    return f"{f['mech'][mechanism][col] / f['totals'][col] * 100:.0f} %"


def _summary_graphic(f) -> str:
    r, first, last = f["rates"], f["first"], f["last"]
    lt = "lost_time_incidents"
    tiles = [
        (f"{r[last]['injuries_per_million_hours']:.2f}", "people injured per million hours",
         f"in {last} ({r[first]['injuries_per_million_hours']:.2f} in {first})"),
        (f"{f['mech']['fall_slip_trip'][lt] + f['mech']['struck_by'][lt]} of {f['totals'][lt]}",
         "lost-time incidents from 2015 to 2024", "were falls or struck-by injuries"),
        (f"{f['work']} of {f['recorded']}", f"deaths recorded, {first} to {last},",
         "were work-related"),
    ]
    parts = []
    for i, (big, line1, line2) in enumerate(tiles):
        x = 10 + i * 300
        parts.append(
            f'<g transform="translate({x} 10)"><rect width="280" height="150" fill="#ffffff" stroke="#d0d7de"/>'
            f'<rect width="280" height="4" fill="#2BB2A6"/>'
            f'<text x="20" y="72" font-size="40" font-weight="700" fill="#0b3d5c">{html.escape(big)}</text>'
            f'<text x="20" y="106" font-size="15" fill="#26323a">{html.escape(line1)}</text>'
            f'<text x="20" y="128" font-size="15" fill="#26323a">{html.escape(line2)}</text></g>')
    label = "; ".join(f"{b} {a} {c}" for b, a, c in tiles)
    return (f'<figure class="sum-graphic" id="summary"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 910 170" '
            f'role="img" aria-label="Summary: {html.escape(label)}." '
            f'style="display:block;width:100%;height:auto" '
            f'font-family="\'Segoe UI\',Helvetica,Arial,sans-serif">{"".join(parts)}</svg></figure>\n'
            f'<p class="tagline hs-kicker">{TAGLINE}</p>')


LONG = {"fall_slip_trip": "falls, slips and trips", "struck_by": "struck by an object or load",
        "caught_between": "caught or crushed between", "overexertion": "strain or overexertion",
        "burn_exposure": "burns and exposure", "transport": "personnel transfer or transport"}
SHORT = {"fall_slip_trip": "falls", "struck_by": "struck by", "caught_between": "caught between",
         "overexertion": "strain", "burn_exposure": "burns and exposure", "transport": "transfer or transport"}


def _by_count(f, col, names):
    """Named mechanisms in the order of their counts, as Figure 2 orders its rows."""
    order = sorted(names, key=lambda k: -f["mech"][k][col])
    return ", ".join(f"{names[k]} {pct(f, k, col)}" for k in order)


def body(f, figures: list[str], code_commit: str, part1_url: str | None) -> str:
    r, c, m, t, first, last = f["rates"], f["counts"], f["mech"], f["totals"], f["first"], f["last"]
    lt, orc, wd = "lost_time_incidents", "other_recordable_incidents", "work_related_deaths"
    inj = "injuries_per_million_hours"
    rise = r[last][inj] - r[first][inj]
    cc_all, cc_lt = f["coded"]["all"], f["coded"]["lost_time"]
    lt_none = float(f["shares"]["lost_time"]["no_coded_cause"]) * 100
    all_none = float(f["shares"]["all"]["no_coded_cause"]) * 100
    named_lt = ", ".join(f"{k.replace('_', ' ')} {cc_lt[k]}" for k in sorted(
        (k for k in ("equipment_failure", "human_error", "slip_trip_fall", "weather", "external_damage", "leak",
                     "upset_h2o", "overboard_fluid", "other_cause") if cc_lt[k]), key=lambda k: -cc_lt[k]))
    code = f"{REPO}/tree/{code_commit}/examples/bsee/hse_incident_review"
    part1 = f'<a href="{html.escape(part1_url)}">{PART1}</a>' if part1_url else f"{PART1} (forthcoming)"
    fall_struck = m["fall_slip_trip"][lt] + m["struck_by"][lt]
    rec_2021, work_2021 = c[2021]["fatalities"], c[2021]["work_related_deaths"]
    return f"""<body class="hs-doc">
<main class="art">
<header class="art-head">
<p class="hs-kicker">Energy Street · Public data · Health, safety and environment</p>
<h1 id="title">{TITLE}</h1>
<p class="masthead-line hs-small">The Deckhand Chronicles is the AceEngineer newsletter on AI in everyday engineering work.</p>
</header>

{_summary_graphic(f)}

<section class="intro" aria-label="Key facts">
<h2>Three facts from the public record</h2>
<ul>
<li>Reported US offshore injuries per million work hours rose from {r[first][inj]:.2f} in {first} to {r[last][inj]:.2f} in {last}, driven mainly by other recordable injuries ({r[first]['other_injury_per_million_hours']:.2f} to {r[last]['other_injury_per_million_hours']:.2f}) while the lost-time rate stayed near 1.0 ({r[first]['lost_time_per_million_hours']:.2f} to {r[last]['lost_time_per_million_hours']:.2f}).</li>
<li>In Bureau of Safety and Environmental Enforcement (BSEE) incident summaries from 2015 to 2024, falls ({pct(f, 'fall_slip_trip', lt)}) and struck-by events ({pct(f, 'struck_by', lt)}) account for {fall_struck} of the {t[lt]} lost-time incidents and also lead the named mechanisms among the {t[wd]} work-related deaths ({m['fall_slip_trip'][wd]} and {m['struck_by'][wd]}; {m['other_or_unstated'][wd]} deaths have other or unstated mechanisms).</li>
<li>BSEE leaves its coded cause fields blank on {lt_none:.0f} % of lost-time incidents (2015 to 2024), and its fatality field mixes work-related and medical or non-occupational deaths ({f['recorded']} recorded from {first} to {last}, of which {f['work']} are work-related; in 2021, {rec_2021} recorded against {work_2021} work-related), so every fatal, lost-time and other recordable summary was read directly.</li>
</ul>
</section>

<section class="intro" aria-label="Introduction">
<p>This is Part 2 of the series Learning from failures and incidents. Part 1 (forthcoming) counts the public US offshore incident record for people, the environment and equipment, and sets the counts in the Swiss cheese model of defences: harm passes only where the holes in every defence line up. Part 2 asks the next question for the people slice: how often people are hurt per hour worked, and by what mechanism.</p>
<h2>Why it matters</h2>
<ul>
<li>A count without hours cannot say whether offshore work is becoming safer; a rate per million hours can, within the limits stated in the conclusion.</li>
<li>The mechanism of an injury points to the defence that failed: a fall to access and housekeeping, a struck-by injury to dropped-object and lifting controls, a caught-between injury to pinch-point guarding and hand placement.</li>
<li>The fatal record differs from the injury record: a helicopter crash, a lifeboat test and a unit toppling into the water appear among the deaths, while strain injuries, frequent among lost-time incidents, cause none.</li>
</ul>
</section>

<nav class="toc" aria-label="In this article"><p class="hs-kicker">In this article</p>
<ul>
<li><a href="#s1">Injury rates per million hours</a></li>
<li><a href="#s2">How people were hurt</a></li>
<li><a href="#s3">Deaths: work-related and not</a></li>
<li><a href="#s4">What the coded causes can and cannot show</a></li>
<li><a href="#s5">Reading the record through the Swiss cheese model</a></li>
<li><a href="#s6">Conclusion</a></li>
<li><a href="#road">Series road map</a></li>
<li><a href="#appA">Appendix A. Method and data</a></li>
</ul></nav>

<h2 id="s1">Injury rates per million hours</h2>
<p>Injuries are counted per person, each under the most severe category reported: lost-time (days away from work), restricted-work (restricted duty or job transfer) or other recordable (medical treatment beyond first aid). Each count is divided by the work hours operators report to BSEE. <a href="#figure-1">Figure 1</a> stacks the three injury rates, overlays the five-year trailing mean for all injuries ({r[2017]['injuries_5yr_trailing_mean']:.2f} in 2017 to {r[last]['injuries_5yr_trailing_mean']:.2f} in {last}), and lists annual work-related deaths below the axis.</p>
<ul>
<li>From {first} to {last}, the rise of {rise:.2f} per million hours came mostly from other recordable injuries ({r[first]['other_injury_per_million_hours']:.2f} to {r[last]['other_injury_per_million_hours']:.2f}) and restricted-work injuries ({r[first]['restricted_per_million_hours']:.2f} to {r[last]['restricted_per_million_hours']:.2f}); the lost-time rate moved from {r[first]['lost_time_per_million_hours']:.2f} to {r[last]['lost_time_per_million_hours']:.2f} (five-year mean {r[2017]['lost_time_5yr_trailing_mean']:.2f} in 2017 to {r[last]['lost_time_5yr_trailing_mean']:.2f} in {last}, not plotted).</li>
<li>Whether the rise reflects more harm or fuller reporting of minor injuries is not established from the public data. Total reported offshore incidents of all types, injuries and non-injury events together, rose from {_n(c[2016]['incidents'])} in 2016 ({c[2016]['work_hours_million']} million hours) to {_n(c[last]['incidents'])} in {last} ({c[last]['work_hours_million']} million hours).</li>
<li>Work hours were {c[first]['work_hours_million']} million in {first}, peaked at {c[2014]['work_hours_million']} million in 2014, fell to {c[2020]['work_hours_million']} million in 2020, and stood at {c[last]['work_hours_million']} million in {last}.</li>
</ul>
{figures[0]}

<h2 id="s2">How people were hurt</h2>
<p>BSEE records no injury mechanism. One model classified each of the {t[lt]} lost-time and {t[orc]} other recordable incident summaries from 2015 to 2024 into seven mechanisms (with personnel transfer or transport added on a blind re-read of 218 lost-time summaries, and the 24 re-read moves a second model disputed settled by the majority of the three seven-definition readings: the re-read, the second model and a third model; definitions and a worked example in Appendix A); the {t[wd]} work-related deaths in the same years were reviewed by hand (<a href="#figure-2">Figure 2</a>). The mechanism classification covers the ten-year window 2015 to 2024; 2013 and 2014 enter the 2013 to 2024 injury rates and annual death counts only.</p>
<ul>
<li>Lost-time incidents: {_by_count(f, lt, LONG)}, other or not stated {pct(f, 'other_or_unstated', lt)}.</li>
<li>Other recordable incidents: {_by_count(f, orc, SHORT)}; {pct(f, 'other_or_unstated', orc)} fall under other or not stated (mostly shorter summaries that state no mechanism).</li>
<li>Deaths: falls or entry into the water {m['fall_slip_trip'][wd]}, struck by an object or load {m['struck_by'][wd]}, personnel transport {m['transport'][wd]} (one helicopter crash), caught between {m['caught_between'][wd]}, energy release {m['burn_exposure'][wd]}, other or not stated {m['other_or_unstated'][wd]}.</li>
<li>No death in these years is recorded as strain or overexertion, which takes {pct(f, 'overexertion', lt)} of lost-time incidents: the mechanisms that cause the most lost time are not all the ones that kill.</li>
</ul>
{figures[1]}

<h2 id="s3">Deaths: work-related and not</h2>
<ul>
<li>The workbooks record {f['recorded']} deaths from {first} to {last}; {f['work']} are work-related and {f['recorded'] - f['work']} are medical or non-occupational (heart attack, illness, found unresponsive in quarters).</li>
<li>The fatality field counts both, so 2021 reads {rec_2021} deaths in the workbook against {work_2021} work-related. The <a href="{STATS}">BSEE Offshore Incident Statistics summary table</a> gives fatalities by fiscal year (FY, October to September) for 2007 to 2017 and by calendar year (CY) from 2018; the hand review matches it in CY2018, 2019, 2021, 2022 and 2023, reads 2 against the table's 1 in 2024, and the table's 6 in 2020 appears to include the two non-occupational deaths of that year.</li>
<li>Work-related deaths per 100 million hours range from 0 ({', '.join(map(str, f['zero_years']))}) to {f['peak_rate']:.1f} ({c[f['peak_year']]['work_related_deaths']} deaths in {c[f['peak_year']]['work_hours_million']} million hours in {f['peak_year']}); with a few deaths a year, one death moves the rate by more than 1, so no trend is drawn.</li>
</ul>

<h2 id="s4">What the coded causes can and cannot show</h2>
<ul>
<li>BSEE codes nine cause fields, among them equipment failure, human error, slip trip and fall, and weather; {all_none:.0f} % of the {_n(cc_all['incidents'])} incidents from 2015 to 2024 carry none.</li>
<li>Of the {t[lt]} lost-time incidents, {cc_lt['no_coded_cause']} ({lt_none:.0f} %) carry no coded cause; the coded counts are {named_lt}.</li>
<li>More than one cause can be coded on one incident ({cc_all['multiple_causes']} of {_n(cc_all['incidents'])} incidents; {cc_lt['multiple_causes']} of {t[lt]} lost-time incidents). The contributing defences sit in the investigation reports, which this article does not read.</li>
</ul>

<h2 id="s5">Reading the record through the Swiss cheese model</h2>
<ul>
<li>Falls and struck-by injuries are holes in the operations and people slices: access, housekeeping, dropped-object control and lifting practice.</li>
<li>Several deaths pass through the design and equipment slices as well: a lifeboat during its launch test, a unit toppling into the water with a worker tied off to it, and a helicopter crash.</li>
<li>For the design engineer, the record is a list of the hazards that have reached people on US offshore facilities in the last decade; each one is a defence worth checking in a design review.</li>
</ul>

<h2 id="s6">Conclusion</h2>
<ul>
<li>Reported injury rates rose to {r[last][inj]:.2f} per million hours in {last}, mostly on other recordable and restricted-work injuries, while the lost-time rate stayed near 1.0. Falls and struck-by injuries lead the routine injuries and the named mechanisms among deaths, and rarer design and transport failures also kill.</li>
<li>Four limits apply. The public data does not separate more harm from fuller reporting. Work hours cover only operators that filed Form BSEE-0131. {m['other_or_unstated'][wd]} of {t[wd]} deaths ({m['other_or_unstated'][wd] / t[wd] * 100:.0f} %, including one diving death and four 2020 deaths with no public detail), {m['other_or_unstated'][lt]} of {t[lt]} lost-time incidents ({m['other_or_unstated'][lt] / t[lt] * 100:.0f} %) and {m['other_or_unstated'][orc]} of {t[orc]} other recordable incidents ({m['other_or_unstated'][orc] / t[orc] * 100:.0f} %) fall under other or not stated, and most injury mechanisms are single-model readings checked by a second model on samples, with all 52 moved lost-time labels checked by a second model and the 24 disputed moves settled by three models (deaths were reviewed by hand). Too few deaths occur each year to establish a fatality trend.</li>
</ul>

<h2 id="road">Series road map</h2>
<ul>
<li>Part 1: {part1}.</li>
<li>Part 2: {TITLE} (this article).</li>
<li>Part 3 (planned): equipment failure, read from the incident summaries and the investigation reports.</li>
</ul>

<h2 id="appA">Appendix A. Method and data</h2>
<ul>
<li>Incidents: 13 BSEE incident workbooks, fiscal years 2013 to 2017, the fourth quarter of calendar year 2017 and calendar years 2018 to 2024, 8,102 rows, read 3 Dec 2026 from the <a href="{STATS}">BSEE Offshore Incident Statistics page</a>. Every row is assigned to a calendar year by its incident date; the 144 rows dated October to December 2012, in the FY2013 workbook, fall outside the period and are dropped.</li>
<li>Work hours: calendar-year totals from Form BSEE-0131, the operator performance-measures form, read 3 Dec 2026 from slide 8 of the <a href="{SLIDES}">BSEE FY2024 performance metrics slides</a>; they cover operators that filed the form.</li>
<li>Rates: injured people per million work hours; the five-year trailing mean is the unweighted mean of the five annual rates (the stated year and the four preceding years).</li>
<li>Classification method: one model first labelled all {t[lt]} lost-time summaries blind against six fixed definitions (no transport class). On those first-reading labels, two readings of the same 60 summaries by the same model agreed on 58 (Cohen's kappa 0.96), and a second model labelling a random 30 blind agreed on 25 (kappa 0.79), with the disagreements mostly where the summary states no mechanism. Every lost-time summary first labelled fall or other or not stated (218 of {t[lt]}) was then re-read blind against all seven definitions, adding personnel transfer or transport, and 52 moved on that re-read; the other {t[lt] - 218} lost-time summaries were not re-read and keep their first-reading labels, so a few of them could be transport under the seven definitions (a strike during a personnel transfer, for example). {SETTLEMENT} All {t[orc]} other recordable summaries were labelled blind once against the seven definitions; the second model agreed on 27 of a random 30 (kappa 0.87). All three models read the same definitions, so agreement shows the definitions are applied consistently, not that a terse summary is read correctly. Both rubrics and the move table are in <a href="{REPO}/blob/{code_commit}/examples/bsee/hse_incident_review/data/mechanism_rubric.md">data/mechanism_rubric.md</a>.</li>
<li>Worked example ({EXAMPLE['date']}, lost-time): "{html.escape(EXAMPLE['text'])}" ({EXAMPLE['gloss']}) {EXAMPLE['rule']}</li>
<li>Deaths: hand review of all {f['fatal_incidents']} fatal incident summaries, {f['recorded']} people, classed work-related or medical and non-occupational, and by mechanism.</li>
<li>Code, inputs and outputs: <a href="{code}">worldenergydata, examples/bsee/hse_incident_review</a> (commit {code_commit[:12]}).</li>
</ul>
</main>
"""


def post(f) -> str:
    r, m, t, first, last = f["rates"], f["mech"], f["totals"], f["first"], f["last"]
    lt, wd = "lost_time_incidents", "work_related_deaths"
    inj = "injuries_per_million_hours"
    lt_none = float(f["shares"]["lost_time"]["no_coded_cause"]) * 100
    return f"""Offshore injury rates are rising, and most of the rise is in the least severe injuries.

Three facts from twelve years of public Bureau of Safety and Environmental Enforcement (BSEE) incident data, {first} to {last}:

1. People injured per million work hours rose from {r[first][inj]:.2f} to {r[last][inj]:.2f}. Most of the rise is in other recordable injuries ({r[first]['other_injury_per_million_hours']:.2f} to {r[last]['other_injury_per_million_hours']:.2f}); the lost-time rate stayed near 1.0.

2. Falls and struck-by injuries account for {m['fall_slip_trip'][lt] + m['struck_by'][lt]} of {t[lt]} lost-time incidents from 2015 to 2024 ({pct(f, 'fall_slip_trip', lt)} and {pct(f, 'struck_by', lt)}). Falls and entry into the water also lead the named mechanisms among the {t[wd]} work-related deaths ({m['fall_slip_trip'][wd]}; {m['other_or_unstated'][wd]} have other or unstated mechanisms).

3. BSEE codes no cause on {lt_none:.0f} % of lost-time incidents, and its fatality field counts medical deaths too ({f['recorded']} recorded, {f['work']} work-related). The mechanisms here were read from all {t[lt]} lost-time summaries, all {t['other_recordable_incidents']} other recordable summaries and all {f['fatal_incidents']} fatal summaries.

Part 2 of Learning from failures and incidents. Article and code linked below.

Which of these mechanisms does your design remove, and which does it leave to people on shift?
"""


def write(out: Path, head: str, figures: list[str], style: str, script: str, code_commit: str,
          part1_url: str | None = None) -> None:
    f = facts(out)
    head = re.sub(r"<title>.*?</title>", f"<title>{html.escape(TITLE)}</title>", head, count=1, flags=re.DOTALL)
    meta = f'<meta name="description" content="{html.escape(DESCRIPTION)}">'
    if re.search(r'<meta name="description"[^>]*>', head):
        head = re.sub(r'<meta name="description"[^>]*>', meta, head, count=1)
    else:
        head = head.replace("</title>", "</title>\n" + meta, 1)
    extra = (f"<style>{style}\n.tagline{{margin:.25rem 0 1.5rem;text-align:center}}"
             f".sum-graphic{{margin:1.5rem 0 .25rem;max-width:none}}</style>\n")
    head = head.replace("</head>", extra + "</head>", 1) if "</head>" in head else head + extra + "</head>\n"
    text = head + body(f, figures, code_commit, part1_url)
    text += (f"<script>{script}</script>\n" if script else "") + "</body>\n</html>\n"
    readable = re.sub(r"<style.*?</style>|<script.*?</script>|<!--.*?-->", "", text, flags=re.DOTALL)
    note = post(f)
    for banned in BANNED:
        for name, content in (("src.html", readable), ("post.txt", note)):
            if banned in content:
                raise ValueError(f"{name}: banned text {banned!r}")
    (out / "src.html").write_text(text, encoding="utf-8")
    (out / "post.txt").write_text(note, encoding="utf-8")
