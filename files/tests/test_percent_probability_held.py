import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from percent_probability_held import census_probability_shapes

class PercentHeldTests(unittest.TestCase):
    def rows(self):
        return [
            {"family": "live_odds_consensus", "field": "fair_probs", "value": 0.71},
            {"family": "fixture_intel_panel", "field": "lean_probability", "value": 71},
            {"family": "fixture_intel_panel", "field": "lean_probability", "value": "71"},
            {"family": "fixture_intel_panel", "field": "lean_probability", "value": "0.71"},
            {"family": "fixture_intel_panel", "field": "lean_probability", "value": 1.5},
            {"family": "gemini_odds_gap_fill", "field": "odds_estimate_probability", "value": "71%"},
            {"family": "gemini_odds_gap_fill", "field": "probability", "value": 100},
            {"family": "gemini_odds_gap_fill", "field": "probability", "value": True},
        ]
    def test_shapes_named_and_grants_false(self):
        report = census_probability_shapes(self.rows())
        shapes = [r["shape"] for r in report["rows"]]
        self.assertEqual(shapes, ["fraction", "percent_number", "string_percent",
            "string_fraction", "ambiguous_small_number", "refused", "refused", "refused"])
        self.assertEqual(report["rows"][0]["parsed"], 0.71)
        self.assertEqual(report["rows"][1]["parsed"], 0.71)
        self.assertEqual(report["rows"][4]["parsed"], 0.015)
        self.assertTrue(report["rows"][4]["would_vote"])
        self.assertFalse(report["rows"][5]["would_vote"])
        self.assertEqual(report["counts"]["percent_number"], 1)
        self.assertTrue(all(v is False for v in report["grants"].values()))
        self.assertIn("Peter", report["rule_decision"])
    def test_malformed_rows_do_not_crash(self):
        report = census_probability_shapes([None, "x", {}, {"value": 10**400}])
        self.assertEqual(len(report["rows"]), 4)
        self.assertTrue(all(not r["would_vote"] for r in report["rows"]))
if __name__ == "__main__":
    unittest.main()
