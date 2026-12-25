"""Lane 215: expected-goals and rate-field consumption proof.

Root cause pinned here: the executed Google query demanded no
team, competition, season, sample, source page or as-of, while
the validator requires all six, so 48 answered sides quarantined
and zero consumed on 25 December 2026. The query GOAT sends must
demand every proof field, shots, shots on target and big chances
must exist as gap fields with queries and reader shapes, and an
accepted record must move a consumer location that removal
empties again.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill as gapfill
import aimode_xg
import google_ai_mode as gam

PROOF_KEYS = ("team", "competition", "season", "matches_sample",
              "as_of", "source_urls")


class QueryShapeTest(unittest.TestCase):
    def test_pack_query_demands_every_proof_field(self):
        query = gam._xg_pack_query(
            "USM Alger", {"league": "Ligue 1"})
        for key in PROOF_KEYS:
            self.assertIn(key, query)
        self.assertIn("USM Alger", query)
        self.assertIn("Ligue 1", query)
        self.assertIn("never goals scored", query)
        self.assertIn("unavailable", query)

    def test_scope_league_reads_competition_tuple(self):
        scopes = {"USM Alger": ("Ligue 1", "2025/26")}
        self.assertEqual(gam._scope_league(scopes, "USM Alger"),
                         "Ligue 1")
        self.assertIsNone(gam._scope_league(scopes, "Unknown FC"))
        self.assertIsNone(gam._scope_league(None, "USM Alger"))

    def test_gapfill_xg_query_is_the_atomic_template(self):
        event = {"home": "USM Alger", "away": "MC Alger",
                 "league": "Ligue 1"}
        query = gapfill._query("xg", event, "home")
        self.assertEqual(query, aimode_xg.QUERY_TEMPLATE.format(
            team="USM Alger", league="Ligue 1"))

    def test_rate_field_queries_demand_proof_fields(self):
        event = {"home": "USM Alger", "away": "MC Alger",
                 "league": "Ligue 1"}
        for field in ("corners_for_against", "shots_for_against",
                      "shots_on_target_for_against",
                      "big_chances_for_against"):
            query = gapfill._query(field, event, "home")
            for key in PROOF_KEYS:
                self.assertIn(key, query, field)
            self.assertIn("unavailable", query, field)


class RateFieldGapTest(unittest.TestCase):
    def _event(self):
        return {"eventId": "sr:match:1", "home": "USM Alger",
                "away": "MC Alger", "league": "Ligue 1",
                "kickoff_wat": "2026-12-26T18:00:00+01:00"}

    def test_new_fields_detected_as_gaps(self):
        gaps = gapfill.detect_gaps([self._event()])
        fields = {g["field"] for g in gaps}
        for field in ("shots_for_against",
                      "shots_on_target_for_against",
                      "big_chances_for_against"):
            self.assertIn(field, fields)
            rows = [g for g in gaps if g["field"] == field]
            self.assertEqual({g["side"] for g in rows},
                             {"home", "away"})

    def test_structured_rows_close_the_gap(self):
        event = self._event()
        rows = [{"shots_for": 12, "shots_against": 9,
                 "shots_on_target_for": 4,
                 "shots_on_target_against": 3,
                 "big_chances_for": 2,
                 "big_chances_against": 1}] * 5
        enrich = {"non_goal_rates": {"home": {"per_match": rows}}}
        for field in ("shots_for_against",
                      "shots_on_target_for_against",
                      "big_chances_for_against"):
            self.assertEqual(
                gapfill.field_state(field, event, enrich, "home"),
                "present", field)
            self.assertEqual(
                gapfill.field_state(field, event, enrich, "away"),
                "missing", field)


class ConsumptionMutationTest(unittest.TestCase):
    def test_accepted_rate_value_consumed_then_removal_empties(self):
        # Lane 262: proof-shaped values now require the fixture
        # date for the as-of freshness check, so the fixture
        # carries kickoff like every production event.
        event = {"eventId": "sr:match:1", "home": "USM Alger",
                 "away": "MC Alger", "league": "Ligue 1",
                 "kickoff_wat": "2026-12-26T18:00:00+01:00"}
        entry = {"field": "shots_on_target_for_against",
                 "side": "home", "status": "accepted",
                 "value": {"team": "USM Alger",
                           "competition": "Ligue 1",
                           "season": "2025/26",
                           "matches_sample": 12,
                           "for_per_match": 4.5,
                           "against_per_match": 3.1,
                           "basis": "measured",
                           "as_of": "2026-12-24",
                           "source_urls": [
                               "https://www.soccerway.com/teams/"
                               "algeria/usm-alger/1234/"]}}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertTrue(trace[0]["written_to"])
        filled = gapfill.consumption_trace(event)
        self.assertTrue(
            filled["shots_on_target_for_against"]["bucket"])
        self.assertTrue(
            filled["shots_on_target_for_against"]["arbiter"])
        block = event["enrichment"]["non_goal_rates"]["home"][
            "shots_on_target_lastxextended"]
        self.assertEqual(block["for_avg"], 4.5)
        self.assertEqual(block["for_n"], 12)
        # No downstream source tag or confidence penalty field.
        self.assertNotIn("google_ai", str(block))
        self.assertNotIn("confidence", block)
        # Mutation control: removing the accepted value empties
        # every consumer location again.
        bare = {"eventId": "sr:match:1", "home": "USM Alger",
                "away": "MC Alger", "league": "Ligue 1"}
        empty = gapfill.consumption_trace(bare)
        self.assertFalse(
            empty["shots_on_target_for_against"]["bucket"])

    def test_xg_answer_with_proof_fields_parses_and_applies(self):
        answer = {
            "team": "USM Alger", "competition": "Ligue 1",
            "season": "2025/26", "matches_sample": 12,
            "xg_for_per_match": 1.62, "xg_against_per_match": 0.94,
            "xg_basis": "expected_goals", "as_of": "2026-12-24",
            "source_urls": ["https://www.sofascore.com/team/x"]}
        record, reasons = aimode_xg.parse_answer(answer, "USM Alger")
        self.assertEqual(reasons, [])
        self.assertEqual(record["xgf"], 1.62)
        self.assertNotEqual(record["xgf"], record["xga"])
        events = [{"eventId": "sr:match:1", "home": "USM Alger",
                   "away": "MC Alger", "league": "Ligue 1"}]
        cache = {aimode_xg.cache_key("USM Alger", "Ligue 1"):
                 {"record": record}}
        census = aimode_xg.apply_to_events(
            copy.deepcopy(events), cache)
        self.assertEqual(census["sides_filled"], 1)

    def test_prose_equal_values_never_parse_as_record(self):
        record, reasons = aimode_xg.parse_answer(
            "USM Alger average 1.54 xG per game this season.",
            "USM Alger")
        self.assertIsNone(record)
        self.assertTrue(reasons)

    def test_explicit_unavailable_stays_unavailable(self):
        record, reasons = aimode_xg.parse_answer(
            {"team": "USM Alger", "xg_basis": "unavailable",
             "xg_for_per_match": None,
             "xg_against_per_match": None}, "USM Alger")
        self.assertIsNone(record)
        self.assertTrue(reasons[0].startswith("unavailable"))


if __name__ == "__main__":
    unittest.main()
