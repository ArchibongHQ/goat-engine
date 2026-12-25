"""Early withheld 16 Dec 2026: parity label + fingerprint filenames.

Root causes: merge_early.leg dropped lb_ev and slip_doc never wrote
the face label, so validate_board R31 parity failed the Overnight
slip; emit_withheld fingerprint hardcoded verdicts.json/slips.json
while the early checklist fingerprints early_verdicts/early_slips.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

FILES_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES_DIR)

import emit_withheld  # noqa: E402
import leg_parity  # noqa: E402
import merge_early  # noqa: E402


def _verdict():
    return {
        "eventId": "sr:match:77709960", "home": "America de Cali",
        "away": "CD Once Caldas", "league": "Copa DIMAYOR",
        "kickoff_wat": "2026-12-16 01:30:00+01:00",
        "verdict": "SELECTION", "market": "Both Halves Under X.5",
        "market_id": "59", "specifier": "total=1.5", "outcome": "No",
        # c_hat set so computed lb_ev lands below the -0.218
        # former clean floor: Overnight and NONSENIOR both ship
        # it stamped and labelled since Peter discarded that
        # fence on 24 Dec 2026.
        "odds": 1.67, "confidence": 50.0, "c_hat": 50.0,
        "confidence_calibrated": 50.0, "ev_value": -16.5,
        "implied_prob": 55.1, "raw_prob": 50.0, "raw_edge": -5.1,
        "combined_score": 52.42, "pivoted": False, "thin_data": False,
        "lb_ev": None,
        "bookAs": {"market_name": "Both Halves Under X.5",
                   "specifier": "total=1.5", "selection_desc": "No",
                   "market_id": "59"},
        "evaluated_families": {},
    }


class TestEarlyParity(unittest.TestCase):
    def test_leg_carries_computed_lb_ev(self):
        leg = merge_early.leg(_verdict())
        self.assertIsNotNone(leg.get("lb_ev"))
        self.assertLess(leg["lb_ev"], 0)

    def test_overnight_slip_labelled_and_audits_clean(self):
        v = _verdict()
        merge_early.VERDICTS_BY_ID = {v["eventId"]: v}
        slip = merge_early.slip_doc(
            "Overnight", "Overnight", [merge_early.leg(v)])
        self.assertEqual(slip.get("category"), "overnight")
        self.assertIn("cautious value margin below", " ".join(slip.get("notes") or []))
        self.assertEqual(leg_parity.audit_shipped_legs([slip], [v]), [])

    def test_nonsenior_clean_filter_drops_negative_lb(self):
        # Test-change-reason: Peter 11:22 WAT 24 Dec 2026
        # discarded the clean floor as a fence. NONSENIOR keeps
        # the below-floor leg, stamped below_clean_floor with
        # its ranking penalty, and the slip face labels it
        # with the literal words cautious value margin below and audits
        # clean. Both Halves Under 1.5 No stays allowed; the
        # Yes shape stays banned elsewhere.
        legs = [merge_early.leg(_verdict())]
        kept = merge_early.clean_early_legs("nonsenior", legs)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["outcome"], "No")
        self.assertTrue(kept[0]["below_clean_floor"])
        self.assertGreater(kept[0]["clean_floor_penalty_pts"], 0)
        v = _verdict()
        merge_early.VERDICTS_BY_ID = {v["eventId"]: v}
        slip = merge_early.slip_doc("NONSENIOR", "nonsenior", kept)
        self.assertIn("cautious value margin below",
                      " ".join(slip.get("notes") or []))
        self.assertTrue(slip["legs"][0]["below_clean_floor"])
        self.assertEqual(
            leg_parity.audit_shipped_legs([slip], [v]), [])


class TestEarlyFingerprint(unittest.TestCase):
    def _run(self, tmp, verdicts_name="early_verdicts.json",
             slips_name="early_slips.json"):
        fp = {}
        for key, name in (("verdicts", verdicts_name),
                          ("slips", slips_name)):
            data = json.dumps({"k": key}).encode()
            with open(os.path.join(tmp, name), "wb") as f:
                f.write(data)
            fp[key] = {"file": name,
                       "sha256": hashlib.sha256(data).hexdigest()}
        return {"board_fingerprint": fp}

    def test_early_filenames_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            checklist = self._run(tmp)
            self.assertIsNone(
                emit_withheld._fingerprint_failure(tmp, checklist))

    def test_mismatch_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            checklist = self._run(tmp)
            with open(os.path.join(tmp, "early_slips.json"), "w") as f:
                f.write("{}")
            self.assertIn("does not match",
                          emit_withheld._fingerprint_failure(
                              tmp, checklist))

    def test_path_escape_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            checklist = self._run(tmp, verdicts_name="../outside.json")
            self.assertIsNotNone(
                emit_withheld._fingerprint_failure(tmp, checklist))


if __name__ == "__main__":
    unittest.main()
