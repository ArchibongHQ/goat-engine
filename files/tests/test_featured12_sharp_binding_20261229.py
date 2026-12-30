#!/usr/bin/env python3
"""Sharp odds binding tests for Featured 12, 29 December 2026.

Every leg is synthetic. No network, booking, code minting or payment.
A featured leg must carry sharp odds that are bound to the leg:
named source (never SportyBet), parseable timestamp, identical
market, specifier and outcome, and a complete outcome set. Any
binding failure refuses the leg from Featured 12 by name and the
adopted 51 is untouched. Every payload is synthetic.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import featured12_builder as f  # noqa: E402

NOW = "2026-12-29T12:00:00+01:00"
EVENT_ID = "sr:match:700001"


def leg(**kw):
    row = {
        "event_id": EVENT_ID,
        "fixture": "Synthetic Home v Synthetic Away",
        "league": "Synthetic League",
        "kickoff_iso": "2026-12-29T20:00:00+01:00",
        "family": "totals over 1.5",
        "market": "Over/Under",
        "specifier": "",
        "outcome": "Over 1.5",
        "bookie_odds": 1.70,
        "model_prob": 0.72,
        "sharp_odds": 1.45,
        "sharp_market_odds": [1.45, 2.80],
        "sharp_source": "synthetic sharp feed",
        "sharp_timestamp": "2026-12-29T11:55:00+01:00",
        "sharp_market": "Over/Under",
        "sharp_specifier": "",
        "sharp_outcome": "Over 1.5",
        "sharp_outcome_set": ["Over 1.5", "Under 1.5"],
        "data_tier": 1,
        "is_senior": True,
        "thin_data": False,
        "audit_status": "SUPPORTED",
        "is_signed_arbiter": True,
        "is_main_run": True,
        "league_over15_rate": 0.8,
        "combined_xg": 3.0,
        "xg_sample_matches": 8,
        "xg_source": "fotmob",
        "engine_exact_match": True,
        "oracle_prob": 0.72,
        "goat_prob": 0.72,
    }
    row.update(kw)
    return row


def rejected_codes(board):
    return [x["rejection_code"] for x in board["rejected_audit_log"]]


def featured_event_ids(board):
    return [l["event_id"] for s in board["slips"] for l in s["legs"]]


class SharpBindingTests(unittest.TestCase):
    def assert_refused(self, board, code, detail_word=None):
        codes = rejected_codes(board)
        self.assertIn(code, codes)
        self.assertNotIn(EVENT_ID, featured_event_ids(board))
        if detail_word:
            entries = [x for x in board["rejected_audit_log"]
                       if x["rejection_code"] == code]
            self.assertTrue(any(detail_word in str(x.get("detail"))
                                for x in entries), entries)

    def test_fully_bound_leg_is_admitted_and_printed(self):
        board = f.build_featured12([leg()], NOW)
        self.assertIn(EVENT_ID, featured_event_ids(board))
        slip = [s for s in board["slips"]
                if any(l["event_id"] == EVENT_ID for l in s["legs"])][0]
        printed = slip["legs"][0]
        self.assertEqual(printed["sharp_source"], "synthetic sharp feed")
        self.assertEqual(printed["sharp_timestamp"],
                         "2026-12-29T11:55:00+01:00")
        html = board["presentation_html"]
        self.assertIn("synthetic sharp feed", html)
        self.assertIn("2026-12-29T11:55:00+01:00", html)

    def test_missing_source_name_refused(self):
        board = f.build_featured12([leg(sharp_source="   ")], NOW)
        self.assert_refused(board, "SHARP_SOURCE_MISSING", "sharp_source")

    def test_sportybet_as_sharp_source_refused(self):
        board = f.build_featured12([leg(sharp_source="SportyBet")], NOW)
        self.assert_refused(board, "SHARP_SOURCE_NOT_SHARP", "SportyBet")

    def test_missing_timestamp_refused(self):
        board = f.build_featured12([leg(sharp_timestamp=None)], NOW)
        self.assert_refused(board, "SHARP_TIMESTAMP_MISSING",
                            "sharp_timestamp")

    def test_unparseable_timestamp_refused(self):
        board = f.build_featured12(
            [leg(sharp_timestamp="not-a-time")], NOW)
        self.assert_refused(board, "SHARP_TIMESTAMP_INVALID",
                            "sharp_timestamp")

    def test_market_mismatch_refused(self):
        board = f.build_featured12(
            [leg(sharp_market="Draw No Bet")], NOW)
        self.assert_refused(board, "SHARP_MARKET_MISMATCH", "sharp_market")

    def test_specifier_mismatch_refused(self):
        board = f.build_featured12(
            [leg(specifier="Over/Under 2.5",
                 sharp_specifier="Over/Under 3.5")], NOW)
        self.assert_refused(board, "SHARP_SPECIFIER_MISMATCH",
                            "sharp_specifier")

    def test_outcome_mismatch_refused(self):
        board = f.build_featured12(
            [leg(sharp_outcome="Under 1.5")], NOW)
        self.assert_refused(board, "SHARP_OUTCOME_MISMATCH",
                            "sharp_outcome")

    def test_incomplete_outcome_set_refused(self):
        board = f.build_featured12(
            [leg(sharp_outcome_set=["Over 1.5"])], NOW)
        self.assert_refused(board, "SHARP_OUTCOME_SET_INCOMPLETE",
                            "sharp_outcome_set")

    def test_three_way_market_needs_three_outcomes(self):
        board = f.build_featured12(
            [leg(family="1x2", market="1X2", outcome="Home",
                 specifier="", sharp_odds=2.0,
                 sharp_market_odds=[2.0, 3.5, 4.0],
                 sharp_market="1X2", sharp_specifier="",
                 sharp_outcome="Home",
                 sharp_outcome_set=["Home", "Away"])], NOW)
        self.assert_refused(board, "SHARP_OUTCOME_SET_INCOMPLETE",
                            "sharp_outcome_set")

    def test_rebind_drops_unbound_leg(self):
        board = f.build_featured12([leg()], NOW)
        slip = [s for s in board["slips"]
                if any(l["event_id"] == EVENT_ID for l in s["legs"])][0]
        slip["legs"][0]["sharp_timestamp"] = None
        live = {EVENT_ID: {"odds": 1.70}}
        rebound = f.rebind_featured(slip, live, NOW)
        self.assertNotIn(EVENT_ID, [l["event_id"]
                                    for l in rebound.get("legs", [])])


if __name__ == "__main__":
    unittest.main()
