"""Combined reports research grounding owner lane tests.

The statistics inventory spine must name coverage tiers, freshness
rules, fallback order, the minimum dataset, the expansion order,
and the gaps watchlist from board data only. The reliability
picture must draw from scored picks when they exist and name the
honest gap when they do not. Nothing may claim calibrated
confidence before the scored days gate.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import stats_inventory_spine as spine


def verdict(**over):
    row = {"verdict": "SELECTION", "odds": 1.8,
           "elo_home": 1500, "elo_away": 1450,
           "odds_retrieved_at": "2026-12-20T08:00:00Z"}
    row.update(over)
    return row


class SpineTests(unittest.TestCase):
    def test_gaps_named_not_invented(self):
        record = spine.build_spine({}, [verdict(), verdict()])
        self.assertIn("xG", record["gaps_watchlist"])
        self.assertIn("weather", record["gaps_watchlist"])
        self.assertNotIn("Elo", record["gaps_watchlist"])
        html = spine.render_html({}, [verdict(), verdict()])
        self.assertIn("Statistics inventory spine", html)
        self.assertIn("not publicly available", html)
        self.assertIn("Minimum dataset", html)
        self.assertIn("Gaps watchlist in expansion order", html)

    def test_minimum_dataset_missing_named(self):
        rows = [{"verdict": "NO_BET"}]
        record = spine.build_spine({}, rows)
        self.assertIn("Elo", record["minimum_missing"])
        html = spine.render_html({}, rows)
        self.assertIn("must read as thin", html)

    def test_expansion_order_stable(self):
        record = spine.build_spine({}, [])
        self.assertEqual(record["expansion_order"][0], "odds")
        self.assertEqual(record["fixtures"], 0)

    def test_no_banned_dash(self):
        html = spine.render_html({}, [verdict()])
        self.assertNotIn("\u2014", html)
        self.assertNotIn("\u2013", html)


class ReliabilityTests(unittest.TestCase):
    def picks(self):
        rows = []
        for i in range(40):
            rows.append({"raw_prob": 70, "odds": 1.5,
                         "grade": {"outcome": "W" if i < 28 else "L"}})
        for i in range(40):
            rows.append({"raw_prob": 40, "odds": 2.4,
                         "grade": {"outcome": "W" if i < 16 else "L"}})
        return rows

    def test_picture_and_decomposition(self):
        record, reason = spine.reliability_record(self.picks())
        self.assertIsNone(reason)
        self.assertEqual(record["n"], 80)
        decomp = record["decomposition"]
        self.assertAlmostEqual(
            decomp["mcb"] - decomp["dsc"] + decomp["unc"],
            decomp["brier"], places=3)
        html = spine.render_html({}, [verdict()], picks=self.picks())
        self.assertIn("<svg", html)
        self.assertIn("Brier decomposition", html)
        self.assertIn("never a calibrated claim", html)

    def test_no_scored_picks_names_gap(self):
        record, reason = spine.reliability_record([])
        self.assertIsNone(record)
        self.assertIn("interim agent judgement", reason)
        html = spine.render_html({}, [verdict()], picks=None)
        self.assertIn("Reliability picture unavailable", html)
        self.assertNotIn("<svg", html)


class WiringTests(unittest.TestCase):
    def test_board_builder_calls_spine(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "build_report.py")
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("stats_inventory_spine.render_html", source)

    def test_manifest_carries_module(self):
        import json
        path = os.path.join(os.path.dirname(__file__), "..",
                            "gate_modules_manifest.json")
        with open(path, encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertIn("stats_inventory_spine.py",
                      manifest["import_closure"])
        self.assertIn("calibration_diagnostics.py",
                      manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
