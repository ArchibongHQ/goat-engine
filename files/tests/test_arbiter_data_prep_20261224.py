"""Arbiter and data preparation rulings, 24 Dec 2026.

Both Halves Under 1.5 No is allowed and Yes is banned. Support
counts bind to the exact slip leg. Deterministic fallback is
printed in plain words on the board.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card
import arbiter_live
import arbiter_slips
import build_report


class BothHalvesRuling(unittest.TestCase):
    def leg(self, outcome):
        return {"market_name": "Both Halves Under X.5",
                "market": "Both Halves Under X.5",
                "specifier": "total=1.5", "outcome": outcome}

    def test_no_allowed_yes_banned_everywhere(self):
        self.assertFalse(arbiter_card.is_banned_leg(self.leg("No")))
        self.assertTrue(arbiter_card.is_banned_leg(self.leg("Yes")))
        self.assertFalse(arbiter_slips._excluded_direction(
            self.leg("No")))
        self.assertTrue(arbiter_slips._excluded_direction(
            self.leg("Yes")))
        self.assertFalse(hasattr(
            arbiter_card, "is_pending_direction_leg"))


class ExactLegSupport(unittest.TestCase):
    def test_alternative_market_does_not_inherit_support(self):
        picks = [{"event_id": "sr:1", "market": "Over/Under",
                  "specifier": "total=2.5", "outcome": "Over 2.5",
                  "support_label": "supported"}]
        slips = [{"legs": [
            {"event_id": "sr:1", "market": "Over/Under",
             "specifier": "total=2.5", "outcome": "Over 2.5"},
            {"event_id": "sr:1", "market": "Both Halves Under X.5",
             "specifier": "total=1.5", "outcome": "No"},
            {"event_id": "sr:missing", "market": "1X2",
             "specifier": "", "outcome": "Home"},
        ]}]
        counts = arbiter_live.slip_support_composition(slips, picks)
        self.assertEqual(counts["legs"], 3)
        self.assertEqual(counts["supported"], 1)
        self.assertEqual(counts["leg_mismatch"], 1)
        self.assertEqual(counts["unverifiable"], 1)
        self.assertEqual(counts["missing_verdict"], 1)


class FallbackDisclosure(unittest.TestCase):
    def test_plain_counts_and_exact_leg_support(self):
        verdicts = [
            {"eventId": "sr:1", "verdict": "SELECTION",
             "market": "Over/Under", "specifier": "total=2.5",
             "outcome": "Over 2.5",
             "arbiter": {"decision_cohort":
                             "deterministic_fallback_degraded",
                         "judge_route": "deterministic_fallback",
                         "judge_model":
                             "deterministic-evidence-checker-v1",
                         "judge_degraded": True,
                         "judge_error_kind":
                             "no_judge_checker_injected",
                         "judge_fallback_cause":
                             "no_judge_checker_injected",
                         "judge_triggers": ["disagreement"],
                         "model_fact_check_ran": False},
             "goal_verifier": {"evidence_audit": {
                 "verdict": "SUPPORTED",
                 "evidence_key": {
                     "eventId": "sr:1", "market": "Over/Under",
                     "specifier": "total=2.5",
                     "outcome": "Over 2.5", "odds": 1.9}}},
             "odds": 1.9},
            {"eventId": "sr:2", "verdict": "SELECTION",
             "market": "1X2", "specifier": "", "outcome": "Home",
             "arbiter": {"decision_cohort": "no_trigger",
                         "judge_route": "deterministic_fast_path",
                         "judge_model":
                             "deterministic-evidence-checker-v1",
                         "judge_triggers": [],
                         "model_fact_check_ran": False},
             "odds": 2.0},
        ]
        slips = [{"name": "Steady 5", "legs": [
            {"eventId": "sr:1", "market": "Over/Under",
             "specifier": "total=2.5", "outcome": "Over 2.5"},
            {"eventId": "sr:1", "market": "1X2",
             "specifier": "", "outcome": "Home"},
        ]}]
        line = build_report.arbiter_disclosure_line(verdicts, slips)
        self.assertIn("deterministic fallback decided 1 of 2", line)
        self.assertIn("no model fact check ran", line)
        self.assertIn("no_judge_checker_injected", line)
        self.assertIn("exact slip legs 2", line)
        self.assertIn("supported 1", line)
        self.assertIn("leg mismatch 1", line)


if __name__ == "__main__":
    unittest.main()
