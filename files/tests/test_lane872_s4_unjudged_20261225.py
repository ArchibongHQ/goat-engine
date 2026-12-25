"""Lane872 S4 unjudged exit, line 4068.

The six claim fields carried from a family line onto the leg
(p_push, p_win, p_draw, raw_prob_unshrunk, corners_lambda,
evidence_verdict) keep leg normalise idempotent. The carry was a
loop over a tuple with a loop-variable key, which the orphan rule
audit cannot judge. Six literal assignments judge on their own
spelling. Behaviour must stay exact: a field carries only when
the line value is not None, falsy values included, and no other
line field is carried by this step. Absent and None fields add
no key at the carry step; downstream leg-truth and parity stamps
still write p_push 0.0 and evidence_verdict None, pinned here so
the refactor cannot move either behaviour.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import slip_builder as sb

SIX = ("p_push", "p_win", "p_draw", "raw_prob_unshrunk",
       "corners_lambda", "evidence_verdict")
CORNERS = {"home": 4.5, "away": 3.5, "total": 8.0,
           "source": "lane872-test"}


def verdict():
    return {"eventId": "sr:match:872", "home": "H", "away": "A",
            "league": "L", "level": "senior",
            "kickoff_wat": "2026-12-26 20:00",
            "market": "Over/Under", "outcome": "Over 1.5",
            "specifier": "total=1.5", "odds": 1.8,
            "gate_labels": [], "ranking_penalty_pts": 0.0,
            "rationale": "r", "story_pick": None,
            "thin_data": False}


def line(**extra):
    base = {"market": "Over/Under", "outcome": "Over 1.5",
            "specifier": "total=1.5", "market_id": "18",
            "odds": 1.8, "raw_prob": 65.0, "confidence": 65.0,
            "implied_prob": 53.6, "value_edge": 7.4,
            "raw_edge": 11.4, "combined_score": 55.0,
            "ev_value": 17.0}
    base.update(extra)
    return base


class Lane872CarryTest(unittest.TestCase):
    def test_six_fields_carry_exactly_including_falsy(self):
        leg = sb._family_synthetic_leg(
            verdict(), "totals",
            line(p_push=0.0, p_win=61.5, p_draw=0.0,
                 raw_prob_unshrunk=89.3,
                 corners_lambda=dict(CORNERS),
                 evidence_verdict="SUPPORTED",
                 not_carried="x"))
        self.assertEqual(leg["p_push"], 0.0)
        self.assertEqual(leg["p_win"], 61.5)
        self.assertEqual(leg["p_draw"], 0.0)
        self.assertEqual(leg["raw_prob_unshrunk"], 89.3)
        self.assertEqual(leg["corners_lambda"], CORNERS)
        self.assertEqual(leg["evidence_verdict"], "SUPPORTED")
        self.assertNotIn("not_carried", leg)

    def test_absent_and_none_fields_add_no_key(self):
        leg = sb._family_synthetic_leg(
            verdict(), "totals",
            line(p_win=None, evidence_verdict=None))
        for key in ("p_win", "p_draw", "raw_prob_unshrunk",
                    "corners_lambda"):
            self.assertNotIn(key, leg, key)
        # Downstream stamps, not the carry step.
        self.assertEqual(leg["p_push"], 0.0)
        self.assertIsNone(leg["evidence_verdict"])

    def test_carry_is_idempotent_on_second_pass(self):
        first = sb._family_synthetic_leg(
            verdict(), "totals",
            line(p_push=2.0, p_win=61.5, p_draw=20.0,
                 raw_prob_unshrunk=89.3,
                 corners_lambda=dict(CORNERS),
                 evidence_verdict="SUPPORTED"))
        second = sb._family_synthetic_leg(
            verdict(), "totals", dict(first))
        for key in SIX:
            self.assertEqual(second[key], first[key], key)


if __name__ == "__main__":
    unittest.main()
