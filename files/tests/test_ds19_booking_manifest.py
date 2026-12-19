"""Q17 booking manifest and checker wiring, fixtures only.

No network, no live booking, no stakes. Booked legs come from
the booking record shape (codes and booking), not slips.json.
"""
import importlib.util
import os
import sys
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
import slip_contract as sc  # noqa: E402


def load_booker():
    path = os.path.join(FILES, "book_slips_api.py")
    spec = importlib.util.spec_from_file_location(
        "book_slips_api_ds19", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BSA = load_booker()


def booked_leg(eid, conf, analysed, bound):
    return {"eventId": eid, "match": "A v B",
            "bound_market": "Over/Under",
            "bound_specifier": "1.5", "bound_outcome": "Over 1.5",
            "bound_odds": bound, "analysed_odds": analysed,
            "confidence": conf, "drift_flag": None,
            "kickoff_wat": "2026-12-19 20:00",
            "kickoff_minutes_from_booking": 120}


class TestBookingManifest(unittest.TestCase):
    def test_singles_basket_expands_to_separate_codes(self):
        slip = {"name": "Singles Basket (separate codes)",
                "category": "singles_basket",
                "legs": [{"eventId": str(i)} for i in range(10)]}
        out = BSA.expand_singles_basket([slip])
        self.assertEqual(len(out), 10)
        self.assertTrue(all(len(s["legs"]) == 1 for s in out))
        self.assertEqual([s["slip_id"] for s in out],
                         [f"singles_basket_{i:02d}"
                          for i in range(1, 11)])
        self.assertTrue(all(s["p_category"] == "P7" for s in out))

    def test_empty_basket_mints_nothing_combined(self):
        out = BSA.expand_singles_basket(
            [{"name": "Singles Basket (separate codes)",
              "category": "singles_basket", "legs": []}])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["legs"], [])

    def test_stamp_prints_bound_odds_figures(self):
        entry = {"category": "top_3_slip_score", "code": "ABC",
                 "requested": 2, "booked": 2,
                 "booked_legs": [booked_leg("1", 80.0, 1.20, 1.25),
                                 booked_leg("2", 75.0, 1.30, 1.30)],
                 "unmatched": []}
        BSA.stamp_booking_integrity(entry, "Top 3 by Slip Score")
        self.assertEqual(entry["slip_id"], "top_3_slip_score")
        self.assertEqual(entry["p_category"], "P3")
        self.assertAlmostEqual(entry["joint_p"], 0.60)
        self.assertAlmostEqual(entry["one_in_n"], 1 / 0.60)
        self.assertAlmostEqual(entry["implied_p"], 1 / 1.625)
        self.assertAlmostEqual(entry["ev"], 0.60 * 1.625 - 1)
        self.assertIn("1-in-", entry["metrics_line"])
        codes = BSA.codes_slip_entry(entry, "top_3_slip_score",
                                     "Top 3 by Slip Score")
        self.assertEqual(codes["slip_id"], "top_3_slip_score")
        self.assertEqual(codes["joint_p"], entry["joint_p"])
        self.assertEqual(
            codes["booked_leg_records"][0]["bound_odds"], 1.25)

    def test_top8_not_default(self):
        entry = {"category": "top_8_slip_score", "code": "X",
                 "requested": 1, "booked": 1,
                 "booked_legs": [booked_leg("1", 80.0, 1.2, 1.2)],
                 "unmatched": []}
        BSA.stamp_booking_integrity(
            entry, "Top 8 by Slip Score (step-up only)")
        self.assertFalse(entry["is_default"])
        self.assertEqual(entry["p_category"], "P5")

    def test_manifest_keyed_by_slip_id_and_hashed(self):
        log = {"slips": {
            "Top 3 by Slip Score": {
                "category": "top_3_slip_score", "code": "ABC",
                "display_name": "Top 3 by Slip Score",
                "requested": 2, "booked": 1,
                "booked_legs": [booked_leg("1", 80.0, 1.2, 1.5)],
                "unmatched": [{"eventId": "2",
                               "analysed_odds": 1.3,
                               "bound_odds": 1.0,
                               "reason": "bind_drift"}]}}}
        manifest = BSA.booking_manifest_for_log(
            log, date="2026-12-19", booker="book_slips_api.py")
        self.assertTrue(sc.verify_manifest(manifest))
        one = {e["slip_id"]: e for e in manifest["slips"]}[
            "top_3_slip_score"]
        self.assertEqual(one["p_category"], "P3")
        self.assertEqual(one["legs"][0]["bound_odds"], 1.5)
        self.assertEqual(one["legs"][0]["analysed_odds"], 1.2)
        self.assertEqual(one["dropped"][0]["reason"], "bind_drift")
        self.assertIsNotNone(one["joint_p"])
        manifest["slips"][0]["code"] = "TAMPERED"
        self.assertFalse(sc.verify_manifest(manifest))


if __name__ == "__main__":
    unittest.main()
