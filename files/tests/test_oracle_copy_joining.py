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
            "value": records["gemini_odds_gap_fill"][0]["value"]}}
        votes = decision_sources.votes_from_context(context)
        self.assertTrue(votes)
        leg = {"market": "1X2", "outcome": "Home", "specifier": "",
               "p_stats": 0.5, "odds": 2.0}
        before = leg["p_stats"]
        decision_sources.apply_votes_to_legs([leg], votes)
        self.assertGreater(leg["p_stats"], before)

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


class GoogleAiModeSummaryBridgeTest(unittest.TestCase):
    """The summary shape google_ai_mode.py writes must reach the
    reader. Accepted validated fields become one record per exact
    fixture. Odds and expected goals values refuse at this bridge
    so nothing is counted twice. Zero accepted stays missing."""

    EVENTS = [{"eventId": "sr:match:1", "home": "Home",
               "away": "Away"}]
    AT = "2026-12-26T01:20:00+01:00"

    def _read(self, payload):
        refusals = []
        with tempfile.TemporaryDirectory() as work:
            with open(os.path.join(work, "google_ai_mode.json"),
                      "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            records = oracle_copy_joining.records_from_copied_outputs(
                work, self.EVENTS, self.AT, refusals=refusals)
        return records, refusals

    def _summary(self, rows, date="2026-12-26"):
        return {"date": date,
                "generatedAt": "2026-12-26T00:20:00Z",
                "consumption_records": rows}

    def test_accepted_summary_rows_reach_reader(self):
        records, refusals = self._read(self._summary([
            {"eventId": "sr:match:1", "field": "recent_results",
             "unit_id": "Home", "accepted": 1, "answered": 1,
             "parsed": 1},
            {"eventId": "sr:match:1", "field": "injuries",
             "unit_id": "Away", "accepted": 2, "answered": 2,
             "parsed": 2}]))
        self.assertEqual(refusals, [])
        rows = records["google_ai_mode"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["eventId"], "sr:match:1")
        fields = [f["field"] for f in rows[0]["value"]["fields"]]
        self.assertEqual(fields, ["recent_results", "injuries"])
        # Provenance retained for audit, no tag in consumption.
        self.assertIn("google_ai_mode.json", rows[0]["source"])
        self.assertNotIn("google_ai", json.dumps(rows[0]["value"]))
        self.assertNotIn("score", rows[0]["value"])
        self.assertNotIn("lean", rows[0]["value"])

    def test_zero_accepted_is_honest_missing(self):
        records, refusals = self._read(self._summary([
            {"eventId": "sr:match:1", "field": "recent_results",
             "unit_id": "Home", "accepted": 0}]))
        self.assertEqual(records, {})
        self.assertEqual(refusals, [])

    def test_zero_accepted_without_fixture_id_skips_quietly(self):
        # Lane 5653: a well formed zero accepted row with no
        # fixture identifier accepted nothing, so it is skipped
        # quietly with no refusal and no record, for every field
        # family the cached summary carried.
        for field in ("corners", "recent_results",
                      "expected_goals", "evidence", "referee"):
            records, refusals = self._read(self._summary([
                {"field": field, "accepted": 0,
                 "answered": 0, "parsed": 0}]))
            self.assertEqual(records, {}, field)
            self.assertEqual(refusals, [], field)
        # An empty identifier is no identifier, and a lawful row
        # beside quiet rows still lands whole.
        records, refusals = self._read(self._summary([
            {"eventId": "", "field": "corners", "accepted": 0},
            {"field": "injuries", "accepted": 0},
            {"eventId": "sr:match:1", "field": "recent_results",
             "unit_id": "Home", "accepted": 1, "answered": 1,
             "parsed": 1}]))
        self.assertEqual(refusals, [])
        rows = records["google_ai_mode"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            [f["field"] for f in rows[0]["value"]["fields"]],
            ["recent_results"])

    def test_broken_zero_rows_still_refuse_by_name(self):
        # A zero row with a broken shape is not well formed, so
        # the quiet skip never covers it.
        records, refusals = self._read(self._summary([
            {"accepted": 0},
            {"field": ["corners"], "accepted": 0},
            {"field": "corners", "accepted": "zero"},
            {"field": "corners", "accepted": True},
            {"field": "corners", "accepted": 0,
             "answered": {"count": 0}},
            {"field": "corners", "accepted": 0, "parsed": -1},
            {"eventId": ["sr:match:1"], "field": "corners",
             "accepted": 0}]))
        self.assertEqual(records, {})
        self.assertEqual(len(refusals), 7, refusals)
        for refusal in refusals:
            self.assertIn("malformed", refusal)

    def test_accepted_without_fixture_id_still_refuses(self):
        records, refusals = self._read(self._summary([
            {"field": "injuries", "accepted": 1},
            {"field": "expected_goals", "accepted": 1}]))
        self.assertEqual(records, {})
        self.assertEqual(len(refusals), 2, refusals)

    def test_expected_goals_and_odds_refuse_by_name(self):
        records, refusals = self._read(self._summary([
            {"eventId": "sr:match:1", "field": "expected_goals",
             "unit_id": "Home", "accepted": 1},
            {"eventId": "sr:match:1", "field": "odds",
             "unit_id": "Home", "accepted": 1}]))
        self.assertEqual(records, {})
        self.assertTrue(any("expected_goals" in r for r in refusals))
        self.assertTrue(any("odds" in r for r in refusals))

    def test_stale_summary_refuses_by_name(self):
        records, refusals = self._read(self._summary(
            [{"eventId": "sr:match:1", "field": "injuries",
              "unit_id": "Home", "accepted": 1}],
            date="2026-12-25"))
        self.assertEqual(records, {})
        self.assertTrue(any("stale" in r for r in refusals))

    def test_malformed_rows_refuse_by_name(self):
        records, refusals = self._read(self._summary([
            {"field": "injuries", "accepted": 1},
            {"eventId": "sr:match:1", "field": "injuries",
             "accepted": "yes"},
            "not-a-row",
            {"eventId": "sr:match:999", "field": "injuries",
             "unit_id": "Home", "accepted": 1}]))
        self.assertEqual(records, {})
        self.assertGreaterEqual(len(refusals), 3)

    def test_legacy_map_odds_value_refuses_by_name(self):
        records, refusals = self._read(
            {"sr:match:1": {"odds": 2.5, "field": "injuries"}})
        self.assertEqual(records, {})
        self.assertTrue(any("odds" in r for r in refusals))

    def test_legacy_vote_bearing_keys_refuse_by_name(self):
        # Every key votes_from_context reads must refuse here, or
        # the same evidence votes twice through this bridge.
        vote_keys = [
            "xg_home", "xg_away", "expected_goals_home",
            "expected_goals_away", "probabilities", "probs",
            "outcome_probs", "odds_by_outcome", "book_odds",
            "exchange_odds", "prob", "estimated_probability",
            "odds_estimate_probability", "lean", "direction",
            "lean_probability", "xg_for", "xg_against"]
        for key in vote_keys:
            records, refusals = self._read(
                {"sr:match:1": {key: 1.6, "field": "injuries"}})
            self.assertEqual(records, {}, key)
            self.assertTrue(
                any(key in r for r in refusals), (key, refusals))

    def test_field_judgement_is_canonical(self):
        variants = ["Expected_Goals", "XG", " expected_goals ",
                    "expected-goals", "expectedGoals",
                    "odds_estimate", "Odds"]
        for field in variants:
            records, refusals = self._read(self._summary([
                {"eventId": "sr:match:1", "field": field,
                 "unit_id": "Home", "accepted": 1}]))
            self.assertEqual(records, {}, field)
            self.assertTrue(refusals, field)
        for key in ["Expected_Goals", "xgFor", "XG_HOME",
                    "Lean-Probability"]:
            records, refusals = self._read(
                {"sr:match:1": {key: 1.6, "field": "injuries"}})
            self.assertEqual(records, {}, key)
            self.assertTrue(refusals, key)

    def test_malformed_shapes_refuse_without_crash_or_echo(self):
        long_id = "sr:match:" + "9" * 5000
        records, refusals = self._read(self._summary([
            {"eventId": ["sr:match:1"], "field": "injuries",
             "accepted": 1},
            {"eventId": {"id": "sr:match:1"}, "field": "injuries",
             "accepted": 1},
            {"eventId": "sr:match:1", "field": ["injuries"],
             "accepted": 1},
            {"eventId": "sr:match:1", "field": "injuries",
             "accepted": 1, "answered": {"count": 1}},
            {"eventId": "sr:match:1", "field": "injuries",
             "accepted": -1},
            {"eventId": long_id, "field": "injuries",
             "accepted": 1},
            {"eventId": "sr:match:1", "field": "recent_results",
             "unit_id": "Home", "accepted": 1, "answered": 1,
             "parsed": 1}]))
        # The one lawful row still lands. One bad row never loses
        # the whole block, and no refusal echoes a long identifier
        # whole.
        rows = records["google_ai_mode"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            [f["field"] for f in rows[0]["value"]["fields"]],
            ["recent_results"])
        self.assertGreaterEqual(len(refusals), 6)
        for refusal in refusals:
            self.assertLess(len(refusal), 300, refusal[:80])
            self.assertNotIn(long_id, refusal)

    def test_malformed_summary_refuses_by_name(self):
        records, refusals = self._read(
            {"date": "2026-12-26", "consumption_records": "nope"})
        self.assertEqual(records, {})
        self.assertTrue(any("malformed" in r for r in refusals))


if __name__ == "__main__":
    unittest.main()
