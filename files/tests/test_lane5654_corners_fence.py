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

Lane 5728 closes the two lane 5708 fresh review blockers:
the printed card line scopes UNVERIFIABLE the same way the
gate does, and corners identity reads the singular corner
shape the market register owns, in both directions.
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


class TestCardTextAndSingularCornerIdentity(unittest.TestCase):
    def test_signed_corners_card_text_names_ranking_evidence(self):
        text = board_presentation.card_text(corners_row(), NOW)
        self.assertIn("Slip-eligible", text)
        self.assertIn("printed ranking evidence", text)
        self.assertNotIn("analysis only", text)
        self.assertNotIn("not in slips", text)
        self.assertNotIn("did not support", text)

    def test_unsigned_unverifiable_card_still_analysis_only(self):
        row = corners_row(arbiter_final=False, arbiter=None)
        text = board_presentation.card_text(row, NOW)
        self.assertIn("analysis only", text)

    def test_signed_singular_corner_final_ships_on_card(self):
        for market, family in (("Total Corner", "corner"),
                               ("Total Corner", None)):
            row = corners_row(market=market, market_family=family)
            self.assertFalse(
                board_presentation.audit_blocked(row), market)
            self.assertTrue(
                board_presentation.gate_pass(row, NOW), market)
            self.assertEqual(
                board_presentation.watchlist_reason(row, NOW),
                "", market)
        # Corner Handicap is corners by the register name rule.
        row = corners_row(market="Corner Handicap",
                          market_family=None)
        self.assertFalse(board_presentation.audit_blocked(row))

    def test_unsigned_singular_corner_still_needs_supported(self):
        row = corners_row(market="Total Corner",
                          market_family="corner",
                          arbiter_final=False, arbiter=None)
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "SUPPORTED",
            board_presentation.watchlist_reason(row, NOW))

    def test_signed_non_corners_unverifiable_still_fenced(self):
        row = corners_row(market="Total Goals",
                          market_family="goals",
                          specifier="total=2.5",
                          outcome="Over 2.5")
        self.assertTrue(board_presentation.audit_blocked(row))
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "analysis only",
            board_presentation.card_text(row, NOW))


if __name__ == "__main__":
    unittest.main()
