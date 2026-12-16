#!/usr/bin/env python3
"""Issue 456: Q1 value fall-through, shadow first.

Live pick binds regardless of EV today. Shadow rule: when the chosen
pick is not point-EV-positive, the next story-aligned selectable leg
with positive calibrated EV (never Under, never GG-No, confidence
floor) is recorded as the shadow pick. Live pick never mutates.
Promotion needs 7 scored days of paired hit-rate/CLV evidence.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import q1_value_fallthrough_shadow as q1


def _leg(market, outcome, ev, conf=60.0, odds=1.8, **kw):
    leg = {"market": market, "outcome": outcome, "ev_value": ev,
           "confidence": conf, "odds": odds, "story_aligned": True,
           "eligible": True, "specifier": ""}
    leg.update(kw)
    return leg


class TestQ1Shadow456(unittest.TestCase):
    def test_fallthrough_to_positive_aligned(self):
        chosen = _leg("Over/Under", "Over 2.5", -4.0)
        legs = [chosen, _leg("GG/NG", "Yes", 6.0),
                _leg("Handicap", "Home (-1.0)", 3.0)]
        row = q1.shadow_pick(chosen, legs)
        self.assertTrue(row["fallthrough"])
        self.assertEqual(row["shadow"]["market"], "GG/NG")
        self.assertEqual(row["live"]["market"], "Over/Under")
        self.assertTrue(row["shadow_only"])

    def test_positive_chosen_no_fallthrough(self):
        chosen = _leg("Over/Under", "Over 2.5", 2.0)
        row = q1.shadow_pick(chosen, [chosen, _leg("GG/NG", "Yes", 9.0)])
        self.assertFalse(row["fallthrough"])
        self.assertIsNone(row["shadow"])

    def test_never_under_never_gg_no(self):
        chosen = _leg("Over/Under", "Over 2.5", -4.0)
        legs = [chosen, _leg("Over/Under", "Under 2.5", 20.0),
                _leg("GG/NG", "No", 18.0),
                _leg("BTTS", "No", 17.0)]
        row = q1.shadow_pick(chosen, legs)
        self.assertFalse(row["fallthrough"])

    def test_unaligned_and_low_confidence_excluded(self):
        chosen = _leg("Over/Under", "Over 2.5", -4.0)
        legs = [chosen,
                _leg("GG/NG", "Yes", 9.0, story_aligned=False),
                _leg("Handicap", "Home (-1.0)", 8.0, conf=30.0)]
        self.assertFalse(q1.shadow_pick(chosen, legs)["fallthrough"])

    def test_live_pick_never_mutated(self):
        chosen = _leg("Over/Under", "Over 2.5", -4.0)
        before = dict(chosen)
        q1.shadow_pick(chosen, [chosen, _leg("GG/NG", "Yes", 6.0)])
        self.assertEqual(chosen, before)

    def test_paired_scoring_counts(self):
        rows = [{"live_grade": "L", "shadow_grade": "W"},
                {"live_grade": "W", "shadow_grade": "W"},
                {"live_grade": "W", "shadow_grade": "L"},
                {"live_grade": "pending", "shadow_grade": "W"}]
        out = q1.paired_summary(rows)
        self.assertEqual(out["n_paired_decisive"], 3)
        self.assertEqual(out["live_wins"], 2)
        self.assertEqual(out["shadow_wins"], 2)
        self.assertFalse(out["promotion_ready"])


class TestReviewerQ1Shadow456(unittest.TestCase):
    """Separate reviewer checks from the issue acceptance text."""

    def test_promotion_bar_is_seven_scored_days(self):
        self.assertEqual(q1.PROMOTION_MIN_SCORED_DAYS, 7)
        rows = [{"live_grade": "L", "shadow_grade": "W"}] * 50
        out = q1.paired_summary(rows, scored_days=6)
        self.assertFalse(out["promotion_ready"])
        out7 = q1.paired_summary(rows, scored_days=7)
        self.assertTrue(out7["promotion_ready"])


if __name__ == "__main__":
    unittest.main()
