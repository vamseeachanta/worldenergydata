"""Check every Figure 5 share and Figure 6 cost against the source CSVs."""

import csv
import math
import unittest
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

from charts_r8_units_cost import fig5, fig6, million


SOURCE = Path(__file__).resolve().parent / "output"


def read_csv(name):
    with (SOURCE / name).open(encoding="utf-8", newline="") as csv_file:
        return list(csv.DictReader(csv_file))


class UnitsAndCostsTest(unittest.TestCase):
    def test_unit_share_geometry_and_values(self):
        figure = ET.fromstring(ET.tostring(fig5(SOURCE)))
        expected = {
            (row["event"], row["band"], row["unit_category"]): row
            for row in read_csv("unit_type_shares.csv")
            if row["period"] == "2025" and int(row["total_approvals"]) > 0
        }
        panels = figure.findall(".//{*}g[@data-event]")
        self.assertEqual(len(panels), 2)
        seen = set()
        for panel in panels:
            event = panel.get("data-event")
            expected_totals = [
                f"n={int(row['total_approvals']):,}" for (family, _, unit), row in expected.items()
                if family == event and unit == "wireline unit"
            ]
            self.assertCountEqual(
                [t.text for t in panel.findall("./{*}text") if t.text.startswith("n=")],
                expected_totals,
            )
            ticks = panel.findall("./{*}g[@class='ax']/{*}line")
            start = float(ticks[0].get("x1"))
            width = float(ticks[-1].get("x1")) - start
            band_offsets = {}
            for series in panel.findall("./{*}g[@class='sr']"):
                expected_labels = []
                for rect in series.findall(".//{*}rect[@data-depth]"):
                    band = rect.get("data-depth")
                    key = (event, band, series.get("data-band"))
                    self.assertNotIn(key, seen)
                    seen.add(key)
                    row = expected[key]
                    tip = rect.findtext("{*}title")
                    self.assertIn(f"{float(row['share_percent']):.1f}%", tip)
                    self.assertIn(f"{row['approvals']} of {row['total_approvals']}", tip)
                    self.assertEqual(rect.get("data-v"), row["share_percent"])
                    self.assertAlmostEqual(float(rect.get("width")), width * float(row["share_percent"]) / 100, delta=0.002)
                    self.assertAlmostEqual(float(rect.get("x")), band_offsets.get(band, start), delta=0.01)
                    band_offsets[band] = float(rect.get("x")) + float(rect.get("width"))
                    percent = Decimal(row["share_percent"])
                    if percent >= 7:
                        expected_labels.append(f"{percent:.1f}%")
                self.assertCountEqual([t.text for t in series.findall("./{*}text")], expected_labels)
        self.assertEqual(seen, expected.keys())
        self.assertEqual(len(figure.findall(".//{*}g[@class='lg']")), 10)

    def test_cost_ranges_and_unpriced_row(self):
        figure = ET.fromstring(ET.tostring(fig6(SOURCE)))
        expected = {row["scenario_id"]: row for row in read_csv("cost_table.csv")}
        scenarios = figure.findall(".//{*}g[@data-scenario]")
        self.assertCountEqual([mark.get("data-scenario") for mark in scenarios], expected)
        ticks = figure.findall(".//{*}g[@class='ax']/{*}line")
        x_min = float(ticks[0].get("x1"))
        x_max = float(ticks[-1].get("x1"))

        def x(usd):
            return x_min + (x_max - x_min) * math.log(float(usd) / 200000) / math.log(100)

        for mark in scenarios:
            row = expected[mark.get("data-scenario")]
            bar = mark.find("{*}line")
            diamond = mark.find("{*}polygon")
            if row["pricing_method"] == "not priced":
                self.assertIsNone(bar)
                self.assertIsNone(diamond)
                self.assertIn("not priced", " ".join(mark.itertext()).lower())
                continue
            desc = mark.findtext("{*}title")
            visible_values = []
            for field in ("low_usd", "base_usd", "high_usd"):
                self.assertIn(f"USD {million(row[field])} million", desc)
                millions = Decimal(row[field]) / Decimal(1000000)
                precision = max(0, 1 - millions.adjusted())
                visible_values.append(f"{millions:.{precision}f}")
            self.assertIn(" / ".join(visible_values), [t.text for t in mark.findall("{*}text")])
            self.assertAlmostEqual(float(bar.get("x1")), x(row["low_usd"]), delta=0.01)
            self.assertAlmostEqual(float(bar.get("x2")), x(row["high_usd"]), delta=0.01)
            xs = [float(pair.split(",")[0]) for pair in diamond.get("points").split()]
            self.assertAlmostEqual((min(xs) + max(xs)) / 2, x(row["base_usd"]), delta=0.01)
        self.assertEqual(len(figure.findall(".//{*}g[@class='lg']")), 2)


if __name__ == "__main__":
    unittest.main()

