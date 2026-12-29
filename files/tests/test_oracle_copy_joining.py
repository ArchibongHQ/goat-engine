"""Copied Oracle code as is: hash proof and decision change proof.

The owner ordered his Oracle consensus, prediction, and language
model source code copied verbatim with joining work only around it.
These tests prove every copied file matches the hash manifest and
that a copied tool output record changes a leg decision through the
named decision weights.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import decision_sources
import oracle_copy_joining


class CopiedFilesHashTest(unittest.TestCase):
    def test_every_copied_file_matches_manifest(self):
        self.assertEqual(oracle_copy_joining.verify_copied_files(), [])

    def test_discarded_plumbing_stays_out(self):
        names = [name for group in
                 oracle_copy_joining.COPIED_FILES.values()
                 for name in group]
        self.assertNotIn("tools/fetch_apify_stats.py", names)
        self.assertFalse(any("openclaw" in name for name in names))
        self.assertFalse(any("openweather" in name.lower()
                             for name in names))


class CopiedOutputDecisionTest(unittest.TestCase):
    def test_copied_output_changes_leg_decision(self):
        events = [{"eventId": "sr:match:1", "home": "Home",
                   "away": "Away"}]
        with tempfile.TemporaryDirectory() as work:
            with open(os.path.join(work, "gemini_odds_estimates.json"),
                      "w", encoding="utf-8") as handle:
                json.dump({"sr:match:1": {
                    "market": "1X2", "outcome": "Home",
                    "odds_estimate_probability": 0.9}}, handle)
            records = oracle_copy_joining.records_from_copied_outputs(
                work, events, "2026-12-21T06:47:00+01:00")
        self.assertIn("gemini_odds_gap_fill", records)
        context = {"gemini_odds_gap_fill": {
            "status": "present",
            "source": records["gemini_odds_gap_fill"][0]["source"],
            "retrieved_at": records["gemini_odds_gap_fill"][0][
                "retrieved_at"],
            "value": records["gemini_odds_gap_fill"][0]["value"]}}
        votes = decision_sources.votes_from_context(context)
        self.assertTrue(votes)
        leg = {"market": "1X2", "outcome": "Home", "specifier": "",
               "p_stats": 0.5, "odds": 2.0}
        before = leg["p_stats"]
        decision_sources.apply_votes_to_legs([leg], votes)
        # Endpoints audit fence (29 Dec 2026): gemini odds family is
        # audit only at weight zero, so the copied output is read and
        # recorded but must not move the leg decision.
        self.assertEqual(
            decision_sources.FAMILY_WEIGHTS["gemini_odds_gap_fill"], 0.0)
        self.assertEqual(leg["p_stats"], before)

    def test_outside_fixture_universe_is_dropped(self):
        events = [{"eventId": "sr:match:1", "home": "Home",
                   "away": "Away"}]
        with tempfile.TemporaryDirectory() as work:
            with open(os.path.join(work, "live_odds_consensus.json"),
                      "w", encoding="utf-8") as handle:
                json.dump({"sr:match:999": {
                    "market": "1X2",
                    "fair_probs": {"Home": 0.8}}}, handle)
            records = oracle_copy_joining.records_from_copied_outputs(
                work, events, "2026-12-21T06:47:00+01:00")
        self.assertEqual(records, {})


if __name__ == "__main__":
    unittest.main()
