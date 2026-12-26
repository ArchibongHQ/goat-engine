import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import arbiter_default_held as held


class ArbiterDefaultHeldTest(unittest.TestCase):
    def test_missing_confidence_names_missing_never_invents(self):
        report = held.evaluate_rows([
            {"eventId": "sr:match:1", "market": "Over/Under",
             "outcome": "Over 1.5", "odds": 1.4},
        ])
        self.assertEqual(report["defaulted"], 1)
        row = report["rows"][0]
        self.assertEqual(row["confidence_state"], "missing")
        self.assertIsNone(row["probability"])
        self.assertTrue(row["would_default_to_half"])

    def test_recorded_confidence_kept_as_recorded(self):
        report = held.evaluate_rows([
            {"eventId": "sr:match:2", "market": "Over/Under",
             "outcome": "Over 1.5", "odds": 1.4, "confidence": 71},
        ])
        self.assertEqual(report["defaulted"], 0)
        self.assertEqual(report["rows"][0]["probability"], 0.71)
        self.assertFalse(report["rows"][0]["would_default_to_half"])

    def test_junk_and_boolean_confidence_missing(self):
        report = held.evaluate_rows([
            {"eventId": "sr:match:3", "market": "M", "outcome": "O",
             "odds": 2.0, "confidence": "junk"},
            {"eventId": "sr:match:4", "market": "M", "outcome": "O",
             "odds": 2.0, "confidence": True},
            {"eventId": "sr:match:5", "market": "M", "outcome": "O",
             "odds": 2.0, "confidence": float("nan")},
        ])
        self.assertEqual(report["defaulted"], 3)
        for row in report["rows"]:
            self.assertIsNone(row["probability"])

    def test_story_pick_counted_beside_row_pick(self):
        report = held.evaluate_rows([
            {"eventId": "sr:match:6", "market": "M", "outcome": "O",
             "odds": 2.0, "confidence": 60,
             "story_pick": {"market": "M", "outcome": "O", "odds": 2.0}},
        ])
        self.assertEqual(report["picks"], 2)
        self.assertEqual(report["defaulted"], 1)

    def test_no_pick_row_earns_no_row_and_grants_false(self):
        report = held.evaluate_rows([{"eventId": "sr:match:7"}])
        self.assertEqual(report["picks"], 0)
        self.assertEqual(report["rows"], [])
        for value in report["grants"].values():
            self.assertIs(value, False)

    def test_huge_integer_confidence_missing_lawful_beside_lands(self):
        huge = 10 ** 400
        report = held.evaluate_rows([
            {"eventId": "sr:match:8", "market": "M", "outcome": "O",
             "odds": 2.0, "confidence": huge},
            {"eventId": "sr:match:9", "market": "M", "outcome": "O",
             "odds": 2.0, "confidence": 71},
            {"eventId": "sr:match:10", "market": "M", "outcome": "O",
             "odds": 2.0, "confidence": 60,
             "story_pick": {"market": "M", "outcome": "O", "odds": 2.0,
                            "confidence": -huge}},
        ])
        self.assertEqual(report["picks"], 4)
        self.assertEqual(report["defaulted"], 2)
        huge_row, lawful_row = report["rows"][0], report["rows"][1]
        self.assertEqual(huge_row["confidence_state"], "missing")
        self.assertIsNone(huge_row["probability"])
        self.assertTrue(huge_row["would_default_to_half"])
        self.assertEqual(lawful_row["probability"], 0.71)
        story_row = report["rows"][3]
        self.assertEqual(story_row["source"], "story_pick")
        self.assertEqual(story_row["confidence_state"], "missing")
        self.assertIsNone(story_row["probability"])

    def test_huge_echo_bounded_full_length_named_short_unchanged(self):
        huge = "x" * 100000
        report = held.evaluate_rows([
            {"eventId": huge, "market": huge, "outcome": huge,
             "odds": 2.0},
            {"eventId": "sr:match:11", "market": "Over/Under",
             "outcome": "Over 1.5", "odds": 1.4, "confidence": 71},
        ])
        row = report["rows"][0]
        for field in ("event_id", "market", "outcome"):
            self.assertLessEqual(len(row[field]), 200)
            self.assertEqual(row[field + "_full_length"], 100000)
        lawful = report["rows"][1]
        self.assertEqual(lawful["event_id"], "sr:match:11")
        self.assertEqual(lawful["market"], "Over/Under")
        self.assertEqual(lawful["outcome"], "Over 1.5")
        for field in ("event_id", "market", "outcome"):
            self.assertNotIn(field + "_full_length", lawful)
        for value in report["grants"].values():
            self.assertIs(value, False)
        nested = held.evaluate_rows([
            {"eventId": ["x"] * 5000, "market": ["M"] * 5000,
             "outcome": {"O": 1}, "odds": 2.0},
        ])["rows"][0]
        self.assertIsNone(nested["event_id"])
        self.assertEqual(nested["event_id_full_length"], 5000)
        self.assertIsNone(nested["market"])
        self.assertEqual(nested["market_full_length"], 5000)
        self.assertIsNone(nested["outcome"])
        self.assertEqual(nested["outcome_full_length"], 1)

    def test_malformed_rows_do_not_crash(self):
        report = held.evaluate_rows([None, "junk", 7,
                                     {"story_pick": "junk"}])
        self.assertEqual(report["picks"], 0)


if __name__ == "__main__":
    unittest.main()
