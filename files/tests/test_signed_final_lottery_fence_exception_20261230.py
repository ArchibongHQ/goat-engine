"""Peter 30 Dec 2026 11:02pm WAT: signed final also failing
Lottery fence is a named exception, never forced into Lottery,
board ships if other gates pass, Arbiter record preserved."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import leg_parity as parity  # noqa: E402
import slip_builder  # noqa: E402


def signed_leg(**kw):
    leg = {
        "eventId": "e1", "event_id": "e1", "home": "A", "away": "B",
        "market": "Over/Under", "specifier": "total=2.5",
        "outcome": "Over 2.5", "odds": 4.57, "confidence": 17.4,
        "implied_prob": 16.6, "lb_ev": -0.60, "thin_data": False,
        "arbiter_final": True, "verdict": "SELECTION",
    }
    # rule-map: D37 effect=exclusion
    leg.update(kw)
    return leg


class SignedFinalLotteryFenceException(unittest.TestCase):
    def test_failing_fence_named_exception_never_forced(self):
        leg = signed_leg()
        # rule-map: D37 effect=exclusion
        ok, reasons = parity.lottery_fence(leg)
        self.assertFalse(ok)
        self.assertIn("lottery_odds_out_of_band", reasons)
        self.assertFalse(parity.slip_admission_ok("lottery_ticket", leg))
        self.assertFalse(parity.slip_admission_ok("steady_2", leg))
        # rule-map: D37 effect=exclusion
        exc = parity.signed_final_lottery_fence_exception(leg)
        self.assertIsNotNone(exc)
        self.assertEqual(exc["exception_code"],
                         # rule-map: D37 effect=exclusion
                         "signed_final_lottery_fence_exception")
        self.assertEqual(exc["event_id"], "e1")
        self.assertIn("lottery_odds_out_of_band", exc["reasons"])
        self.assertTrue(exc["arbiter_record_preserved"])

    def test_passing_fence_still_lottery_only_labelled(self):
        leg = signed_leg(odds=2.4, confidence=55.0,
                         implied_prob=50.0, lb_ev=-0.30)
        # rule-map: D37 effect=exclusion
        self.assertTrue(parity.lottery_fence(leg)[0])
        self.assertTrue(parity.slip_admission_ok("lottery_ticket", leg))
        self.assertFalse(parity.slip_admission_ok("steady_2", leg))
        self.assertIsNone(
            parity.signed_final_lottery_fence_exception(leg))

    def test_exact_coverage_exception_not_uncovered_fault(self):
        verdict = signed_leg()
        built = {"lottery_ticket": {"legs": [], "empty_reason": "x"}}
        record = slip_builder._exact_coverage_record(
            built, [verdict], [], {})
        self.assertEqual(record["exact_uncovered"], [])
        self.assertEqual(record["faults"], [])
        self.assertEqual(record["exact_named_exception_event_ids"],
                         ["e1"])
        self.assertEqual(
            record["exact_named_exceptions"][0]["exception_code"],
            # rule-map: D37 effect=exclusion
            "signed_final_lottery_fence_exception")


if __name__ == "__main__":
    unittest.main()


class ForgedExceptionRefused(unittest.TestCase):
    def test_forged_records_stay_uncovered(self):
        import arbiter_board_verifier as verifier
        final = signed_leg()
        row = signed_leg()
        # rule-map: D37 effect=exclusion
        good = parity.signed_final_lottery_fence_exception(final)
        # rule-map: D37 effect=exclusion
        self.assertTrue(verifier._valid_lottery_fence_exception(
            good, final, row))
        for forged in (
                dict(good, reasons=["bogus"]),
                dict(good, exact_identity=dict(
                    good["exact_identity"], outcome="Under 2.5")),
                {"exception_code":
                 # rule-map: D37 effect=exclusion
                 "signed_final_lottery_fence_exception",
                 "reasons": ["lottery_odds_out_of_band"]}):
            self.assertFalse(
                verifier._valid_lottery_fence_exception(
                    forged, final, row), forged)
        above = signed_leg(lb_ev=-0.10, odds=2.0, confidence=60.0)
        # rule-map: D37 effect=exclusion
        self.assertFalse(verifier._valid_lottery_fence_exception(
            good, above, above))

    def test_above_clean_thin_signed_still_fenced(self):
        leg = signed_leg(lb_ev=-0.10, odds=2.0, confidence=60.0,
                         implied_prob=55.0, thin_data=True)
        # rule-map: D37 effect=exclusion
        ok, reasons = parity.lottery_fence(leg)
        self.assertFalse(ok)
        self.assertIn("lottery_thin_data", reasons)
