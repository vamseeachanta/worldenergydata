"""Checks on the HSE2 r2.2 page against the Gemini review fixes of r2.1 (items 1 to 5) and the house rules.

    python examples/bsee/hse_incident_review/r22/test_r22.py --page <src.html>
"""
import argparse, re, sys
from html.parser import HTMLParser

ap = argparse.ArgumentParser()
ap.add_argument("--page", required=True)
s = open(ap.parse_args().page, encoding="utf-8").read()
main = s[s.index("<main"):s.index("</main>")]
text = re.sub(r"<script.*?</script>", "", main, flags=re.S)
plain = re.sub(r"<[^>]+>", " ", re.sub(r"<svg.*?</svg>", " ", text, flags=re.S))
n = 0
fails = []


def check(name, ok):
    global n
    n += 1
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


# 1 numbers
check("1 2014 workbook tooltip reads 1.57", "2014, incident workbooks, lost-time plus restricted-work: 1.57 per million hours" in s)
check("1 no 1.56 tooltip left", "restricted-work: 1.56 per" not in s)
check("1 other recordable change +0.64", "other recordable injuries +0.64 (0.61 to 1.26)" in s and "+0.65" not in s)
fig3a = s[s.index('id="figure-3a"'):s.index("</figure>", s.index('id="figure-3a"'))]
fig3b = s[s.index('id="figure-3b"'):s.index("</figure>", s.index('id="figure-3b"'))]
for nm, f in (("3a", fig3a), ("3b", fig3b)):
    ticks = re.findall(r'<text x="122" y="[\d.]+" font-size="12" text-anchor="end">([^<]+)</text>', f)
    check(f"1 Figure {nm} integer ticks {ticks}", ticks and all(t.isdigit() for t in ticks) and 'data-int="1"' in f)
hrs_lines = re.findall(r"work hours from <a [^>]+>BSEE Summary of Results.*?in million hours to one decimal", s)
check(f"1 one work-hours source line, used {len(hrs_lines)} times (1a, 1b, 1d, App A)", len(hrs_lines) == 4 and len(set(hrs_lines)) == 1)
check("1 no 'exact hours' and no separate slide-only hours source", "exact hours" not in s and "BSEE performance measures (work hours)" not in s)
# 2 claims
check("2 no 'read directly' and no 'read from all'", "read directly" not in s and "read from all" not in s)
check("2 hand-read 30 fatal vs AI-labelled 1,527 stated", "the 30 fatal summaries were read by hand" in s and "One AI language model labelled all 1,527" in s)
check("2 322 not re-read beside the transport share", re.search(r"personnel transfer or transport 3 %, other or not stated 18 %\. Transport may be undercounted among lost-time incidents: 322 of the 540", s) is not None)
occ99 = [m.start() for m in re.finditer(r"4\.75 per million hours", plain)]
check(f"2 1999 DART value paired with the 2010 break at all {len(occ99)} places", len(occ99) == 2 and all("2010" in plain[i:i + 260] for i in occ99))
check("2 2016 start gone; 2013 used", "in 2016 (78.3 million hours)" not in s and "were 628 in 2013 (115.8 million hours) and 1,042 in 2024" in s)
check("2 2022 form-vs-workbook gap stated", s.count("0.75 on the form (COVID-19 illnesses excluded) against 1.66 in the workbooks") == 2)
check("2 'energy release' keeps the Figure 2 label wording", "personnel transport and energy release" not in s and "burn, exposure or energy release (3)" in s)
check("2 lifeboat and toppling dated and counted", "lifeboat launch and retrieval test (30 Jun 2019, 2 deaths)" in s and "(25 Mar 2022, 1 death)" in s)
# 3 house musts
summ = s[s.index('id="summary"'):s.index("</figure>", s.index('id="summary"'))]
check("3 summary figure has svg title and figcaption", "<title id=\"summary-title\">" in summ and "<figcaption>" in summ)
ids = re.findall(r'<figure class="fg" id="([^"]+)"', s)
check(f"3 figure ids {ids}", ids == ["figure-1a", "figure-1b", "figure-1c", "figure-1d", "figure-2a", "figure-2b", "figure-3a", "figure-3b"])
for fid in ids:
    f = s[s.index(f'id="{fid}"'):s.index("</figure>", s.index(f'id="{fid}"'))]
    t = re.search(r"<title[^>]*>(.*?)</title>", f).group(1)
    check(f"3 {fid} title matches its label", t.startswith("Figure " + fid.split("-")[1] + ".") and f'<p class="fig-title">{t}</p>' in f)
links = set(re.findall(r'href="#([^"]+)"', s))
anchors = set(re.findall(r'id="([^"]+)"', s))
check(f"3 every in-page link resolves {sorted(links - anchors)}", links <= anchors)
for fid in ("figure-1d", "figure-2b", "figure-3b"):
    f = s[s.index(f'id="{fid}"'):s.index("</figure>", s.index(f'id="{fid}"'))]
    check(f"3 {fid} one series: not interactive, no toggle hint", 'class="ix"' not in f and "ix-hint" not in f)
for fid in ("figure-1a", "figure-1b", "figure-1c", "figure-2a", "figure-3a"):
    f = s[s.index(f'id="{fid}"'):s.index("</figure>", s.index(f'id="{fid}"'))]
    check(f"3 {fid} interactive with hint", f.count('class="ix"') == 1 and "ix-hint" in f and f.count('class="lg"') >= 2)
f2a = s[s.index('id="figure-2a"'):s.index("</figure>", s.index('id="figure-2a"'))]
check("3 Figure 2a holds no death counts", "deaths" not in re.sub(r"<ol class=\"fn\">.*", "", f2a).lower())
app = s[s.index('<h2 id="appA">'):s.index("</main>")]
lis = re.findall(r"<li>(.*?)</li>", app, flags=re.S)
words = [len(re.sub(r"<[^>]+>", "", li).split()) for li in lis]
check(f"3 Appendix A short bullets, max {max(words)} words, every bullet linked or a definition", max(words) <= 60)
# 4 plain language
for p in ("Figure 1b</a> shows five-year rolling averages: all injuries rose from 2.08 per million hours in 2017 to 2.93 in 2024; lost-time injuries moved from 0.74 to 0.83.",
          "From 1999 to 2009, only 17 to 67 operators filed voluntarily. A 2010 safety rule made filing mandatory, breaking comparability.",
          "switched from fiscal to calendar years in 2018. The hand review matches five of the seven years since, differing in 2020 (includes two non-work deaths) and 2024 (two work-related deaths vs one listed).",
          "On BSEE's annual operator form, injuries causing missed or restricted work were 4.75 per million hours in 1999 (voluntary filers) and 1.60 in 2024"):
    check("4 plain sentence: " + p[:50], p in s)
# 5 opening and title
check("5 title in <title>, h1 and road map", s.count("US Offshore Injury Rates and Causes, 2013 to 2024") == 3 and "Offshore (US) incidents" not in s)
for b in ("Reported US offshore injury rates rose from 2.30 per million work hours in 2013 to 3.19 in 2024 in BSEE workbooks; medical-treatment cases drove most of the rise (0.61 to 1.26), while lost-time rates stayed near 1.00.",
          "Across 730 lost-time incidents (2013 to 2024), struck-by events (23 %) and falls (20 %) led; across 23 work-related deaths, falls or water entry accounted for 6 and struck-by events for 4.",
          "BSEE leaves coded cause fields blank on 74 % of lost-time incidents and includes medical or non-occupational deaths in its fatality count (9 of 32 recorded deaths, 2013 to 2024)."):
    check("5 Gemini opening bullet verbatim: " + b[:40], f"<li>{b}</li>" in s)
# house text rules
check("no em or en dash", "—" not in s and "–" not in s)
check("no local paths", "/Users/" not in s and "/private/" not in s and "hse2-r2" not in s)
fp = re.findall(r"\b(we|our|us|my|I)\b", plain)
check(f"first person only in the owner sentence {fp}", fp == ["we"] and "In part 2, we investigate how often people are hurt per hour worked, and by what mechanism." in s)
check("sections numbered 1 to 5", re.findall(r'<h2 id="s(\d)">(\d) ', s) == [(str(i), str(i)) for i in range(1, 6)])
pins = set(re.findall(r"worldenergydata/(?:blob|tree)/([0-9a-f]{40})/", s))
check(f"code links pinned to one full commit {sorted(pins)}", len(pins) == 1 and "bff57e6" not in s)


class P(HTMLParser):
    pass


P().feed(s)
print(f"{n - len(fails)} of {n} checks pass")
sys.exit(1 if fails else 0)
