"""F-349: labelled board-only selections scored separately, never headline.

Peter, 12 Dec 2026, option A: every fixture market, labels, slip
eligibility separate, labelled scored separately never headline.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import build_scorecard
import calibration_sample
import morning_scoring
import rolling
import scoring


def verdict(eid, labelled=False, outcome="Home"):
    v = {"eventId": eid, "home": "A", "away": "B", "league": "L",
         "level": "Senior", "verdict": "SELECTION", "market": "1X2",
         "outcome": outcome, "market_family": "1x2", "odds": 2.0,
         "confidence": 60.0, "raw_prob": 60.0, "raw_edge": 10.0,
         "combined_score": 50.0, "thin_data": False,
         "gate_labels": ["negative_ev"] if labelled else [],
         "slip_eligible": not labelled,
         "slip_ineligible_reason": "gate_labels:negative_ev" if labelled else None}
    return v


RESULTS = {
    "sr:match:1": {"home_score": 2, "away_score": 0, "ht_home": 1, "ht_away": 0},
    "sr:match:2": {"home_score": 0, "away_score": 2, "ht_home": 0, "ht_away": 1},
    "sr:match:3": {"home_score": 0, "away_score": 1, "ht_home": 0, "ht_away": 0},
}


class LabelledScoring(unittest.TestCase):
    def setUp(self):
        # 1 clean win, 2 labelled losses: headline must be 1/1, not 1/3.
        vs = [verdict("sr:match:1"),
              verdict("sr:match:2", labelled=True),
              verdict("sr:match:3", labelled=True)]
        self.rows, self.summary = scoring.score_board(vs, RESULTS, {})

    def test_headline_excludes_labelled(self):
        o = self.summary["overall"]
        self.assertEqual((o["n"], o["n_graded"], o["n_win"], o["n_loss"]),
                         (1, 1, 1, 0))
        self.assertEqual(o["hit_rate"], 1.0)
        lab = self.summary["labelled_separate"]
        self.assertEqual((lab["n"], lab["n_graded"], lab["n_loss"]), (2, 2, 2))
        self.assertEqual(lab["hit_rate"], 0.0)
        self.assertEqual(lab["gate_label_counts"], {"negative_ev": 2})
        self.assertEqual(self.summary["all_selections"]["n"], 3)
        self.assertEqual(self.summary["coverage"]["n_labelled"], 2)
        self.assertEqual(self.summary["coverage"]["n_headline"], 1)

    def test_calibration_and_splits_headline_only(self):
        self.assertEqual(self.summary["calibration"].get("n"), 1)
        self.assertEqual(
            self.summary["labelled_separate"]["calibration"].get("n"), 2)
        splits = scoring.build_scorecard_splits(self.rows)
        self.assertEqual(sum(r["n"] for r in splits["by_league"]), 1)
        self.assertEqual(sum(r["n"] for r in splits["by_confidence_band"]), 1)
        self.assertEqual(self.summary["by_market_family"]["1x2"]["n"], 1)

    def test_rows_carry_labels(self):
        lab = [r for r in self.rows if r["labelled"]]
        self.assertEqual(len(lab), 2)
        self.assertTrue(all(r["slip_eligible"] is False for r in lab))
        self.assertTrue(all(r["gate_labels"] == ["negative_ev"] for r in lab))

    def test_legacy_unstamped_is_headline(self):
        self.assertFalse(scoring.is_labelled({"verdict": "SELECTION"}))
        self.assertTrue(scoring.is_labelled({"slip_eligible": False}))
        self.assertTrue(scoring.is_labelled({"gate_labels": ["x"]}))

    def test_morning_tracker_headline_only(self):
        scores = {"picks": self.rows, "summary": self.summary, "slips": {}}
        rec = morning_scoring.build_day_record(
            "2026-12-12", "/tmp/x", scores, None, "", None, "verdicts.json")
        self.assertEqual(rec["picks"]["selections"], 1)
        self.assertEqual(rec["picks"]["win"], 1)
        self.assertEqual(rec["labelled_separate"]["selections"], 2)
        self.assertEqual(rec["labelled_separate"]["loss"], 2)
        strip = morning_scoring.build_postmortem(
            "2026-12-12", "/tmp/x", scores, None, rec)
        self.assertEqual(strip["headline"]["selections"], 1)
        self.assertEqual(strip["labelled_separate"]["selections"], 2)

    def test_rolling_and_calibration_sample(self):
        o = rolling._overall_from_picks(self.rows)
        self.assertEqual((o["n"], o["n_win"]), (1, 1))
        counts = calibration_sample.sample_counts([{
            "date": "2026-12-12", "board": "delivered",
            "picks": {"selections": 1, "graded": 1, "win": 1, "loss": 0},
            "labelled_separate": {"selections": 2, "graded": 2}}])
        self.assertEqual(counts["after"]["graded"], 1)
        self.assertEqual(counts["after"]["labelled_graded"], 2)

    def test_scorecard_renders_labelled_separate(self):
        data = {"scores": {"summary": self.summary}, "picks": self.rows,
                "slip_odds_for": lambda n: (None, None)}
        html = build_scorecard.section_s1(data)
        self.assertIn("Labelled board-only (separate)", html)
        self.assertIn("never enter the headline", html)
        row = build_scorecard.fixture_row_html(
            [r for r in self.rows if r["labelled"]][0])
        self.assertIn("labelled board-only", row)


if __name__ == "__main__":
    unittest.main()
