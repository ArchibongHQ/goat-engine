#!/usr/bin/env python3
"""Midday gate Oracle identity (16 Dec 2026 slice 2 finding).

Three delivered Handicap legs were DROPped market_no_longer_offered
because the gate matched market_id (analysed 14/20) while the exact
product (name + specifier + outcome) was live under id 16. Booking
identity is the exact triple, never market id (Oracle rule, PR #422).
Two exact triples is ambiguous: pending, never a guess, never DROP.
No exact triple is genuinely no longer offered: DROP stands.
"""
import os
import sys
import unittest
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import midday_value_gate as mvg

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 16, 13, 30, tzinfo=WAT)


def _leg(market_id="14", specifier="hcp=-1", outcome="Away (+1.0)"):
    return {"eventId": "sr:match:1", "match": "A v B", "league": "L",
            "kickoff_wat": "2026-12-16 19:00:00+01:00",
            "market": "Handicap", "market_id": market_id,
            "outcome": outcome, "specifier": specifier,
            "analysed_odds": 1.44, "confidence": 57.7,
            "raw_prob": 73.9, "raw_edge": 9.1, "slips": ["100 odds"]}


def _live(markets):
    return {"markets": markets}


AH16 = {"id": "16", "name": "Handicap", "specifier": "hcp=-1",
        "outcomes": {"Home (-1.0)": 2.65, "Away (+1.0)": 1.44}}
EU14 = {"id": "14", "name": "Handicap", "specifier": "hcp=0:1",
        "outcomes": {"Home (0:1)": 3.5, "Draw (0:1)": 3.9,
                     "Away (0:1)": 1.85}}


class TestMiddayOracleIdentity(unittest.TestCase):
    def gate(self, leg, markets):
        return mvg.gate_leg(leg, {}, _live(markets), False, {}, {}, NOW)

    def test_alias_id_exact_triple_not_dropped(self):
        row = self.gate(_leg(), [EU14, AH16])
        self.assertNotEqual(row["action"], "DROP")
        self.assertEqual(row["live_odds"], 1.44)
        self.assertEqual(row["bind"], "exact_triple")
        self.assertEqual(row["bound_market_id"], "16")
        self.assertEqual(row["market_id_corrected_from"], "14")

    def test_id20_alias_same_rule(self):
        leg = _leg(market_id="20", specifier="hcp=-0.5",
                   outcome="Away (+0.5)")
        live = {"id": "16", "name": "Handicap", "specifier": "hcp=-0.5",
                "outcomes": {"Home (-0.5)": 2.45, "Away (+0.5)": 1.47}}
        row = self.gate(leg, [live])
        self.assertNotEqual(row["action"], "DROP")
        self.assertEqual(row["live_odds"], 1.47)

    def test_no_exact_triple_still_drops(self):
        row = self.gate(_leg(), [EU14])
        self.assertEqual(row["action"], "DROP")
        self.assertEqual(row["status"], "market_no_longer_offered")

    def test_same_id_wrong_name_never_binds(self):
        # id+specifier match but name differs: not the product.
        wrong = {"id": "14", "name": "Asian Handicap",
                 "specifier": "hcp=-1",
                 "outcomes": {"Away (+1.0)": 1.44}}
        row = self.gate(_leg(), [wrong])
        self.assertEqual(row["action"], "DROP")

    def test_two_exact_triples_ambiguous_pending_not_drop(self):
        dup = dict(AH16, id="99")
        row = self.gate(_leg(), [AH16, dup])
        self.assertEqual(row["action"], "pending")
        self.assertEqual(row["bind"], "ambiguous_exact_triple")

    def test_leg_is_pick_uses_triple_not_id(self):
        leg = _leg(market_id="14")
        verdict = {"market": "Handicap", "market_id": "16",
                   "specifier": "hcp=-1", "outcome": "Away (+1.0)"}
        self.assertTrue(mvg.leg_is_pick(leg, verdict))
        verdict2 = dict(verdict, market="Asian Handicap")
        self.assertFalse(mvg.leg_is_pick(leg, verdict2))


if __name__ == "__main__":
    unittest.main()


class TestReviewerMiddayIdentity(unittest.TestCase):
    """Separate reviewer checks, written from the Oracle rule text."""

    def test_outcome_absent_is_not_offered(self):
        live = {"id": "16", "name": "Handicap", "specifier": "hcp=-1",
                "outcomes": {"Home (-1.0)": 2.65}}
        row = mvg.gate_leg(_leg(), {}, _live([live]), False, {}, {}, NOW)
        self.assertEqual(row["action"], "DROP")

    def test_specifier_must_match_exactly(self):
        live = dict(AH16, specifier="hcp=-1.0")
        row = mvg.gate_leg(_leg(), {}, _live([live]), False, {}, {}, NOW)
        self.assertEqual(row["action"], "DROP")
