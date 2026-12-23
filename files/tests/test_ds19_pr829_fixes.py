#!/usr/bin/env python3
"""PR #829 review fix round: wiring, fail-closed, hash manifest.

Fixture legs only. No booking, no network, no stakes.
"""
import copy
import importlib.util
import os
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import slip_contract as sc  # noqa: E402
import slip_builder  # noqa: E402
from test_ds19_slip_contract import BOOKING, leg, pool  # noqa: E402


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(FILES, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BSA = load_module("book_slips_api_pr829", "book_slips_api.py")
BMS = load_module("book_main_slips_pr829", "book_main_slips.py")


def booked_leg(eid, conf=80.0, analysed=1.20, bound=1.25):
    return {"eventId": eid, "match": "A v B",
            "bound_market": "Over/Under", "bound_specifier": "1.5",
            "bound_outcome": "Over 1.5", "bound_odds": bound,
            "analysed_odds": analysed, "confidence": conf,
            "drift_flag": "bind_drift_25pct",
            "kickoff_wat": "2026-12-19 20:00"}


class TestHashManifest(unittest.TestCase):
    def test_manifest_hash_fields_and_claim_scope(self):
        manifest = sc.booking_manifest(
            date="2026-12-19", booker="fixture",
            slips=[{"category": "top_3_slip_score", "code": "ABC",
                    "legs": pool(3),
                    "bound_odds": {l["eventId"]: 1.45
                                   for l in pool(3)}}])
        self.assertEqual(manifest["manifest_version"], 2)
        self.assertEqual(manifest["hash_algorithm"], "sha256")
        self.assertTrue(manifest["manifest_hash"])
        self.assertNotIn("signature", manifest)
        self.assertNotIn("signature_algorithm", manifest)
        self.assertNotIn("by_slip_id", manifest)
        self.assertTrue(sc.verify_manifest(manifest))
        # An edit that leaves the old hash in place fails. A
        # deliberate edit can recompute the hash: not tamper proof.
        edited = copy.deepcopy(manifest)
        edited["slips"][0]["code"] = "ZZZ"
        self.assertFalse(sc.verify_manifest(edited))
        slip = manifest["slips"][0]
        self.assertEqual(slip["p_category"], "P3")
        self.assertEqual(slip["slip_key"],
                         "2026-12-19:top_3_slip_score")

    def test_both_bookers_same_manifest_shape_and_singles(self):
        legs = [booked_leg(str(i)) for i in range(1, 4)]
        api_log = {"slips": {
            "Singles Basket (separate codes) 01": {
                "category": "singles_basket", "singles_index": 1,
                "slip_id": "singles_basket_01", "code": "S1",
                "display_name": "Singles Basket (separate codes) 01",
                "booked_legs": legs[:1], "unmatched": []},
            "Top 3 by Slip Score": {
                "category": "top_3_slip_score", "code": "T3",
                "display_name": "Top 3 by Slip Score",
                "booked_legs": legs, "unmatched": []}}}
        main_log = {"slips": {
            "singles_basket_01": {
                "code": "S1",
                "display_name": "Singles Basket (separate codes) 01",
                "booked_legs": legs[:1], "unmatched": []},
            "top_3_slip_score": {
                "code": "T3", "display_name": "Top 3 by Slip Score",
                "booked_legs": legs, "unmatched": []}}}
        a = BSA.booking_manifest_for_log(
            api_log, date="2026-12-19", booker="booker")
        b = BMS.booking_manifest_for_log(
            main_log, date="2026-12-19", booker="booker")
        self.assertEqual(a["slips"], b["slips"])
        self.assertEqual(a["manifest_hash"], b["manifest_hash"])
        singles = [s for s in b["slips"]
                   if s["category"] == "singles_basket"]
        self.assertEqual(len(singles), 1)
        self.assertEqual(singles[0]["p_category"], "P7")
        self.assertEqual(len(singles[0]["legs"]), 1)
        self.assertEqual(singles[0]["legs"][0]["drift_flag"],
                         "bind_drift_25pct")

    def test_combined_basket_log_refused_in_manifest(self):
        # Test-change-reason: PR #829 re-review High A. The old
        # assertion blessed splitting one combined code into
        # per-leg manifest entries sharing that code, inventing
        # separate codes that were never booked. Same strength,
        # correct direction: the manifest refuses loudly.
        log = {"slips": {"singles_basket": {
            "category": "singles_basket", "code": "COMBINED",
            "display_name": "Singles Basket (separate codes)",
            "booked_legs": [booked_leg(str(i))
                            for i in range(1, 4)],
            "unmatched": []}}}
        with self.assertRaises(sc.SlipContractError):
            BMS.booking_manifest_for_log(
                log, date="2026-12-19", booker="booker")


class TestContractHoles(unittest.TestCase):
    def test_bound_odds_key_types_normalised(self):
        one = leg(0, conf=80.0, odds=1.50)
        one["eventId"] = 12345
        one.pop("bound_odds", None)
        out = sc.reprice_slip("single_pick", [one],
                              {"12345": 1.40},
                              booking_time=BOOKING)
        self.assertEqual(len(out["legs"]), 1)
        self.assertEqual(out["legs"][0]["bound_odds"], 1.40)
        m = sc.slip_metrics([one], bound_odds={"12345": 2.0})
        self.assertEqual(m["combined_odds"], 2.0)
        m2 = sc.slip_metrics(
            [dict(one, eventId="12345")], bound_odds={12345: 2.0})
        self.assertEqual(m2["combined_odds"], 2.0)
        manifest = sc.booking_manifest(slips=[{
            "category": "single_pick", "legs": [one],
            "bound_odds": {"12345": 1.40}}])
        self.assertEqual(
            manifest["slips"][0]["legs"][0]["bound_odds"], 1.40)

    def test_requested_and_missing_event_id_assertions(self):
        violations = sc.contract_violations(
            "top_5_slip_score", pool(2), requested=5,
            display_name="Top 5 by Slip Score",
            booking_time=BOOKING)
        self.assertTrue(any("short_of_requested" in v
                            for v in violations), violations)
        renamed = sc.contract_violations(
            "top_5_slip_score", pool(2), requested=5,
            display_name="Top 5 by Slip Score (2 legs)",
            booking_time=BOOKING)
        self.assertFalse(any("short_of_requested" in v
                             for v in renamed), renamed)
        no_id = leg(0)
        no_id["eventId"] = None
        violations = sc.contract_violations(
            "single_pick", [no_id, dict(no_id)],
            booking_time=BOOKING)
        self.assertTrue(any("missing_event_id" in v
                            for v in violations), violations)
        kept, exclusions = sc.enforce_slip_contract(
            "single_pick", [no_id], booking_time=BOOKING)
        self.assertEqual(kept, [])
        self.assertEqual(exclusions[0]["reason"],
                         "missing_event_id")

    def test_reprice_duplicates_missing_and_cap(self):
        legs = pool(3)
        bound = {l["eventId"]: 1.45 for l in legs}
        out = sc.reprice_slip(
            "top_3_slip_score", legs + [dict(legs[0])], bound,
            booking_time=BOOKING)
        self.assertEqual(len(out["legs"]), 3)
        self.assertEqual(out["dropped"][0]["reason"],
                         "duplicate_fixture")
        # Test-change-reason: pool(55) confidence falls to 38, so
        # the Lottery fence drops 21 legs before the 50 cap can
        # bind and over_50_legs never fires. Constant-confidence
        # legs reach the cap; same assertion, actually exercised.
        many = [leg(i, conf=80.0) for i in range(55)]
        out = sc.reprice_slip(
            "lottery_ticket", many,
            {l["eventId"]: 1.45 for l in many},
            booking_time=BOOKING)
        self.assertLessEqual(len(out["legs"]), 50)
        self.assertTrue(any(d["reason"] == "over_50_legs"
                            for d in out["dropped"]))

    def test_basket_has_no_combined_metrics_upstream(self):
        built = sc.build_short_slips(pool(14), booking_time=BOOKING)
        basket = built["singles_basket"]
        self.assertEqual(basket["legs"], [])
        self.assertIsNone(basket["metrics"])
        self.assertIsNone(basket["joint_p"])
        self.assertEqual(len(basket["singles"]), 10)
        # P2 is steady_2 reuse, never built as a second product.
        self.assertNotIn("steady_2", built)
        self.assertNotIn("double_pick", built)
        # Test-change-reason: Top 3 by Slip Score was retired
        # on 23 Dec 2026 at 18:22 WAT and must not build. The
        # active Single Pick carries the trial line instead,
        # and the historical retired line stays provisional
        # when read back through metrics_line.
        self.assertNotIn("top_3_slip_score", built)
        self.assertEqual(set(built),
                         {"single_pick", "singles_basket"})
        self.assertIn("trial",
                      built["single_pick"]["metrics_line"])
        self.assertIn("provisional",
                      sc.metrics_line("top_3_slip_score", pool(2)))

    def test_time_and_probability_conventions_pinned(self):
        # Naive kickoff_wat is WAT (UTC+1): 07:05 WAT is 06:05 UTC,
        # inside the 30 minute buffer from 06:00 UTC booking.
        one = leg(0, kickoff_wat="2026-12-19T07:05:00")
        self.assertEqual(
            sc.leg_contract_reason("single_pick", one, BOOKING),
            "kickoff_within_30_min")
        # 07:35 WAT is 06:35 UTC, outside the thirty minute buffer.
        one = leg(0, kickoff_wat="2026-12-19T07:35:00")
        self.assertIsNone(
            sc.leg_contract_reason("single_pick", one, BOOKING))
        # Percent-or-fraction, same as leg_parity._pct.
        self.assertEqual(sc.leg_probability({"confidence": 80.0}),
                         0.80)
        self.assertEqual(sc.leg_probability({"confidence": 0.80}),
                         0.80)

    def test_release_gates_guarded_call_all_categories(self):
        calls = []

        class FakeGates:
            @staticmethod
            def slip_leg_violations(category, leg, verdict=None):
                calls.append((category, verdict))
                return ["fixture_block"] \
                    if category == "lottery_ticket" else []

        with mock.patch.object(sc, "_release_gates", FakeGates):
            reason = sc.leg_contract_reason(
                "lottery_ticket", leg(0), BOOKING)
        self.assertIn("release_gate", reason)
        self.assertEqual(calls[0][0], "lottery_ticket")
        # Required but missing fails closed.
        with mock.patch.object(sc, "_release_gates", None), \
                mock.patch.object(sc, "_release_gates_required",
                                  True):
            reason = sc.leg_contract_reason(
                "single_pick", leg(0), BOOKING)
        self.assertEqual(reason, "release_gates_missing")


class TestWiring(unittest.TestCase):
    def test_builder_contract_pass_fails_closed(self):
        built = {"single_pick": {"legs": pool(1), "notes": []}}
        with mock.patch.object(slip_builder, "_contract", None):
            with self.assertRaises(RuntimeError):
                slip_builder.apply_slip_contract(built, {})

    def test_builder_basket_metrics_not_combined(self):
        cfg = slip_builder.load_config()
        with mock.patch.object(slip_builder,
                               "_early_overnight_legs",
                               return_value=None):
            built = slip_builder.build_slips(
                copy.deepcopy(pool(60)), None, cfg,
                regen_time=BOOKING.isoformat())
        basket = built["singles_basket"]
        self.assertIsNone(basket["slip_metrics"])
        self.assertIsNone(basket["combined_odds"])
        self.assertEqual(len(basket["singles"]), 10)
        doc = slip_builder.slips_document(built)
        entry = {s["category"]: s for s in doc["slips"]}[
            "singles_basket"]
        self.assertIsNone(entry["combined_odds"])
        self.assertIsNone(entry["hit_rate"])
        self.assertEqual(len(entry["singles"]), 10)

    def test_config_cap_and_overlap_one_ruling(self):
        cfg = slip_builder.load_config()
        cap = cfg["global"]["combined_odds_cap"]
        # Test-change-reason: applies_to is prose that also names
        # the exempt slips after the semicolon, so a substring
        # check on the whole sentence asserts the wrong thing.
        # Parse the applies list itself and check exact tokens:
        # same strength, correct target.
        # The capped categories are the parenthetical list.
        # Parsing the whole clause also catches the kind word
        # top_n, which is not a category.
        applies = {t for t in re.findall(
            r"[a-z][a-z0-9_]*",
            re.search(r"\(([^)]*)\)",
                      cap["applies_to"].split(";")[0]).group(1))
            if "_" in t}
        # Test-change-reason: Peter retired P3 to P6 on
        # 23 Dec 2026 at 18:22 WAT. The D12 cap sentence is
        # historical for them. The active cap set is the seven
        # top-number categories in config, each capped and
        # none exempt, while Single Pick and Singles Basket
        # stay exempt. Retired names appear in neither list,
        # build order, nor overlap priority.
        for name in ("single_pick", "singles_basket"):
            self.assertIn(name, cap["exempt"])
            self.assertNotIn(name, applies)
        active_capped = {"goal_rush", "corners_10", "halves_10",
                         "value_picks", "banker_treble",
                         "clean_sheet", "xg_10"}
        self.assertEqual(applies, active_capped)
        for name in active_capped:
            self.assertNotIn(name, cap["exempt"])
        order = cfg["global"]["build_order"]
        for name in ("top_3_slip_score", "top_5_slip_score",
                     "top_8_slip_score", "non_under_three"):
            self.assertNotIn(name, cap["exempt"])
            self.assertNotIn(name, applies)
            self.assertNotIn(name, order)
            self.assertNotIn(name, slip_builder.OVERLAP_PRIORITY)
        self.assertGreater(order.index("single_pick"),
                           order.index("steady_2"))
        # Overlap priority is coverage first, largest core
        # categories before small slips (Peter, 21 Dec 2026),
        # so Single Pick sits before Double Pick there while
        # building after it. One ruling, two named orders.
        self.assertLess(
            slip_builder.OVERLAP_PRIORITY.index("single_pick"),
            slip_builder.OVERLAP_PRIORITY.index("steady_2"))

    def test_stamp_preserves_text_and_fails_closed(self):
        entry = {"category": "top_3_slip_score", "code": "ABC",
                 "requested": 1, "booked": 1, "text": "slip copy",
                 "booked_legs": [booked_leg("1")], "unmatched": []}
        BSA.stamp_booking_integrity(entry, "Top 3 by Slip Score")
        self.assertEqual(entry["text"], "slip copy")
        self.assertIn("1-in-", entry["metrics_line"])
        with mock.patch.object(BSA, "_contract_mod", None):
            with self.assertRaises(RuntimeError):
                BSA.stamp_booking_integrity(
                    dict(entry), "Top 3 by Slip Score")

    def test_booker_reprice_reason_uses_contract(self):
        # Test-change-reason: armed release gate quarantines a
        # 92 percent claim at 2.00 before drift is judged, so
        # the fixture uses a gate-clean claim. Assertion
        # strength unchanged.
        one = leg(0, conf=70.0, odds=1.60)
        # Adverse drift above 25 percent drops through reprice.
        self.assertEqual(
            BSA._reprice_reason("single_pick", one, 1.15),
            "bind_drift")
        self.assertIsNone(
            BSA._reprice_reason("single_pick", one, 1.55))
        self.assertEqual(
            BMS._reprice_reason("single_pick", one, 1.15),
            "bind_drift")
        with mock.patch.object(BSA, "_contract_mod", None):
            self.assertEqual(
                BSA._reprice_reason("single_pick", one, 1.55),
                "gate_unavailable")


if __name__ == "__main__":
    unittest.main()
