import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import lean_word_held as held


class TestLeanWordHeld(unittest.TestCase):
    def test_bare_lean_invented_maximum_named(self):
        report = held.evaluate([
            {"family": "google_ai_mode",
             "value": {"lean": "home"}},
            {"family": "google_ai_mode",
             "value": {"lean": "away"}},
            {"family": "google_ai_mode",
             "value": {"score": 0.5, "lean": "home"}},
            {"family": "google_ai_mode",
             "value": {"lean": "home",
                       "lean_probability": 0.71}},
            {"family": "google_ai_mode",
             "value": {"score": "junk", "lean": "home"}},
            {"family": "google_ai_mode", "value": {}},
            "junk",
        ])
        self.assertEqual(report["total"], 7)
        self.assertEqual(report["restored_invented_maximum"], 3)
        # Decision site defaults even beside a junk score.
        self.assertEqual(report["decision_invented_default"], 4)
        self.assertEqual(report["recorded"], 2)
        self.assertEqual(report["blocked_invalid_numeric"], 1)
        self.assertEqual(report["malformed"], 1)
        rows = report["rows"]
        self.assertEqual(rows[0]["restored_raw_lean"], 1.0)
        self.assertEqual(rows[1]["restored_raw_lean"], -1.0)
        self.assertEqual(rows[0]["decision_probability"], 0.62)
        self.assertEqual(rows[2]["restored_raw_lean"], 0.5)
        self.assertEqual(rows[3]["decision_probability"], 0.71)
        self.assertTrue(all(
            value is False for value in report["grants"].values()))
        self.assertIn("Peter", report["rule_decision"])

    def test_live_parser_and_probs_sources_mirrored(self):
        huge = 10 ** 400
        report = held.evaluate([
            {"family": "f", "value": {"lean": "home",
                                      "lean_probability": 71}},
            {"family": "f", "value": {"lean": "home",
                                      "lean_probability": "71"}},
            {"family": "f", "value": {"lean": "home",
                                      "lean_probability": huge}},
            {"family": "f", "value": {"lean": "home",
                                      "probability": 0.71,
                                      "outcome": "Home"}},
            {"family": "f", "value": {"lean": "home",
                                      "odds_estimate_probability": 71,
                                      "outcome": "Home"}},
            {"family": "f", "value": {"lean": "home",
                                      "odds_by_outcome": {
                                          "Home": 1.4, "Away": 2.8}}},
            {"family": "f", "value": {"lean": "home"}},
        ])
        rows = report["rows"]
        self.assertEqual(rows[0]["decision_probability"], 0.71)
        self.assertEqual(rows[1]["decision_probability"], 0.71)
        self.assertEqual(rows[0]["decision_reading"], "recorded")
        self.assertIsNone(rows[2]["decision_probability"])
        self.assertEqual(rows[2]["decision_reading"], "overflow")
        self.assertEqual(report["decision_overflow"], 1)
        for row in rows[3:6]:
            self.assertIsNone(row["decision_probability"])
            self.assertEqual(row["decision_reading"],
                             "suppressed_by_probs")
        self.assertEqual(rows[6]["decision_probability"], 0.62)
        self.assertEqual(report["decision_invented_default"], 1)
        self.assertTrue(all(
            value is False for value in report["grants"].values()))

    def test_non_list_refused_grants_false(self):
        report = held.evaluate("home")
        self.assertEqual(report["total"], 0)
        self.assertEqual(report["malformed"], 1)
        self.assertTrue(all(
            value is False for value in report["grants"].values()))

    def test_recorded_counts_rows_not_readings(self):
        report = held.evaluate([
            {"family": "f", "value": {"lean": "home",
                                      "score": 0.5,
                                      "lean_probability": 0.71}},
            {"family": "f", "value": {"lean": "home",
                                      "score": 0.5}},
            {"family": "f", "value": {"lean": "home",
                                      "lean_probability": 0.71}},
            {"family": "f", "value": {"lean": "home"}},
        ])
        # One row with both readings is one recorded row.
        self.assertEqual(report["recorded"], 3)
        self.assertEqual(report["recorded_readings"], 4)
        self.assertEqual(report["recorded_rows"], 3)

    def test_ignored_invalid_fields_named_like_live(self):
        # Live restored code names each malformed score field
        # on the contribution, even beside a valid recorded
        # score. The held census must not lose that name.
        report = held.evaluate([
            {"family": "f", "value": {"lean": "home",
                                      "score": 0.5,
                                      "lean_score": "junk"}},
            {"family": "f", "value": {"lean": "home",
                                      "score": True,
                                      "lean_score": -0.25}},
            {"family": "f", "value": {"lean": "home",
                                      "score": "junk"}},
            {"family": "f", "value": {"lean": "home",
                                      "score": 0.5}},
        ])
        rows = report["rows"]
        self.assertEqual(rows[0]["ignored_invalid_fields"],
                         ["lean_score"])
        self.assertEqual(rows[0]["restored_raw_lean"], 0.5)
        self.assertEqual(rows[1]["ignored_invalid_fields"],
                         ["score"])
        self.assertEqual(rows[1]["restored_raw_lean"], -0.25)
        self.assertEqual(rows[2]["ignored_invalid_fields"],
                         ["score"])
        self.assertEqual(rows[2]["reading"],
                         "blocked_invalid_numeric")
        self.assertNotIn("ignored_invalid_fields", rows[3])
        # Site counters count each row once per site.
        self.assertEqual(report["blocked_invalid_numeric"], 1)
        self.assertEqual(report["recorded_rows"], 3)


if __name__ == "__main__":
    unittest.main()
