#!/usr/bin/env python3
"""Lane 4328, 28 Dec 2026 board suite and census defects.

Two bounded shapes from the withheld 28 December board.

First, exact signed slip legs carried probability values from
an evaluated line while the signed verdict card carried the
calibrated claim, so reconciliation named 63 probability
mismatch rows. A final bind pass must make every exact leg
read the signed row claim, and must leave a synthetic leg on
another identity untouched.

Second, three_odds_enhanced shipped empty because its leg
set was identical to three_odds. The gate shape carried the
duplicate wording in the slip note, not in empty_reason, so
the funnel census alarmed oracle_fills_goat_empty beside an
Oracle goals fill of twelve fixtures. A duplicate named in
the note is the same lawful duplicate.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import funnel_census as fc  # noqa: E402
import release_gates as rg  # noqa: E402
import slip_builder as sb  # noqa: E402


def verdict():
    return {
        "eventId": "sr:match:43280001",
        "verdict": "SELECTION",
        "arbiter_final": True,
        "market": "GG/NG",
        "specifier": "",
        "outcome": "Yes",
        "odds": 1.80,
        "confidence": 60.5,
        "c_hat": 60.5,
        "confidence_calibrated": 60.5,
        "implied_prob": 55.56,
    }


class ExactLegProbabilityBindTests(unittest.TestCase):
    def test_final_bind_reads_signed_claim(self):
        card = verdict()
        leg = dict(card, confidence=58.1, c_hat=74.2,
                   confidence_calibrated=74.2)
        built = {"steady_5": {"legs": [leg]}}
        sb._bind_exact_signed_legs(built, [card])
        self.assertEqual(leg["confidence"], 60.5)
        self.assertEqual(leg["c_hat"], 60.5)
        self.assertEqual(rg.reconcile_leg(card, leg), [])

    def test_bind_recomputes_stale_combined_odds(self):
        # Lane 4369 review: binding a corrected price must not
        # leave a combined odds stamped from the stale price.
        card = verdict()
        leg = dict(card, odds=1.50, implied_prob=66.67)
        built = {"steady_5": {"legs": [leg],
                              "combined_odds": 1.50}}
        sb._bind_exact_signed_legs(built, [card])
        self.assertEqual(leg["odds"], 1.80)
        self.assertEqual(built["steady_5"]["combined_odds"],
                         1.80)

    def test_synthetic_leg_untouched(self):
        card = verdict()
        leg = dict(card, market="Over/Under",
                   specifier="total=1.5", outcome="Over 1.5",
                   confidence=81.3, c_hat=81.3)
        built = {"three_odds": {"legs": [leg]}}
        sb._bind_exact_signed_legs(built, [card])
        self.assertEqual(leg["confidence"], 81.3)
        self.assertEqual(leg["c_hat"], 81.3)


class DuplicateEnhancedCensusTests(unittest.TestCase):
    def test_duplicate_note_is_lawful_empty(self):
        cards = [{
            "eventId": "sr:match:4328%04d" % i,
            "verdict": "SELECTION",
            "slip_eligible": True,
            "market": "Over/Under",
            "specifier": "total=1.5",
            "outcome": "Over 1.5",
            "odds": 1.24,
            "xg_kind": "real",
            "xg_source": "fotmob",
            "attack_rating": 0.8 + i / 100.0,
            "combined_xg": 1.8 + i / 50.0,
        } for i in range(20)]
        slip = {
            "category": "three_odds_enhanced",
            "legs": [],
            "qualified": 37,
            "empty_reason": None,
            "note": "Identical to three_odds, not booked "
                    "separately",
            "pool_counts": {"eligible": 20, "qualified": 37,
                            "legs": 0},
        }
        census = fc.build_funnel_census({
            "cards": cards,
            "clean_qualified": 16,
            "oracle_card": {"families": {"goals": 12}},
            "slips": [slip],
        })
        codes = [entry["code"] for entry in census["alarms"]]
        self.assertNotIn("oracle_fills_goat_empty", codes)
        self.assertEqual(census["alarms"], [])


if __name__ == "__main__":
    unittest.main()
