import json, os, subprocess, sys, tempfile, unittest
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
    def test_family_field_echo_bounded_full_length_named(self):
        report = census_probability_shapes([
            {"family": "f" * 100000, "field": "x" * 100000, "value": 0.71},
            {"family": ["a"] * 5000, "field": {"k": "v"}, "value": 0.71},
            {"family": "lawful", "field": "probability", "value": 0.71},
        ])
        first, second, third = report["rows"]
        self.assertEqual(len(first["family"]), 200)
        self.assertEqual(first["family_full_length"], 100000)
        self.assertEqual(len(first["field"]), 200)
        self.assertEqual(first["field_full_length"], 100000)
        self.assertEqual(second["family"], "")
        self.assertEqual(second["family_full_length"], 5000)
        self.assertEqual(second["field"], "")
        self.assertEqual(second["field_full_length"], 1)
        self.assertEqual(third["family"], "lawful")
        self.assertNotIn("family_full_length", third)
        self.assertNotIn("field_full_length", third)
    def test_non_list_and_string_input_refused_by_name(self):
        for rows, reason in [("abc", "rows_string"), ({"a": 1}, "rows_not_list"),
                             (42, "rows_not_list"), (None, "rows_not_list")]:
            report = census_probability_shapes(rows)
            self.assertEqual(report["rows"], [])
            self.assertEqual(report["counts"], {})
            self.assertEqual(report["input_refused"], reason)
            self.assertTrue(all(v is False for v in report["grants"].values()))
    def test_cli_bad_json_and_no_argument_exit_two_named(self):
        script = os.path.join(os.path.dirname(__file__), "..", "percent_probability_held.py")
        no_arg = subprocess.run([sys.executable, script], capture_output=True, text=True)
        self.assertEqual(no_arg.returncode, 2)
        self.assertIn("refused", no_arg.stderr)
        self.assertNotIn("Traceback", no_arg.stderr)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            handle.write("{not json")
            path = handle.name
        try:
            bad = subprocess.run([sys.executable, script, path],
                                 capture_output=True, text=True)
        finally:
            os.unlink(path)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("invalid_json", bad.stderr)
        self.assertNotIn("Traceback", bad.stderr)
    def test_cli_lawful_json_unchanged(self):
        script = os.path.join(os.path.dirname(__file__), "..", "percent_probability_held.py")
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(self.rows(), handle)
            path = handle.name
        try:
            run = subprocess.run([sys.executable, script, path],
                                 capture_output=True, text=True)
        finally:
            os.unlink(path)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["counts"]["percent_number"], 1)
if __name__ == "__main__":
    unittest.main()
