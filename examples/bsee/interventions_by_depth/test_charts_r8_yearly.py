"""Check the yearly Figures 3 and 4 of the r8 article set: every plotted value against the rates table, the five-year
trend against its definition, the rates table against the group counts it is built from, and the trend against the
half-decade figures the article text quotes. Also checks that no figure note asks the reader to hover, so the notes
read the same on a static image."""

import csv
import re
import unittest
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

from charts_r8 import fragments

SOURCE = Path(__file__).resolve().parent / "output"
S = "{http://www.w3.org/2000/svg}"
NS = {"s": "http://www.w3.org/2000/svg"}
BANDS = ["under 100 m", "100 to 500 m", "500 to 1500 m", "1500 m and deeper"]
NAMES = {"under 100 m": "Under 100 m", "100 to 500 m": "100 to 500 m", "500 to 1500 m": "500 to 1,500 m",
         "1500 m and deeper": "1,500 m and deeper"}
FAMILY_OF = {"workover and recompletion": "well work", "production enhancement": "well work", "other well work": "well work",
             "temporary abandonment": "abandonment", "permanent abandonment": "abandonment",
             "abandonment unspecified": "abandonment"}


def table(name):
    with (SOURCE / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


RATES = {(int(r["year"]), r["band"], r["family"]): r for r in table("rates.csv")}


def mean_count(band, family, end):
    return sum(int(RATES[(y, band, family)]["permits"]) for y in range(end - 4, end + 1)) / 5


def mean_rate(band, family, end):
    years = range(end - 4, end + 1)
    return 100 * sum(int(RATES[(y, band, family)]["permits"]) for y in years) / sum(
        int(RATES[(y, band, family)]["standing_wells"]) for y in years)


TIP = re.compile(r"^(?P<band>Under 100 m|100 to 500 m|500 to 1,500 m|1,500 m and deeper), (?P<family>well work|abandonment), (?P<year>\d{4})(?P<partial> \(partial, to [^)]+\))?: "
                 r"(?P<value>[\d,]+(?:\.\d)?) (?:approvals|approvals per 100 standing wells)\. "
                 r"(?:Five-year (?:mean|rate) (?P<mean>[\d,]+(?:\.\d)?)|No five-year value)\.$")


class YearlyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        html = fragments(SOURCE)
        cls.docs = {n: ET.fromstring(html[n]) for n in html}

    def points(self, n):
        out = []
        for c in self.docs[n].iter(f"{S}circle"):
            t = c.find(f"{S}title")
            if t is not None:
                m = TIP.match(t.text or "")
                self.assertIsNotNone(m, t.text)
                out.append((m, c))
        return out

    def test_both_yearly_figures_built(self):
        for n, words in ((3, "Approved permits to modify per year"), (4, "Approvals per 100 standing wells per year")):
            self.assertIn(n, self.docs)
            title = self.docs[n].find(".//s:svg/s:title", NS).text
            self.assertTrue(title.startswith(f"Figure {n}. {words}"), title)
            self.assertNotIn("half-decade", title)

    def test_every_point_equals_the_rates_table(self):
        for n, field in ((3, "permits"), (4, "per_100_standing_wells")):
            seen = set()
            for m, circle in self.points(n):
                band = {v: k for k, v in NAMES.items()}[m["band"]]
                year, family = int(m["year"]), m["family"]
                row = RATES[(year, band, family)]
                want = f"{int(row['permits']):,}" if n == 3 else f"{float(row[field]):.1f}"
                self.assertEqual(m["value"], want, (n, band, family, year))
                self.assertEqual(bool(m["partial"]), row["partial_year"] == "True")
                self.assertEqual(circle.get("fill") == "#ffffff", row["partial_year"] == "True")
                seen.add((year, band, family))
            self.assertEqual(seen, {k for k in RATES if k[1] in BANDS}, f"figure {n}: every year, band and family plotted")

    def test_five_year_values(self):
        for n in (3, 4):
            for m, _ in self.points(n):
                band = {v: k for k, v in NAMES.items()}[m["band"]]
                year = int(m["year"])
                if year < 2009 or m["partial"]:
                    self.assertIsNone(m["mean"], (n, band, year))
                    continue
                want = mean_count(band, m["family"], year) if n == 3 else mean_rate(band, m["family"], year)
                self.assertEqual(m["mean"], f"{want:,.0f}" if n == 3 else f"{want:.1f}", (n, band, m["family"], year))

    def test_trend_matches_the_half_decade_figures_quoted_in_the_text(self):
        """Comparator outside the chart code: the article text quotes these bin values."""
        self.assertEqual(round(mean_count("under 100 m", "well work", 2009), -2), 1600)
        self.assertEqual(round(mean_count("under 100 m", "well work", 2024), -1), 430)
        self.assertEqual(round(mean_rate("1500 m and deeper", "well work", 2024)), 53)
        self.assertEqual(round(mean_rate("under 100 m", "well work", 2009)), 12)
        self.assertEqual(round(mean_rate("under 100 m", "well work", 2024)), 6)

    def test_rates_conserve_the_group_counts(self):
        total = defaultdict(int)
        for r in table("counts_by_year_band_group.csv"):
            if r["group"] in FAMILY_OF:
                total[(int(r["year"]), r["band"], FAMILY_OF[r["group"]])] += int(r["permits"])
        for key, row in RATES.items():
            self.assertEqual(int(row["permits"]), total[key], key)

    def test_trend_lines_have_their_own_keys(self):
        for n in (3, 4):
            svg = self.docs[n].find(".//s:svg", NS)
            keys = [g.get("data-band") for g in svg.iter(f"{S}g") if g.get("class") == "lg"]
            series = {g.get("data-band") for g in svg.iter(f"{S}g") if g.get("class") == "sr"}
            self.assertEqual(len(keys), 8, keys)
            self.assertEqual(set(keys), series)
            self.assertEqual(sum(k.endswith(", 5-year mean") for k in keys), 4)

    def test_notes_state_the_trend_and_its_link_to_the_text(self):
        for n in (3, 4):
            notes = " ".join(" ".join(li.itertext()) for li in self.docs[n].find("ol").findall("li"))
            self.assertIn("five complete years ending", notes)
            self.assertIn("ending 2009 and 2024 equal the half-decade", notes)
            self.assertIn("13 November 2026", notes)

    def test_no_note_asks_the_reader_to_hover(self):
        for n, doc in self.docs.items():
            for li in doc.find("ol").findall("li"):
                if li.get("class") != "ix-hint":
                    self.assertNotRegex(" ".join(li.itertext()), r"(?i)\bhover", f"figure {n}")


if __name__ == "__main__":
    unittest.main()
