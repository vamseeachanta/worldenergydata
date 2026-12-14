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
# DejaVu Sans (the charts' first font) advance widths in font units of 2048 per em, printable ASCII. Measured from
# DejaVuSans.ttf 2.37 with PIL ImageFont.getlength at size 2048. Characters outside the table count as 1 em.
DEJAVU_SANS_ADVANCE = {' ': 651, '!': 821, '"': 942, '#': 1716, '$': 1303, '%': 1946, '&': 1597, "'": 563, '(': 799, ')': 799, '*': 1024, '+': 1716, ',': 651, '-': 739, '.': 651, '/': 690, '0': 1303, '1': 1303, '2': 1303, '3': 1303, '4': 1303, '5': 1303, '6': 1303, '7': 1303, '8': 1303, '9': 1303, ':': 690, ';': 690, '<': 1716, '=': 1716, '>': 1716, '?': 1087, '@': 2048, 'A': 1401, 'B': 1405, 'C': 1430, 'D': 1577, 'E': 1294, 'F': 1178, 'G': 1587, 'H': 1540, 'I': 604, 'J': 604, 'K': 1343, 'L': 1141, 'M': 1767, 'N': 1532, 'O': 1612, 'P': 1235, 'Q': 1612, 'R': 1423, 'S': 1300, 'T': 1251, 'U': 1499, 'V': 1401, 'W': 2025, 'X': 1403, 'Y': 1251, 'Z': 1403, '[': 799, '\\': 690, ']': 799, '^': 1716, '_': 1024, '`': 1024, 'a': 1255, 'b': 1300, 'c': 1126, 'd': 1300, 'e': 1260, 'f': 721, 'g': 1300, 'h': 1298, 'i': 569, 'j': 569, 'k': 1186, 'l': 569, 'm': 1995, 'n': 1298, 'o': 1253, 'p': 1300, 'q': 1300, 'r': 842, 's': 1067, 't': 803, 'u': 1298, 'v': 1212, 'w': 1675, 'x': 1212, 'y': 1212, 'z': 1075, '{': 1303, '|': 690, '}': 1303, '~': 1716}  # noqa: E501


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

    def test_cost_row_labels_end_before_the_plot(self):
        """Figure 6 row labels stay in the label column, left of the first gridline (x = 310), in DejaVu Sans."""
        left, gap = 310, 8
        for t in self.svg(6).iter("{http://www.w3.org/2000/svg}text"):
            x, y = float(t.get("x")), float(t.get("y"))
            if x >= left or not 110 <= y <= 600:
                continue
            size = float(t.get("font-size", 16))
            width = sum(DEJAVU_SANS_ADVANCE.get(ch, 2048) for ch in t.text or "") / 2048 * size
            self.assertLessEqual(x + width, left - gap, f"{t.text!r} ends at {x + width:.1f}")

    def test_cost_rows_evenly_spaced_and_inside_the_plot(self):
        """Every Figure 6 row keeps the same gap below its last label line, and every label sits above the gridline ends."""
        S = "{http://www.w3.org/2000/svg}"
        svg = self.svg(6)
        rows = sorted([float(t.get("y")) for t in g.iter(f"{S}text") if t.get("x") == "25"] for g in svg.iter(f"{S}g")
                      if g.get("data-scenario"))  # rows sit in event groups; sort into reading order
        self.assertEqual(len(rows), 9)
        gaps = [nxt[0] - cur[-1] for cur, nxt in zip(rows, rows[1:])]
        self.assertEqual(len(set(gaps)), 1, gaps)
        bottom = max(float(line.get("y2")) for line in svg.find(".//s:g[@class='ax']", NS).findall("s:line", NS))
        self.assertLessEqual(max(r[-1] for r in rows), bottom - 4)

    def test_subsea_rows_name_the_event_as_the_legend_does(self):
        labels = [t.text for t in self.svg(6).iter("{http://www.w3.org/2000/svg}text")]
        self.assertNotIn("Permanently abandon", " ".join(labels))
        for depths in ("(3,000 / 6,000 ft, 914 / 1,829 m)", "(6,000 / 9,000 ft, 1,829 / 2,743 m)"):
            self.assertIn(depths, labels)

    def test_age_labels_explained(self):
        two = " ".join(self.docs[2].itertext())
        self.assertIn("Dots show the median, and the number to the right of each line gives that median in years.", two)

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
