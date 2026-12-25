"""Slice A items 1-2 (16 Dec 2026): proof + probability truth.

Audit gaps pinned here: shipped slip legs were never judged on
one-probability-truth (only verdicts were), a stale lb_ev survived
a failed reprice, stamp_parity left confidence diverged from
c_hat, and validate_board R31 silently skipped unknown/split
slip categories instead of judging them clean.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import leg_parity as lp  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "Home", "away": "Away",
         "verdict": "SELECTION", "market": "1X2", "market_id": "1",
         "specifier": "", "outcome": "Home", "odds": 2.0,
         "c_hat": 55.0, "confidence": 55.0, "implied_prob": 48.0,
         "goal_verifier": {"evidence_audit":
                           {"verdict": "SUPPORTED"}}}
    v.update(kw)
    return v


def leg(**kw):
    l = {"eventId": "sr:match:1", "home": "Home", "away": "Away",
         "market": "1X2", "market_id": "1", "specifier": "",
         "outcome": "Home", "odds": 2.0, "c_hat": 55.0,
         "confidence": 55.0, "confidence_calibrated": 55.0,
         "implied_prob": 48.0,
         "story_pick": {"market": "1X2", "outcome": "Home"},
         "story_disagrees": False,
         "ev_value": 10.0, "p_push": 0.0,
         "lb_chance": 0.52, "lb_ev": 0.04}
    l.update(kw)
    return l


def audit(legs, category="top_5"):
    return lp.audit_shipped_legs(
        [{"name": category, "category": category, "legs": legs}],
        [verdict()])


class TestShippedLegProbTruth(unittest.TestCase):
    def test_coherent_leg_passes(self):
        self.assertEqual(audit([leg()]), [])

    def test_confidence_diverged_from_c_hat_fails(self):
        viols = audit([leg(confidence=90.0)])
        self.assertTrue(any("confidence_field_mismatch" in v
                            for v in viols), viols)

    def test_c_hat_zero_leg_fails_even_on_lottery(self):
        viols = audit([leg(c_hat=0.0, confidence=0.0,
                           confidence_calibrated=0.0, ev_value=-100.0,
                           lb_chance=0.0, lb_ev=-1.0)],
                      category="lottery_ticket")
        self.assertTrue(any("c_hat_zero" in v for v in viols), viols)

    def test_ev_basis_mismatch_fails(self):
        viols = audit([leg(ev_value=80.0)])
        self.assertTrue(any("ev_basis_mismatch" in v
                            for v in viols), viols)

    def test_stale_lb_ev_identity_fails(self):
        # lb_chance 0.40 at odds 2.0 prices lb_ev -0.20, not +0.04:
        # a stale positive stamp must not pass as clean proof.
        viols = audit([leg(lb_chance=0.40)])
        self.assertTrue(any("lb_ev" in v for v in viols), viols)


class TestStampAndReprice(unittest.TestCase):
    def test_stamp_parity_unifies_confidence(self):
        l = leg(confidence=90.0, confidence_calibrated=84.0,
                sourced_from="family_best_line:result")
        lp.stamp_parity(l, verdict())
        self.assertEqual(l["confidence"], l["c_hat"])
        self.assertEqual(l["confidence_calibrated"], l["c_hat"])

    def test_failed_reprice_clears_stale_lb(self):
        l = leg(c_hat=None, confidence=None)
        lp.ensure_lb_fields(l, odds=1.5)
        self.assertIsNone(l.get("lb_ev"))
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. A missing lower-bound value is
        # labelled with the fixed penalty, never excluded by
        # the former clean floor. Proof fences judge the leg.
        self.assertTrue(lp.below_clean_floor(l))
        self.assertEqual(lp.clean_floor_penalty_pts(l), 25.0)


class TestValidatorUnknownCategory(unittest.TestCase):
    def test_split_and_unknown_slips_are_audited_clean(self):
        slips = {"slips": [
            {"name": "Top 5 part 1", "category": "top_5_part1",
             # Below the -0.218 clean floor (16 Dec 09:15 WAT).
             "legs": [leg(lb_chance=0.35, lb_ev=-0.30)]},
            {"name": "Custom slip", "category": "custom_slip",
             "legs": [leg(lb_chance=0.35, lb_ev=-0.30)]},
        ]}
        with tempfile.TemporaryDirectory() as td:
            vp = os.path.join(td, "verdicts.json")
            sp = os.path.join(td, "slips.json")
            with open(vp, "w") as f:
                json.dump([verdict()], f)
            with open(sp, "w") as f:
                json.dump(slips, f)
            out = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "validate_board.py"),
                 vp, "--slips", sp],
                capture_output=True, text=True, timeout=120)
        # Test-change-reason: pull request 1121 changed the
        # validator label to full words. The rule 31 lines
        # now name legs below the former clean floor instead
        # of the old shorthand. The count assertion is the
        # same as before: at least two lines, one for the
        # split slip and one for the unknown slip.
        r31 = [ln for ln in out.stdout.splitlines()
               if "R31" in ln
               and "legs below the former clean floor" in ln]
        self.assertGreaterEqual(len(r31), 2, out.stdout[-3000:])


if __name__ == "__main__":
    unittest.main()
