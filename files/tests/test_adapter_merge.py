#!/usr/bin/env python3
"""Tests for the D5/D6 edits to ne2_packet_adapter.py and goat_merge.py
(staging copies). Unittest, stdlib only. goat_merge imports nothing
outside stdlib; the adapter imports pi_ratings (same dir)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ne2_packet_adapter import (enrichment_for, fd_row_for, last5_for,
                                pi_block_for)
from pi_ratings import ratings_from_results
import goat_merge

AS_OF = "2026-12-03T06:00:00+00:00"

FD_BLOCK = {
    "covered": True,
    "teams": {
        "home": {"season_rates": {
            "matches_home": 8, "goals_for_home": 1.8,
            "goals_against_home": 1.1}},
        "away": {"season_rates": {
            "matches_away": 7, "goals_for_away": 1.2,
            "goals_against_away": 1.6}},
    },
}

ENR = {
    "non_goal_rates": {
        "home": {"matches_with_data": 5, "corners": {"for_avg": 5.5},
                 "per_match": []},
        "away": {"matches_with_data": 5, "corners": {"for_avg": 4.5},
                 "per_match": []},
    },
    "goal_timing_halves": {
        "home": {"avg_1h_goals_for": 0.8, "avg_2h_goals_for": 0.9,
                 "avg_1h_goals_against": 0.5, "avg_2h_goals_against": 0.6},
        "away": {"avg_1h_goals_for": 0.6, "avg_2h_goals_for": 0.7,
                 "avg_1h_goals_against": 0.8, "avg_2h_goals_against": 0.9},
    },
    "enrichment": {
        "squad_availability": {
            "home": {"confirmed_injuries_gismo": {"value": ["Striker X"]}},
            "away": {"confirmed_injuries_gismo": {"value": []}},
        },
        "match_performance": {
            "home": {"rest_days": {"value": 6}},
            "away": {"rest_days": {"value": 3}},
        },
    },
}


class TestAdapterAsOf(unittest.TestCase):
    def test_fd_row_stamped(self):
        row = fd_row_for(FD_BLOCK, ENR, as_of=AS_OF)
        self.assertEqual(row["as_of"], AS_OF)
        self.assertEqual(row["home"]["rest_days"], 6)
        self.assertEqual(row["away"]["rest_days"], 3)

    def test_fd_row_uncovered_stays_empty(self):
        self.assertEqual(fd_row_for({"covered": False}, as_of=AS_OF), {})

    def test_last5_stamped(self):
        last5 = last5_for(ENR, as_of=AS_OF)
        self.assertEqual(last5["as_of"], AS_OF)
        self.assertEqual(last5["home"]["n"], 5)
        self.assertAlmostEqual(last5["home"]["goals_for"], 1.7)

    def test_last5_empty_stays_empty(self):
        self.assertEqual(last5_for({}, as_of=AS_OF), {})

    def test_enrichment_stamped_and_injuries_kept(self):
        enr = enrichment_for(ENR, as_of=AS_OF)
        self.assertEqual(enr["as_of"], AS_OF)
        # F-353 decision shape; name kept in confirmed_missing.
        self.assertEqual(enr["injuries"]["home"]["confirmed_missing"],
                         ["Striker X"])

    def test_as_of_defaults_to_now(self):
        row = fd_row_for(FD_BLOCK, ENR)
        self.assertIn("as_of", row)
        self.assertIn("T", row["as_of"])


class TestAdapterPiBlock(unittest.TestCase):
    def test_pi_block_for_event(self):
        ratings = ratings_from_results([
            {"home": "Arsenal", "away": "Chelsea",
             "home_goals": 2, "away_goals": 0}])
        event = {"eventId": "sr:match:1", "home": "Arsenal",
                 "away": "Chelsea"}
        block = pi_block_for(event, ratings, as_of=AS_OF)
        self.assertEqual(block["as_of"], AS_OF)
        self.assertIn("pi_home", block)
        self.assertIn("pi_diff", block)
        self.assertTrue(block["thin_data"])  # 1 match behind each rating

    def test_pi_block_explicit_names_win(self):
        ratings = ratings_from_results([])
        block = pi_block_for({}, ratings, home_team="A", away_team="B",
                             as_of=AS_OF)
        self.assertEqual(block["pi_home"], 0.0)
        self.assertTrue(block["thin_data"])

    def test_pi_block_unresolvable_names_raise(self):
        with self.assertRaises(ValueError):
            pi_block_for({"eventId": "sr:match:9"}, {}, as_of=AS_OF)


class TestMergePiHook(unittest.TestCase):
    def _selection(self, **extra):
        v = {"eventId": "sr:match:1", "home": "A", "away": "B",
             "verdict": "SELECTION", "odds": 1.5, "confidence": 70.0,
             "raw_prob": 70.0, "implied_prob": 60.0,
             "market": "Over 1.5", "outcome": "Over 1.5",
             "combined_score": 60.0, "family": "totals",
             "evaluated_families": {}}
        v.update(extra)
        return v

    def test_attach_pi_ratings_to_verdict(self):
        v = self._selection()
        block = {"pi_home": 0.5, "pi_away": -0.2, "pi_diff": 0.7,
                 "as_of": AS_OF}
        self.assertIs(goat_merge.attach_pi_ratings_to_verdict(v, block),
                      block)
        self.assertIs(v["pi_ratings"], block)

    def test_attach_rejects_incomplete_block(self):
        with self.assertRaises(ValueError):
            goat_merge.attach_pi_ratings_to_verdict(
                self._selection(), {"pi_home": 0.5})

    def test_normalise_attaches_pi_from_enrichment(self):
        v = self._selection()
        enr = {"pi_ratings": {"pi_home": 0.5, "pi_away": -0.2,
                              "pi_diff": 0.7, "as_of": AS_OF}}
        event = {"eventId": "sr:match:1",
                 "odds": {"markets": [{"name": "Over/Under 1.5",
                                       "outcomes": {"Over 1.5": 1.5,
                                                    "Under 1.5": 2.6}}]}}
        out = goat_merge.normalise_verdict(v, event=event, enrichment=enr)
        self.assertEqual(v["pi_ratings"]["pi_diff"], 0.7)
        self.assertNotIn("pi-ratings missing (enrichment without pi block)",
                         out["flags"])

    def test_normalise_flags_missing_pi_without_dropping(self):
        v = self._selection()
        event = {"eventId": "sr:match:1",
                 "odds": {"markets": [{"name": "Over/Under 1.5",
                                       "outcomes": {"Over 1.5": 1.5,
                                                    "Under 1.5": 2.6}}]}}
        out = goat_merge.normalise_verdict(v, event=event, enrichment={})
        self.assertIn("pi-ratings missing (enrichment without pi block)",
                      out["flags"])
        self.assertEqual(v["verdict"], "SELECTION")  # leg kept, flagged


if __name__ == "__main__":
    unittest.main()
