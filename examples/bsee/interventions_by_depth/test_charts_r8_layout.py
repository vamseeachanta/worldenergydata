"""Check the article layout of the r8 figures: one-line title below the chart, notes as footnotes, readable hover
values, plain dates, axes that contain their data, and terms a first-time reader can follow."""

import math
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from charts_r8 import fragments

SOURCE = Path(__file__).resolve().parent / "output"
NS = {"s": "http://www.w3.org/2000/svg"}
TOP = 46  # viewBox top: the area above it held the drawn title, which now sits below the chart


def tips(svg):
    return [t.text or "" for t in svg.iter("{http://www.w3.org/2000/svg}title")]


class LayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = fragments(SOURCE)
        cls.docs = {n: ET.fromstring(s) for n, s in cls.html.items()}

    def svg(self, n):
        return self.docs[n].find(".//s:svg", NS)

    def test_title_below_chart_and_notes_as_footnotes(self):
        for n, doc in self.docs.items():
            svg = self.svg(n)
            headline = svg.find("s:title", NS).text
            self.assertTrue(headline.startswith(f"Figure {n}. ") and len(headline) <= 90, headline)
            drawn = [t for t in svg.iter("{http://www.w3.org/2000/svg}text") if (t.text or "") == headline]
            self.assertEqual(drawn, [], f"figure {n}: title still drawn inside the chart")
            x0, y0, w, h = (float(v) for v in svg.get("viewBox").split())
            self.assertEqual((x0, y0), (0, TOP))
            children = [c.tag for c in doc]
            self.assertEqual(children, ["div", "figcaption", "ol"], f"figure {n}: {children}")
            cap = doc.find("figcaption")
            self.assertEqual([(p.get("class"), p.text) for p in cap], [("fig-title", headline)])
            items = doc.find("ol").findall("li")
            self.assertEqual(doc.find("ol").get("class"), "fn")
            self.assertGreaterEqual(len(items), 3)
            self.assertTrue(all(li.get("class") is None for li in items[:-1]))
            self.assertEqual(items[-1].get("class"), "ix-hint")
            self.assertTrue(items[-1].text.startswith("Select ") and "stays shown" in items[-1].text)

    def test_nothing_drawn_above_the_viewbox_top(self):
        for n in self.docs:
            for el in self.svg(n).iter():
                if "transform" in el.attrib:
                    continue
                for a in ("y", "y1", "y2", "cy"):
                    if a in el.attrib:
                        self.assertGreaterEqual(float(el.get(a)), TOP, f"figure {n}: {el.tag} {a}={el.get(a)}")

    def test_hover_values_at_display_precision(self):
        for n in self.docs:
            for t in tips(self.svg(n)):
                self.assertNotRegex(t, r"\d\.\d{2,}%", f"figure {n}: {t}")
                self.assertNotRegex(t, r"\d\.\d{3,} years", f"figure {n}: {t}")
                self.assertNotRegex(t, r"\b\d+\.0 USD\b", f"figure {n}: {t}")
                self.assertNotRegex(t, r"(?<![\d,])1 wells", f"figure {n}: {t}")
        six = " ".join(tips(self.svg(6)))
        self.assertRegex(six, r"Low USD [\d.]+ million \| Base USD [\d.]+ million \| High USD [\d.]+ million")

    def test_dates_and_ranges_in_words(self):
        for n, doc in self.docs.items():
            text = " ".join(doc.itertext())
            self.assertNotRegex(text, r"\b\d{4}-\d{2}-\d{2}\b", f"figure {n}")
            self.assertNotRegex(text, r"\b(19|20)\d{2}-(19|20)\d{2}\b", f"figure {n}")

    def test_age_axis_contains_every_range(self):
        svg = self.svg(2)
        axis = svg.find(".//s:g[@id='c6-2-age-axis']", NS)
        ends = [float(line.get("x1")) for line in axis.findall("s:line", NS)]
        right = max(ends)
        for mark in svg.iter("{http://www.w3.org/2000/svg}line"):
            if mark.get("stroke-width") == "5":
                self.assertLessEqual(float(mark.get("x2")), right + 1e-6, mark.attrib)

    def test_age_axis_is_tight(self):
        """The axis ends at the next 5 years above the largest plotted upper quartile, not above stages left out."""
        import csv
        from charts_r8 import STAGES, TYPES
        plotted = {s for s, _ in STAGES if s != "drilling"}
        with (SOURCE / "life_cycle_event_ages.csv").open(encoding="utf-8", newline="") as f:
            q75 = [float(r["q75_years"]) for r in csv.DictReader(f) if r["stage"] in plotted and r["well_type"] in TYPES]
        axis = self.svg(2).find(".//s:g[@id='c6-2-age-axis']", NS)
        self.assertEqual(int(axis.findall("s:text", NS)[-1].text), 5 * math.ceil(max(q75) / 5))

    def test_terms_defined_and_metres_given(self):
        one = " ".join(self.docs[1].itertext())
        self.assertIn("API10 (the 10-digit API well number)", one)
        six = " ".join(self.docs[6].itertext())
        self.assertNotIn(" TLP ", " " + six.replace("tension-leg platform (TLP)", "") + " ")
        for feet, metres in (("50 to 400 ft", "15 to 122 m"), ("1,700, 3,000 and 5,000 ft", "518, 914 and 1,524 m")):
            self.assertIn(f"{feet} ({metres})", six)
        for ft in (3000, 6000, 9000):
            self.assertEqual(round(ft * 0.3048), {3000: 914, 6000: 1829, 9000: 2743}[ft])
        self.assertIn("914 / 1,829 m", six)
        self.assertIn("1,829 / 2,743 m", six)
        self.assertTrue(math.isclose(400 * 0.3048, 121.92))


if __name__ == "__main__":
    unittest.main()
