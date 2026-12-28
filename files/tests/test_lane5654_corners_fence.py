#!/usr/bin/env python3
"""Lane 5654 corners fence, 28 December 2026.

A signed Arbiter final corners pick carrying an UNVERIFIABLE
evidence audit was admitted by slip admission and labelled by
the release gate, yet the board card watchlisted it through
gate_pass. Downstream code must not watchlist what Arbiter
signed. A stale audit stays a named exception, an unsigned
corners leg still needs a SUPPORTED audit, and Under
direction still never slips. The corners blend and discount
check pins selectability on the raw edge before discounts, so
the 0.85 bookie blend and the 4.0 corner discount are not
counted as a second fence.
"""
import copy
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import board_presentation  # noqa: E402
import corners_pricing  # noqa: E402
import goat_scoring  # noqa: E402
import leg_parity  # noqa: E402

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 28, 13, 50, tzinfo=WAT)


def corners_row(**kw):
    row = {
        "eventId": "sr:match:5654",
        "home": "Home", "away": "Away",
        "league": "Premier League", "level": "Senior",
        "kickoff_wat": "2026-12-28T16:00:00+01:00",
        "verdict": "SELECTION",
        "market": "Total Corners", "specifier": "total=8.5",
        "outcome": "Over 8.5", "market_family": "corners",
        "odds": 1.58, "confidence": 62.0, "implied_prob": 63.3,
        "thin_data": False, "arbiter_final": True,
        "arbiter": {"mode": "live", "chosen_engine": "goat"},
        "evidence_verdict": "UNVERIFIABLE",
        "gate_labels": ["audit_unverifiable"],
        "lb_ev": -0.05, "lb_chance": 0.60, "ev_value": -5.0,
        "goal_verifier": {
            "action": "KEEP", "trigger": "NONE",
            "evidence_audit": {"verdict": "UNVERIFIABLE"}},
    }
    row.update(kw)
    return row


class TestSignedCornersFinalNotWatchlisted(unittest.TestCase):
    def test_unverifiable_signed_corners_ships_on_card(self):
        row = corners_row()
        before = copy.deepcopy(row)
        self.assertEqual(
            leg_parity.admission_reasons("single_pick", dict(row)),
            [])
        self.assertTrue(board_presentation.gate_pass(row, NOW))
        self.assertEqual(
            board_presentation.watchlist_reason(row, NOW), "")
        self.assertEqual(
            board_presentation.pick_label(row, NOW), "Slip-eligible")
        # Arbiter final is never swapped by the card gate.
        self.assertEqual(row, before)

    def test_unsigned_corners_still_needs_supported_audit(self):
        row = corners_row(arbiter_final=False, arbiter=None)
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "SUPPORTED",
            board_presentation.watchlist_reason(row, NOW))

    def test_stale_audit_stays_named_exception(self):
        row = corners_row(evidence_audit_stale=True)
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "stale", board_presentation.watchlist_reason(row, NOW))

    def test_under_direction_still_never_slips(self):
        row = corners_row(outcome="Under 8.5")
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "Under", board_presentation.watchlist_reason(row, NOW))


class TestBlendDiscountNotDoubleCounted(unittest.TestCase):
    def test_selectable_judged_on_raw_edge_before_discounts(self):
        self.assertEqual(corners_pricing.BOOKIE_MU_BLEND, 0.85)
        self.assertEqual(goat_scoring.CORNER_DISCOUNT, 4.0)
        # Borneo shape from corners_pricing: raw edge positive,
        # calibrated edge negative after discounts. Selectable
        # must not count the discounts as a second fence.
        self.assertTrue(corners_pricing.selectable(
            True, True, 55.0, 0.7, ev_pts=-9.1))
        self.assertFalse(corners_pricing.selectable(
            True, True, 55.0, -0.7, ev_pts=-9.1))


if __name__ == "__main__":
    unittest.main()
