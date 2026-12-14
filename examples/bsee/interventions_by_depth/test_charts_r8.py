"""Check the SVG geometry, tooltip values and script-free fragments against the CSVs."""

import csv
import math
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from charts_r8 import fragments

SOURCE = Path(__file__).resolve().parent / "output"
NS = {"s": "http://www.w3.org/2000/svg"}


def records(name):
    with (SOURCE / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


class ChartTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = {n: ET.fromstring(s) for n, s in fragments(SOURCE).items()}

    def test_fragment_contract(self):
        self.assertEqual(set(self.docs), {1, 2, 3, 4, 5, 6})
        for number, doc in self.docs.items():
            self.assertEqual(doc.get("id"), f"figure-{number}")
            svg = doc.find("s:svg", NS)
            if svg is None:
                svg = doc.find(".//s:svg", NS)
            self.assertEqual((svg.get("class"), svg.get("role")), ("ix", "group"))
            self.assertTrue(svg.get("data-kind"))
            keys = svg.findall(".//s:g[@class='lg']", NS)
            bands = [g.get("data-band") for g in keys]
            series = svg.findall(".//s:g[@class='sr']", NS)
            self.assertEqual(set(bands), {g.get("data-band") for g in series})
            self.assertEqual(len(set(bands)), len(bands))
            self.assertGreater(len(bands), 1)
            self.assertTrue(all("aria-pressed" not in g.attrib for g in keys))
            self.assertTrue(doc.findtext(".//figcaption/p"))
            self.assertNotIn("\u2014", ET.tostring(doc, encoding="unicode"))

    def test_histogram_counts_and_stacks(self):
        table = records("life_cycle_life_histogram.csv")
        expected = {(r["well_type"], r["status"], r["bin_start_years"]): r["wells"]
                    for r in table if r["well_type"] in ("development", "exploration")}
        seen = {}
        for panel in self.docs[1].findall(".//s:g[@class='pn']", NS):
            bottom = float(panel.get("data-bottom"))
            top = float(panel.get("data-top"))
            ticks = panel.findall("s:g[@class='ax']/s:text", NS)
            ymax = float(ticks[-1].text.replace(",", ""))
            previous = {}
            for group in panel.findall("s:g[@class='sr']", NS):
                for bar in group.findall("s:rect[@class='b']", NS):
                    key = (panel.get("data-type"), group.get("data-band"), bar.get("data-i"))
                    value = expected[key]
                    self.assertNotIn(key, seen)
                    seen[key] = bar.get("data-v")
                    height = int(value) * (bottom - top) / ymax
                    i = key[-1]
                    self.assertAlmostEqual(float(bar.get("height")), height, delta=.011)
                    previous[i] = previous.get(i, bottom) - height
                    self.assertAlmostEqual(float(bar.get("y")), previous[i], delta=.011)
                    n = int(value)  # display: thousands separators, singular for one well
                    self.assertIn(f"{n:,} well" + ("" if n == 1 else "s"), bar.findtext("s:title", namespaces=NS))
        self.assertEqual(seen, expected)

    def test_stage_marks(self):
        doc = self.docs[2]
        reach = records("life_cycle_stage_reach.csv")
        ages = records("life_cycle_event_ages.csv")
        marks = doc.findall(".//s:rect[@data-stage]", NS)
        self.assertEqual(len(marks), 14)
        expected_stages = {"drilling", "sidetrack or bypass", "light intervention",
                           "heavy intervention", "intervention, light or heavy not established",
                           "temporary abandonment", "permanent abandonment"}
        for kind in ("development", "exploration"):
            self.assertEqual({m.get("data-stage") for m in marks if m.get("data-type") == kind},
                             expected_stages)
        for mark in marks:
            stage, kind = mark.get("data-stage"), mark.get("data-type")
            row = next(r for r in reach if r["stage"] == stage and
                       r["group"] == f"{kind} wells first drilled 2005-2025")
            self.assertIn(f"({float(row['share_percent']):.1f}%)", mark.findtext("s:title", namespaces=NS))
            self.assertAlmostEqual(float(mark.get("width")), float(row["share_percent"]) * 2.6,
                                   delta=.011)
        age_marks = doc.findall(".//s:g[@class='age']", NS)
        self.assertEqual({(m.get("data-type"), m.get("data-stage")) for m in age_marks},
                         {(k, s) for k in ("development", "exploration") for s in expected_stages})
        self.assertEqual(len(age_marks), 14)
        axis = doc.find(".//s:g[@id='c6-2-age-axis']", NS)
        grid = axis.findall("s:line", NS)
        origin = float(grid[0].get("x1"))
        top_age = int(axis.findall("s:text", NS)[-1].text)  # the axis runs to its last tick label
        per_year = (float(grid[-1].get("x1")) - origin) / top_age
        for mark in age_marks:
            stage, kind = mark.get("data-stage"), mark.get("data-type")
            dot = mark.find("s:circle", NS)
            if stage == "drilling":
                self.assertEqual(float(dot.get("cx")), origin)
                self.assertIn("first spud", mark.findtext("s:title", namespaces=NS))
                continue
            row = next(r for r in ages if r["well_type"] == kind and r["stage"] == stage)
            line = mark.find("s:line", NS)
            for field, coord in (("q25_years", line.get("x1")), ("median_years", dot.get("cx")),
                                 ("q75_years", line.get("x2"))):
                self.assertIn(f"{float(row[field]):.1f} years", mark.findtext("s:title", namespaces=NS))
                self.assertTrue(math.isclose(float(coord), origin + float(row[field]) * per_year,
                                             abs_tol=.011))


if __name__ == "__main__":
    unittest.main()
