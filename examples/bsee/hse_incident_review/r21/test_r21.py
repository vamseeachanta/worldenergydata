"""Checks on the HSE2 r2.1 page and post: the owner's edits, house rules, section and figure numbering, and that the
chart generators reproduce the r2.0 charts exactly from the r2.0 data.

    python examples/bsee/hse_incident_review/r21/test_r21.py --page <src.html> --post <post.txt> --template <r2.0 src.html>
"""
import argparse, csv, html, json, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import charts, fig2  # noqa: E402
EX = HERE.parent
ap = argparse.ArgumentParser()
ap.add_argument("--page", required=True); ap.add_argument("--post", required=True); ap.add_argument("--template", required=True)
args = ap.parse_args()
s = open(args.page, encoding="utf-8").read(); post = open(args.post, encoding="utf-8").read()
r20 = open(args.template, encoding="utf-8").read()
body = s[s.find("<main"):]
text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", "", body, flags=re.S)))
fails = []
def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name); ok or fails.append(name)
OWNER = "In part 2, we investigate how often people are hurt per hour worked, and by what mechanism."
check("title tag is the owner's wording", "<title>Offshore (US) incidents</title>" in s)
check("h1 is the owner's wording", re.search(r"<h1[^>]*>\s*Offshore \(US\) incidents\s*</h1>", s) is not None)
check("old title gone", "injuries and deaths: rates and mechanisms" not in s)
check("owner sentence verbatim", OWNER in text)
check("old Part 2 sentence gone", "Part 2 asks the next question" not in s)
check("Swiss cheese section removed", "Swiss cheese" not in text)
check("no em or en dash (page, post)", not re.search("[—–]", s + post))
check("no local paths", "/Users/" not in s + post and "/private/" not in s + post)
fp = re.findall(r"\b(?:we|our|us|I|my)\b", text.replace(OWNER, "").replace("(US)", "").replace(" US ", " "))
check(f"no first person outside the owner sentence {fp}", not fp)
h2 = re.findall(r'<h2 id="s(\d)">(\d) ', s)
check(f"sections numbered 1 to 5 in order {h2}", h2 == [(str(i), str(i)) for i in range(1, 6)])
ids = set(re.findall(r'<figure class="fg" id="([^"]+)"', s)); refs = set(re.findall(r'href="#(figure-[^"]+)"', s))
check(f"every figure link has a figure {sorted(refs - ids)}", refs <= ids)
titles = re.findall(r'<p class="fig-title">([^<]+)</p>', s)
check(f"figure titles {titles}", [t.split(".")[0] for t in titles] == ["Figure 1a", "Figure 1b", "Figure 1c", "Figure 1d", "Figure 2", "Figure 3"])
check("each chart is an interactive ix svg", s.count('class="ix"') == 6)
check("2013/2015 mismatch: no 2015 to 2024 window as the article window", "The mechanism classification covers the ten-year window" not in s)
for y in ("1999", "2007", "2010", "2013"):
    check(f"series first year {y} stated in the appendix", f", {y}:" in text)

def chart(fid):
    i = r20.find(f'<figure class="fg" id="{fid}">'); i = r20.find("<svg", i); return r20[i:r20.find("</svg>", i) + 6]
OUT = EX / "output"
ann = {int(r["year"]): r for r in csv.DictReader(open(OUT / "annual_counts.csv"))}
Y = list(range(2013, 2025))
hours = {y: float(ann[y]["work_hours_million"]) for y in Y}
bands = [("lost_time_persons", "Lost-time injury", "#0b3d5c"), ("restricted_persons", "Restricted-work injury", "#2BB2A6"),
         ("other_injury_persons", "Other recordable injury", "#9aa8b2")]
vals = {y: [int(ann[y][b]) / hours[y] for b, _, _ in bands] for y in Y}
tips = {(y, b): f"{y}, {n.lower()}: {int(ann[y][b]) / hours[y]:.2f} per million hours ({ann[y][b]} people)" for y in Y for b, n, _ in bands}
check("r2.0 Figure 1a reproduced", charts.stack("1", "Figure 1a. Injured people per million hours, offshore (US), 2013 to 2024",
    "Stacked bars of injured people per million work hours by severity, with the annual total above each bar.",
    Y, bands, vals, tips, "Injured people per million hours", [130, 310, 490], lambda t: f"{t:.2f}") == chart("figure-1"))
m_all = {y: sum(sum(float(f"{v:.4f}") for v in vals[z]) for z in range(y - 4, y + 1)) / 5 for y in Y if y >= 2017}
m_lt = {y: sum(float(f"{vals[z][0]:.4f}") for z in range(y - 4, y + 1)) / 5 for y in Y if y >= 2017}
check("r2.0 Figure 1b reproduced", charts.lines("1b", "Figure 1b. Five-year mean injury rates, offshore (US), 2017 to 2024",
    "Lines of the five-year trailing mean of all injuries and of lost-time injuries per million work hours, 2017 to 2024.",
    Y, [("mean_all", "All injuries", "#26323a", True, m_all, "Five-year trailing mean of all injuries to {year}: {v:.2f} per million hours"),
        ("mean_lost_time", "Lost-time injuries", "#0b3d5c", False, m_lt, "Five-year trailing mean of lost-time injuries to {year}: {v:.2f} per million hours")],
    "Injured people per million hours", [130, 310], 4, 1) == chart("figure-1b"))
fatal = list(csv.DictReader(open(EX / "data/fatal_review.csv")))
wr = {y: 0 for y in Y}; med = {y: 0 for y in Y}
for r in fatal:
    (wr if r["work_related"] == "yes" else med)[int(r["date"][:4])] += int(r["persons"])
def d(n): return f"{n} death{'' if n == 1 else 's'}"
t3 = {}
for y in Y:
    t3[(y, "work_related")] = f"{y}, work-related: {d(wr[y])}"; t3[(y, "other_recorded")] = f"{y}, medical or non-occupational: {d(med[y])}"
check("r2.0 Figure 3 reproduced", charts.stack("3", "Figure 3. Deaths recorded by BSEE, offshore (US), 2013 to 2024",
    "Stacked bars of deaths by year: work-related deaths and the medical or non-occupational deaths the BSEE fatality field also counts, with the recorded total above.",
    Y, [("work_related", "Work-related death", "#0b3d5c"), ("other_recorded", "Medical or non-occupational death", "#9aa8b2")],
    {y: [wr[y], med[y]] for y in Y}, t3, "Deaths", [130, 330], lambda t: f"{t:.0f}", integer=True,
    years_before_tot=False, hide_zero_tot=True) == chart("figure-3"))
mech = json.load(open(OUT / "mechanism_counts.json"))
check("r2.0 Figure 2 reproduced from the 2015 to 2024 counts", fig2.svg(mech["2015_2024"], "2015 to 2024")[0] == chart("figure-2"))
chk = list(csv.DictReader(open(EX / "data/mechanism_check_2013_2014.csv")))
agree = sum(r["mechanism"] == r["second_model_mechanism"] for r in chk)
check(f"2013-2014 second-model check: {agree} of {len(chk)} agree", (agree, len(chk)) == (52, 60))
for n in ("2.30", "3.19", "4.75", "1.60", "165", "148", "730", "797", "74 %"):
    check(f"post number {n} also on the page", n in post and n in text)
print("FAILED" if fails else "ALL PASS", len(fails))
sys.exit(1 if fails else 0)
