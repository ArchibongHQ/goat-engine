#!/usr/bin/env python3
"""PR #829 re-review fix round. Fixture legs only, no network."""
import importlib.util
import json
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import slip_contract as sc  # noqa: E402
from test_ds19_pr829_fixes import booked_leg, load_module  # noqa: E402
from test_ds19_slip_contract import BOOKING, leg, pool  # noqa: E402

BSA = load_module("book_slips_api_rereview", "book_slips_api.py")
BMS = load_module("book_main_slips_rereview", "book_main_slips.py")


class TestBasketNeverCombined(unittest.TestCase):
    def test_manifest_never_splits_combined_basket_code(self):
        log = {"slips": {"singles_basket": {
            "category": "singles_basket", "code": "COMBINED",
            "booked_legs": [booked_leg(str(i)) for i in range(1, 4)],
            "unmatched": []}}}
        with self.assertRaises(sc.SlipContractError):
            BMS.booking_manifest_for_log(log, date="2026-12-19")
        with self.assertRaises(sc.SlipContractError):
            sc.booking_manifest(slips=[{
                "category": "singles_basket", "code": "COMBINED",
                "legs": pool(2)}])

    def test_basket_codes_distinct_and_steady2_not_duplicated(self):
        basket = [{"category": "singles_basket", "code": "SAME",
                   "singles_index": i, "legs": pool(1)}
                  for i in (1, 2)]
        with self.assertRaises(sc.SlipContractError):
            sc.booking_manifest(slips=basket)
        steady = [{"category": "steady_2", "code": code,
                   "display_name": name, "legs": pool(2)}
                  for name, code in (("Steady 2", "A1"),
                                     ("Double Pick", "B2"))]
        with self.assertRaises(sc.SlipContractError):
            sc.booking_manifest(slips=steady)

    def test_main_booker_verifies_basket_as_separate_codes(self):
        legs = pool(3)
        doc = {"slips": [{
            "category": "singles_basket",
            "name": "Singles Basket (separate codes)",
            "legs": legs}]}
        display = {"singles_basket":
                   "Singles Basket (separate codes)"}
        ok, lines = BMS.verify_against_slips(
            {}, doc, display, set(),
            singles_name="singles_basket", singles_legs=legs)
        self.assertTrue(ok, lines)
        ok, lines = BMS.verify_against_slips(
            {}, doc, display, set(),
            singles_name="singles_basket", singles_legs=legs[:2])
        self.assertFalse(ok, lines)

    def test_alias_drop_keeps_each_basket_code(self):
        existing = {
            "singles_basket_01": {"category": "singles_basket",
                                  "code": "S1"},
            "singles_basket_02": {"category": "singles_basket",
                                  "code": "S2"}}
        new = {"singles_basket_01": {"category": "singles_basket",
                                     "code": "S1"}}
        kept = BMS._drop_superseded_aliases(existing, new, {})
        self.assertEqual(sorted(kept), sorted(existing))
        api_existing = {
            "Singles Basket (separate codes) 01": {
                "category": "singles_basket", "singles_index": 1,
                "code": "S1"},
            "Singles Basket (separate codes) 02": {
                "category": "singles_basket", "singles_index": 2,
                "code": "S2"}}
        api_new = {"Singles Basket (separate codes) 01": {
            "category": "singles_basket", "singles_index": 1,
            "code": "S1"}}
        kept = BSA._drop_superseded_aliases(
            api_existing, api_new, {})
        self.assertEqual(sorted(kept), sorted(api_existing))


    def test_contract_violations_refuse_combined_basket(self):
        violations = sc.contract_violations(
            "singles_basket", pool(3), booking_time=BOOKING)
        self.assertTrue(any(
            v.startswith("singles_basket_combined")
            for v in violations), violations)
        with self.assertRaises(sc.SlipContractError):
            sc.assert_slip_contract(
                "singles_basket", pool(2), booking_time=BOOKING)
        self.assertTrue(sc.assert_slip_contract(
            "singles_basket", pool(1), booking_time=BOOKING))


class TestKickoffNaiveWat(unittest.TestCase):
    def test_api_naive_kickoff_is_wat_not_utc(self):
        now = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)
        # 07:20 WAT is 06:20 UTC: inside the 30 minute buffer.
        one = {"kickoff_wat": "2026-12-19T07:20:00"}
        ok, reason, audit = BSA.kickoff_check(one, {}, now=now)
        self.assertFalse(ok)
        self.assertEqual(reason, "kickoff_too_close")
        self.assertEqual(audit["minutes_to_kickoff"], 20.0)
        ok, reason = BSA.kickoff_recheck(one, now=now)
        self.assertFalse(ok)
        self.assertEqual(reason, "kickoff_too_close")
        # 07:40 WAT is 06:40 UTC: outside the buffer.
        one = {"kickoff_wat": "2026-12-19T07:40:00"}
        self.assertTrue(BSA.kickoff_check(one, {}, now=now)[0])
        self.assertTrue(BSA.kickoff_recheck(one, now=now)[0])


class TestReleaseGateCall(unittest.TestCase):
    def test_exact_signature_and_exception_fails_closed(self):
        seen = {}

        class FakeGates:
            @staticmethod
            def slip_leg_violations(category, leg, verdict=None,
                                    cfg=None):
                seen.update(category=category, leg=leg,
                            verdict=verdict, cfg=cfg)
                raise RuntimeError("gate blew up")

        one = leg(0)
        with mock.patch.object(sc, "_release_gates", FakeGates):
            reason = sc.release_gate_reason("single_pick", one)
        self.assertEqual(reason, "release_gate_error:RuntimeError")
        self.assertIs(seen["verdict"], one)
        self.assertIsNone(seen["cfg"])


class TestLows(unittest.TestCase):
    def test_confidence_one_is_not_certainty(self):
        self.assertIsNone(sc.leg_probability({"confidence": 1.0}))
        self.assertIsNone(sc.leg_probability({"confidence": 100.0}))
        self.assertEqual(sc.leg_probability({"confidence": 0.99}),
                         0.99)

    def test_stamp_never_fills_text_with_metrics(self):
        entry = {"category": "top_3_slip_score", "code": "ABC",
                 "requested": 1, "booked": 1,
                 "booked_legs": [booked_leg("1")], "unmatched": []}
        BSA.stamp_booking_integrity(entry, "Top 3 by Slip Score")
        self.assertNotIn("text", entry)
        self.assertIn("1-in-", entry["metrics_line"])

    def test_gate_manifest_syncs_ds19_modules(self):
        with open(os.path.join(
                FILES, "gate_modules_manifest.json"),
                encoding="utf-8") as fh:
            manifest = json.load(fh)
        synced = set(manifest["modules"]) | set(
            manifest["import_closure"])
        for name in ("slip_contract.py", "slip_builder.py",
                     "book_slips_api.py", "book_main_slips.py",
                     "slips_config.json",
                     "leg_parity.py"):
            self.assertIn(name, synced)


if __name__ == "__main__":
    unittest.main()
