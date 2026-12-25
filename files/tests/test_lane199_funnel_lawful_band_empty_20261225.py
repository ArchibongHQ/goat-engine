#!/usr/bin/env python3
"""Lawful band-unreachable three odds empty (lane 199, 25 Dec 2026).

On 25 Dec 2026 the Tier 1 pool held three qualified legs, all
three admitted with no parity exclusion, and every lawful two
to five leg combination multiplied to at most 2.268, below the
3.00 band floor. The funnel census still alarmed
oracle_fills_goat_empty because the Oracle goals family filled
three fixtures, so the release gate withheld a board whose
three odds empty was mathematically lawful. These tests pin
the structured proof that separates that empty from the
24 Dec 2026 defect, where a qualified leg was fenced out of
the pool the optimizer searched. Reason text alone never
earns the lawful warning.
"""
import copy
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import funnel_census as fc  # noqa: E402
import release_gates as rg  # noqa: E402
import slip_builder as sb  # noqa: E402

BAND_REASON = (
    "3 qualified leg(s) but 0 shipped: no slip: book test "
    "failed: band unreachable: no clean 2 to 5 leg combination "
    "reaches 3.00 inside [3.00, 4.00); skip day, no code, "
    "never padded; ships empty, never padded")


def proof(odds, qualified=None, excluded=0, reasons=None):
    admitted = len(odds)
    if qualified is None:
        qualified = admitted + excluded
    ranked = sorted(odds, reverse=True)
    best = 1.0
    running = 1.0
    for index, price in enumerate(ranked[:5]):
        running *= price
        if index >= 1:
            best = max(best, running)
    if admitted < 2:
        best = running if admitted else 1.0
    return {
        "qualified_count": qualified,
        "admitted_count": admitted,
        "excluded_count": excluded,
        "exclusion_reasons": dict(reasons or {}),
        "calibrated_pool_exclusions": {"xg_reject": 14},
        "admitted_leg_odds": list(odds),
        "max_reachable_combined_odds": round(best, 4),
        "max_reachable_basis": (
            "all_admitted_legs_product" if admitted < 5
            else "best_2_to_5_leg_combination"),
        "band_floor": 3.0,
        "min_legs": 2,
        "max_legs": 5,
        "parity_checked": True,
    }


def cards(count=20):
    return [{
        "eventId": "sr:match:1990%04d" % i,
        "verdict": "SELECTION",
        "slip_eligible": True,
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.30,
        "xg_kind": "real" if i % 2 else "model",
        "attack_rating": 0.8 + i / 100.0,
        "combined_xg": 1.8 + i / 50.0,
    } for i in range(count)]


def board(slip):
    return {
        "cards": cards(),
        "clean_qualified": 16,
        "oracle_card": {"families": {"goals": 3}},
        "slips": [slip],
    }


def empty_slip(category, pool_proof, reason=BAND_REASON):
    slip = {"category": category, "legs": [],
            "qualified": (pool_proof or {}).get(
                "qualified_count", 3),
            "empty_reason": reason,
            "pool_counts": {"eligible": 20,
                            "qualified": (pool_proof or {}).get(
                                "qualified_count", 3),
                            "legs": 0}}
    if pool_proof is not None:
        slip["tier1_pool_proof"] = pool_proof
    return slip


def oracle_alarms(census):
    return [entry for entry in census["alarms"]
            if entry["code"] == "oracle_fills_goat_empty"]


class LawfulBandUnreachableTests(unittest.TestCase):
    def test_replay_shape_is_warning_not_alarm(self):
        # 25 Dec 2026 replay shape: three qualified legs, all
        # admitted, maximum reachable product 2.268, Oracle
        # goals family fill three fixtures. Both three odds
        # categories empty for the same lawful reason.
        pool = proof([1.20, 1.35, 1.40])
        self.assertEqual(pool["max_reachable_combined_odds"],
                         2.268)
        slips = [empty_slip("three_odds", copy.deepcopy(pool)),
                 empty_slip("three_odds_enhanced",
                            copy.deepcopy(pool))]
        census = fc.build_funnel_census(
            dict(board(slips[0]), slips=slips))
        self.assertEqual(oracle_alarms(census), [])
        self.assertEqual(census["alarms"], [])
        self.assertTrue(census["passed"])
        warnings = [entry for entry in census["warnings"]
                    if entry["code"]
                    == "lawful_band_unreachable"]
        self.assertEqual(
            sorted(entry["category"] for entry in warnings),
            ["three_odds", "three_odds_enhanced"])
        for entry in warnings:
            self.assertIn("3 qualified", entry["message"])
            self.assertIn("3 admitted", entry["message"])
            self.assertIn("0 excluded", entry["message"])
            self.assertIn("2.268", entry["message"])
            self.assertIn("no code", entry["message"])
        lines = fc.format_funnel_census(census)
        self.assertTrue(any(
            "lawful_band_unreachable" in line
            and "2.268" in line for line in lines))
        gate = rg.release_gate(dict(board(slips[0]),
                                    slips=slips))
        self.assertTrue(
            gate["checks"]["funnel_census"]["passed"],
            gate["checks"]["funnel_census"])

    def test_fenced_qualified_leg_keeps_alarm(self):
        # 24 Dec 2026 defect shape: five qualified legs, only
        # four admitted, maximum admitted product 2.5201. The
        # fenced leg keeps the alarm however lawful the
        # admitted arithmetic looks.
        fourth = 2.5201 / (1.30 ** 3)
        pool = proof([1.30, 1.30, 1.30, fourth], qualified=5,
                     excluded=1,
                     reasons={"slip_contract:audit_blocked": 1})
        self.assertEqual(pool["max_reachable_combined_odds"],
                         2.5201)
        census = fc.build_funnel_census(
            board(empty_slip("three_odds", pool)))
        self.assertEqual(len(oracle_alarms(census)), 1)
        self.assertFalse(census["passed"])
        self.assertFalse(any(
            entry["code"] == "lawful_band_unreachable"
            for entry in census["warnings"]))

    def test_maximum_at_or_above_floor_keeps_alarm(self):
        pool = proof([1.44, 1.40, 1.50])
        self.assertEqual(pool["max_reachable_combined_odds"],
                         3.024)
        census = fc.build_funnel_census(
            board(empty_slip("three_odds", pool)))
        self.assertEqual(len(oracle_alarms(census)), 1)
        self.assertFalse(census["passed"])

    def test_missing_proof_field_keeps_alarm(self):
        for field in ("qualified_count", "admitted_count",
                      "excluded_count", "exclusion_reasons",
                      "calibrated_pool_exclusions",
                      "admitted_leg_odds",
                      "max_reachable_combined_odds",
                      "max_reachable_basis", "band_floor",
                      "min_legs", "max_legs",
                      "parity_checked"):
            pool = proof([1.20, 1.35, 1.40])
            del pool[field]
            census = fc.build_funnel_census(
                board(empty_slip("three_odds", pool)))
            self.assertEqual(
                len(oracle_alarms(census)), 1,
                "missing %s must keep the alarm" % field)

    def test_inconsistent_proof_keeps_alarm(self):
        cases = []
        pool = proof([1.20, 1.35, 1.40])
        pool["max_reachable_combined_odds"] = 2.10
        cases.append(pool)
        pool = proof([1.20, 1.35, 1.40])
        pool["band_floor"] = 2.0
        cases.append(pool)
        pool = proof([1.20, 1.35, 1.40])
        pool["admitted_count"] = 2
        cases.append(pool)
        pool = proof([1.20, 1.35, 1.40])
        pool["exclusion_reasons"] = {"proof_missing": 1}
        cases.append(pool)
        pool = proof([1.20, 1.35, 1.40])
        pool["parity_checked"] = False
        cases.append(pool)
        for pool in cases:
            census = fc.build_funnel_census(
                board(empty_slip("three_odds", pool)))
            self.assertEqual(len(oracle_alarms(census)), 1,
                             pool)

    def test_reason_text_alone_keeps_alarm(self):
        census = fc.build_funnel_census(
            board(empty_slip("three_odds", None)))
        self.assertEqual(len(oracle_alarms(census)), 1)
        self.assertFalse(census["passed"])

    def test_proof_without_band_reason_keeps_alarm(self):
        pool = proof([1.20, 1.35, 1.40])
        census = fc.build_funnel_census(board(empty_slip(
            "three_odds", pool,
            reason="3 qualified leg(s) but 0 shipped; ships "
                   "empty, never padded")))
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_other_category_proof_keeps_alarm(self):
        pool = proof([1.20, 1.35, 1.40])
        census = fc.build_funnel_census(
            board(empty_slip("goal_rush", pool)))
        self.assertEqual(len(oracle_alarms(census)), 1)


class Tier1PoolProofBuilderTests(unittest.TestCase):
    def test_builder_proof_counts_and_maximum(self):
        ranked = [{"eventId": "a", "ft_over15_odds": 1.20},
                  {"eventId": "b", "ft_over15_odds": 1.35},
                  {"eventId": "c", "ft_over15_odds": 1.40}]
        pool = sb._tier1_pool_proof(
            ranked, {}, {"xg_reject": 14, "thin_data": 2},
            {"product_floor": 3.0, "cap": 5,
             "optimizer": {"min_legs": 2}},
            qualified=3, parity_checked=True)
        self.assertEqual(pool["qualified_count"], 3)
        self.assertEqual(pool["admitted_count"], 3)
        self.assertEqual(pool["excluded_count"], 0)
        self.assertEqual(pool["exclusion_reasons"], {})
        self.assertEqual(pool["calibrated_pool_exclusions"],
                         {"thin_data": 2, "xg_reject": 14})
        self.assertEqual(pool["max_reachable_combined_odds"],
                         2.268)
        self.assertEqual(pool["max_reachable_basis"],
                         "all_admitted_legs_product")
        self.assertEqual(pool["band_floor"], 3.0)

    def test_builder_proof_best_five_of_many(self):
        ranked = [{"eventId": str(i),
                   "ft_over15_odds": price}
                  for i, price in enumerate(
                      [1.10, 1.20, 1.30, 1.40, 1.50, 1.60])]
        pool = sb._tier1_pool_proof(
            ranked, {"x": ["proof_missing"]}, {},
            {"product_floor": 3.0, "cap": 5,
             "optimizer": {"min_legs": 2}},
            qualified=7, parity_checked=True)
        self.assertEqual(pool["admitted_count"], 6)
        self.assertEqual(pool["excluded_count"], 1)
        self.assertEqual(pool["exclusion_reasons"],
                         {"proof_missing": 1})
        # Best five prices: 1.60 x 1.50 x 1.40 x 1.30 x 1.20.
        self.assertEqual(pool["max_reachable_combined_odds"],
                         round(1.60 * 1.50 * 1.40 * 1.30 * 1.20,
                               4))
        self.assertEqual(pool["max_reachable_basis"],
                         "best_2_to_5_leg_combination")

    def test_builder_sink_stamps_proof_record(self):
        sink = {}
        cfg = sb.load_config()
        cat = [row for row in cfg["categories"]
               if row["name"] == "three_odds"][0]
        legs, qualified, shortfall, _notes = \
            sb._build_tier1_calibrated_pool(
                cat, [], {}, events=[],
                tier1_proof_sink=sink)
        self.assertEqual(legs, [])
        self.assertEqual(qualified, 0)
        self.assertIn("empty", shortfall)
        self.assertEqual(sink["qualified_count"], 0)
        self.assertEqual(sink["admitted_count"], 0)
        self.assertEqual(sink["excluded_count"], 0)
        self.assertEqual(sink["band_floor"], 3.0)

    def test_slips_document_carries_proof(self):
        pool = proof([1.20, 1.35, 1.40])
        built = {"three_odds": {
            "legs": [], "qualified": 3,
            "display_name": "3 Odds",
            "empty_reason": BAND_REASON,
            "pool_counts": {"legs": 0},
            "tier1_pool_proof": pool}}
        doc = sb.slips_document(built)
        self.assertEqual(doc["slips"][0]["tier1_pool_proof"],
                         pool)


if __name__ == "__main__":
    unittest.main()
