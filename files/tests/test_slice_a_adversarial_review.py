"""Adversarial review of Slice A (16 Dec 2026), new tests only.

Each test pins the behaviour the Slice A claim needs ("judge shipped
legs on probability truth", fail-closed on stale stamps, split and
unknown slips judged). They were written against commit 5ea20c3 and
fail there: each failure is a defect for the fix slice, not a spec
change. Production code is untouched by this file.
"""
import json
import math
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
         "lb_chance": 0.52, "lb_ev": 0.04, "thin_data": False}
    l.update(kw)
    return l


def audit(legs, category="top_5", notes=None):
    slip = {"name": category, "category": category, "legs": legs}
    if notes:
        slip["notes"] = notes
    return lp.audit_shipped_legs([slip], [verdict()])


class TestProofCannotBeDeleted(unittest.TestCase):
    def test_missing_proof_fields_do_not_pass_clean(self):
        # Deleting every proof field except a positive lb_ev stamp
        # must not be cleaner than carrying a wrong one: unverifiable
        # is not clean (the module's own doctrine for lb_ev).
        l = leg(lb_ev=0.5)
        for key in ("c_hat", "confidence", "confidence_calibrated",
                    "ev_value", "lb_chance"):
            del l[key]
        self.assertNotEqual(audit([l]), [])

    def test_nan_probability_does_not_pass_lottery(self):
        # Python json accepts NaN literals; every comparison against
        # NaN is False, so a NaN leg currently sails through all
        # three truth checks and the c_hat floor.
        l = leg(c_hat=math.nan, confidence=math.nan,
                confidence_calibrated=math.nan, ev_value=math.nan,
                lb_chance=math.nan, lb_ev=math.nan)
        viols = audit([l], category="lottery_ticket",
                      notes=["cautious value margin below labelled"])
        self.assertNotEqual(viols, [])

    def test_string_zero_c_hat_does_not_pass_lottery(self):
        # coherence_gate._num coerces numeric strings, leg_parity._num
        # rejects them, so a string "0" c_hat is invisible to the
        # floor the numeric 0.0 fails.
        l = leg(c_hat="0", confidence="0", confidence_calibrated="0",
                ev_value=-100.0, lb_chance=0.0, lb_ev=-1.0)
        viols = audit([l], category="lottery_ticket",
                      notes=["cautious value margin below labelled"])
        self.assertTrue(any("c_hat_zero" in v for v in viols), viols)

    def test_impossible_probabilities_fail(self):
        # 150 percent confidence with matching EV and lb identity is
        # internally consistent and currently ships clean.
        l = leg(c_hat=150.0, confidence=150.0,
                confidence_calibrated=150.0, ev_value=200.0,
                lb_chance=1.5, lb_ev=2.0)
        self.assertNotEqual(audit([l]), [])
        # Win 55 plus push 60 is 115 percent of outcomes.
        l = leg(p_push=60.0, ev_value=70.0)
        self.assertNotEqual(
            lp.leg_probability_truth_violations(l), [])

    def test_lb_identity_tolerance_cannot_flip_sign(self):
        # lb_chance 0.496 at odds 2.0 prices lb_ev -0.008 (negative,
        # excluded from clean slips). A stamped 0.0 is within the
        # 0.01 identity tolerance, so the leg ships clean on a stamp
        # whose own chance field proves it negative. Stamps are
        # rounded to 4 places; the tolerance need not be 0.01.
        self.assertNotEqual(audit([leg(lb_chance=0.496, lb_ev=0.0)]),
                            [])


class TestPushBasisMatchesCoherenceGate(unittest.TestCase):
    def test_dnb_push_from_p_draw_is_not_a_mismatch(self):
        # coherence_gate.push_prob prices DNB push from p_draw.
        # EV 30 = 55*2 + 20 - 100 is correct there and must not
        # false-fail R31 on the leg copy.
        l = leg(market="Draw No Bet", market_family="draw_no_bet",
                p_draw=20.0, ev_value=30.0)
        self.assertEqual(lp.leg_probability_truth_violations(l), [])

    def test_dc_stale_p_push_is_a_mismatch(self):
        # Double Chance never pushes; coherence_gate forces push 0
        # (Kampala, 14 Dec). A stale p_push inflating EV by 20
        # points must fail on the leg copy too.
        l = leg(market="Double Chance",
                market_family="double_chance",
                p_push=20.0, ev_value=30.0)
        self.assertIn("ev_basis_mismatch",
                      lp.leg_probability_truth_violations(l))


class TestStampAndRepriceFailClosed(unittest.TestCase):
    def test_stamp_parity_record_not_ok_when_ev_basis_wrong(self):
        # stamp_parity unifies confidence to c_hat 55 but leaves
        # ev_value 80 (priced off the old 90) and still records
        # ok=True. A builder trusting the record ships a leg the
        # shipped audit then fails; the record must not lie.
        l = leg(confidence=90.0, confidence_calibrated=84.0,
                ev_value=80.0,
                sourced_from="family_best_line:result")
        record = lp.stamp_parity(l, verdict())
        self.assertFalse(record["ok"], record)

    def test_failed_reprice_with_nan_odds_clears_lb(self):
        # odds=NaN is truthy and NaN <= 1.0 is False, so compute_lb
        # stamps lb_ev=NaN instead of failing closed and clearing.
        l = leg()
        lp.ensure_lb_fields(l, odds=math.nan)
        self.assertIsNone(l.get("lb_ev"))


def run_validator(slip):
    with tempfile.TemporaryDirectory() as td:
        vp = os.path.join(td, "verdicts.json")
        sp = os.path.join(td, "slips.json")
        with open(vp, "w") as f:
            json.dump([verdict()], f)
        with open(sp, "w") as f:
            json.dump({"slips": [slip]}, f)
        return subprocess.run(
            [sys.executable,
             os.path.join(HERE, "..", "validate_board.py"),
             vp, "--slips", sp],
            capture_output=True, text=True, timeout=120)


class TestValidatorSplitNames(unittest.TestCase):
    def test_display_name_split_lottery_stays_label_only(self):
        # Split parts are judged, but a part named by display name
        # ("Lottery ticket part 1", no category field) is not in the
        # display map and the _part regex needs the snake_case form,
        # so it is judged clean and false-fails. Same for Overnight.
        for name in ("Lottery ticket part 1", "Overnight part 1"):
            slip = {"name": name,
                    "legs": [leg(lb_chance=0.40, lb_ev=-0.20)],
                    "note": "cautious value margin below labelled"}
            out = run_validator(slip)
            r31 = [ln for ln in out.stdout.splitlines()
                   if "R31 parity" in ln]
            self.assertEqual(r31, [], name + ": " + out.stdout[-2000:])

    def test_malformed_category_fails_r31_not_traceback(self):
        # A list category reaches clean_lb_ok's frozenset membership
        # and crashes the validator with TypeError instead of an
        # R31 FAIL line. Fail-closed means a verdict, not a crash
        # that later output parsing may read as no R31 failures.
        slip = {"name": "Custom", "category": ["lottery_ticket"],
                "legs": [leg()]}
        out = run_validator(slip)
        self.assertNotIn("Traceback", out.stderr, out.stderr[-2000:])
        self.assertIn("R31", out.stdout)


if __name__ == "__main__":
    unittest.main()
