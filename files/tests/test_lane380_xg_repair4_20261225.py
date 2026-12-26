"""Lane 380: lane 371 re-review Medium 1 and Low 2 repairs.

Own clean-sheet and both-teams-to-score mirrors must not stay
split beside a governing structured rate. Structured locations
that disagree name the conflict and every location instead of
claiming one governing reader. Bound equal and derived entries
must belong to the event they are applied to.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill as gapfill

URL = "https://www.soccerway.com/teams/algeria/usm-alger/1234/"
EVENT = {"eventId": "sr:match:1", "home": "USM Alger",
         "away": "MC Alger", "league": "Ligue 1",
         "season": "2025/26",
         "kickoff_wat": "2026-12-26T18:00:00+01:00"}


def own(rate):
    return {"btts_rate": rate, "matches": 10,
            "source": gapfill.SOURCE}


class OwnMirrorReconciliationTest(unittest.TestCase):
    def test_own_btts_mirrors_removed_beside_governing_enrichment(self):
        event = dict(EVENT)
        event["oracle_stats"] = {
            "scoringConceding": {"home": own(0.2)},
            "overunder": {"home": own(0.2)}}
        event["enrichment"] = {"btts_rate": {"home": {
            "btts_rate": 0.9, "matches": 10}}}
        entry = {"field": "btts_rate", "side": "home",
                 "status": "accepted",
                 "value": {"btts_rate": 0.5, "matches": 12}}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertFalse(trace[0]["joined"], trace)
        self.assertEqual(
            trace[0].get("governing_reader"),
            "enrichment.btts_rate.home.btts_rate")
        self.assertIn(
            "oracle_stats.scoringConceding.home.btts_rate"
            ":own_mirror_removed", trace[0]["written_to"])
        self.assertIn(
            "oracle_stats.overunder.home.btts_rate"
            ":own_mirror_removed", trace[0]["written_to"])
        self.assertNotIn(
            "btts_rate",
            event["oracle_stats"]["scoringConceding"]["home"])
        self.assertNotIn(
            "btts_rate", event["oracle_stats"]["overunder"]["home"])
        self.assertEqual(
            event["enrichment"]["btts_rate"]["home"]["btts_rate"],
            0.9)
        self.assertNotIn("home", (event.get("gapfill") or {})
                         .get("btts_rate") or {})

    def test_own_enrichment_removed_beside_governing_scoring(self):
        event = dict(EVENT)
        event["oracle_stats"] = {"scoringConceding": {"home": {
            "clean_sheet_rate": 0.9, "matches": 10}}}
        event["enrichment"] = {"clean_sheets": {"home": {
            "clean_sheet_rate": 0.2, "matches": 10,
            "source": gapfill.SOURCE}}}
        entry = {"field": "clean_sheets", "side": "home",
                 "status": "accepted",
                 "value": {"clean_sheet_rate": 0.5, "matches": 12}}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertFalse(trace[0]["joined"], trace)
        self.assertIn(
            "enrichment.clean_sheets.home.clean_sheet_rate"
            ":own_mirror_removed", trace[0]["written_to"])
        self.assertNotIn(
            "clean_sheet_rate",
            event["enrichment"]["clean_sheets"]["home"])
        self.assertEqual(
            event["oracle_stats"]["scoringConceding"]["home"]
            ["clean_sheet_rate"], 0.9)

    def test_structured_conflict_named_with_every_location(self):
        event = dict(EVENT)
        event["oracle_stats"] = {
            "scoringConceding": {"home": {
                "btts_rate": 0.9, "matches": 10}},
            "overunder": {"home": {
                "btts_rate": 0.7, "matches": 10}}}
        event["enrichment"] = {"btts_rate": {"home": own(0.2)}}
        entry = {"field": "btts_rate", "side": "home",
                 "status": "accepted",
                 "value": {"btts_rate": 0.5, "matches": 12}}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertFalse(trace[0]["joined"], trace)
        self.assertEqual(trace[0]["reader_shape"],
                         "structured_rate_conflict")
        self.assertNotIn("governing_reader", trace[0])
        self.assertEqual(
            trace[0].get("structured_rate_conflict"),
            [{"reader": "oracle_stats.scoringConceding.home"
                         ".btts_rate", "rate": 0.9},
             {"reader": "oracle_stats.overunder.home.btts_rate",
              "rate": 0.7}])
        self.assertIn(
            "enrichment.btts_rate.home.btts_rate"
            ":own_mirror_removed", trace[0]["written_to"])
        self.assertNotIn(
            "btts_rate", event["enrichment"]["btts_rate"]["home"])
        self.assertEqual(
            event["oracle_stats"]["scoringConceding"]["home"]
            ["btts_rate"], 0.9)
        self.assertEqual(
            event["oracle_stats"]["overunder"]["home"]["btts_rate"],
            0.7)
        self.assertNotIn("home", (event.get("gapfill") or {})
                         .get("btts_rate") or {})


class CrossEventBindingTest(unittest.TestCase):
    def _equal_entry(self):
        value = {"team": "USM Alger", "competition": "Ligue 1",
                 "season": "2025/26", "matches_sample": 12,
                 "for_per_match": 4.5, "against_per_match": 4.5,
                 "basis": "measured", "as_of": "2026-12-24",
                 "source_urls": [URL]}
        record = gapfill.equal_copy_requery_record(
            "sr:match:1", "shots_on_target_for_against", "home",
            value, "a" * 64, "b" * 64)
        return {"eventId": "sr:match:1",
                "field": "shots_on_target_for_against",
                "side": "home", "status": "accepted",
                "value": value,
                "audit": {
                    "answer_hash": "b" * 64,
                    "equal_copy_requery_confirmed": True,
                    "equal_copy_first_answer_hash": "a" * 64,
                    "equal_copy_requery": record}}

    def test_bound_equal_same_event_consumes_cross_event_refuses(self):
        same = dict(EVENT)
        trace = gapfill.apply_gapfill(same, [self._equal_entry()])
        self.assertTrue(trace[0]["consumed"], trace)

        other = dict(EVENT, eventId="sr:match:999")
        trace = gapfill.apply_gapfill(other, [self._equal_entry()])
        self.assertEqual(trace[0]["status"], "quarantined", trace)
        self.assertIn("equal_for_against_binding_missing",
                      trace[0].get("quarantine_reasons") or [])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertNotIn(
            "shots_on_target_lastxextended",
            ((other.get("enrichment") or {})
             .get("non_goal_rates") or {}).get("home") or {})

    def _derived_entry(self):
        value = {"for": 5.5, "against": 5.5, "matches": 9}
        truth = {"confirmed": 9, "conflict": 0}
        rows_hash = "a" * 64
        value_hash = gapfill._canonical_hash({
            "eventId": "sr:match:1",
            "field": "corners_for_against", "side": "home",
            "team": "USM Alger", "value": value, "truth": truth,
            "rows_hash": rows_hash})
        return {"eventId": "sr:match:1",
                "field": "corners_for_against", "side": "home",
                "status": "accepted", "team": "USM Alger",
                "value": value, "truth": truth,
                "derived": {"kind": "profile_truth_gate",
                            "rows_hash": rows_hash,
                            "confirmed": 9, "conflict": 0,
                            "value_hash": value_hash}}

    def test_derived_same_event_consumes_cross_event_refuses(self):
        same = dict(EVENT)
        trace = gapfill.apply_gapfill(same, [self._derived_entry()])
        self.assertTrue(trace[0]["consumed"], trace)

        other = dict(EVENT, eventId="sr:match:999")
        trace = gapfill.apply_gapfill(
            other, [self._derived_entry()])
        self.assertEqual(trace[0]["status"], "quarantined", trace)
        self.assertIn("equal_for_against_binding_missing",
                      trace[0].get("quarantine_reasons") or [])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertNotIn(
            "corners_lastxextended",
            ((other.get("enrichment") or {})
             .get("non_goal_rates") or {}).get("home") or {})


if __name__ == "__main__":
    unittest.main()
