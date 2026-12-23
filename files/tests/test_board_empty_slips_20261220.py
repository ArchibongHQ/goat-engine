#!/usr/bin/env python3
"""Empty Slip Score slips, 20 Dec 2026 (Slice C).

Board coverage tiers are full/partial/thin; Slip Score tiers are
full/standard/sparse. Partial and thin legs scored null, so short
slips shipped empty while qualified legs existed. Peter retired
Top 3, Short 5 and Top 8 on 23 Dec 2026. Active Single Pick and
Singles Basket now carry this regression.
Run from files/: python3 -m pytest
tests/test_board_empty_slips_20261220.py -q
"""
import copy
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import run_checklist  # noqa: E402
import slip_builder  # noqa: E402
import slip_contract as sc  # noqa: E402
from test_ds19_slip_contract import BOOKING, leg as _leg  # noqa: E402


def leg(i, **kw):
    # value_edge is confidence minus de-vigged implied, the
    # definition the release gate checks. The shared fixture
    # raw 1/odds value now quarantines every leg as incoherent.
    one = _leg(i, **kw)
    one["value_edge"] = one["confidence"] - one["implied_prob"]
    return one


def nine_legs():
    """9 qualified legs, every tier spelling the board emits."""
    legs = []
    specs = [
        {"data_tier": "partial"},
        {"data_tier": "thin"},
        {"data_tier": None, "coverage": {"tier": "partial"}},
        {"data_tier": None,
         "one_engine": {"coverage": {"tier": "thin"}}},
        {"data_tier": None, "data_100": 85},
        {"data_tier": None, "data_100": 70},
        {"data_tier": None, "story_data_100": 40},
        {"data_tier": None, "data_100": 55},
        {"data_tier": "full"},
    ]
    for i, spec in enumerate(specs):
        one = leg(i, conf=90.0 - i)
        one.update(spec)
        legs.append(one)
    return legs


class TestTierMapping(unittest.TestCase):
    def test_partial_maps_standard_thin_maps_sparse(self):
        partial = sc.compute_slip_score(
            leg(0, data_tier="partial"), booking_time=BOOKING)
        thin = sc.compute_slip_score(
            leg(1, data_tier="thin"), booking_time=BOOKING)
        self.assertEqual(partial["data_tier"], "Standard")
        self.assertEqual(thin["data_tier"], "Sparse")
        self.assertGreater(partial["parts"]["D"], thin["parts"]["D"])

    def test_coverage_tier_paths(self):
        for spec in ({"coverage": {"tier": "partial"}},
                     {"one_engine": {"coverage": {"tier": "thin"}}}):
            one = leg(0, data_tier=None)
            one.update(spec)
            scored = sc.compute_slip_score(one, booking_time=BOOKING)
            self.assertIsNotNone(scored, spec)

    def test_data_100_thresholds_70_40(self):
        cases = [(100, "Full"), (70, "Full"), (69, "Standard"),
                 (40, "Standard"), (39, "Sparse")]
        for value, name in cases:
            one = leg(0, data_tier=None, data_100=value)
            scored = sc.compute_slip_score(one, booking_time=BOOKING)
            self.assertEqual(scored["data_tier"], name, value)

    def test_missing_tier_still_null_with_named_reason(self):
        one = leg(0, data_tier=None)
        # No tier stamp and no score to derive one from.
        one.pop("score_breakdown", None)
        self.assertIsNone(
            sc.compute_slip_score(one, booking_time=BOOKING))
        self.assertEqual(
            sc.slip_score_null_reason(
                "single_pick", one, BOOKING),
            "slip_score_null:missing_data_tier")


class TestNineLegSlipScoreSlips(unittest.TestCase):
    def test_active_short_slips_fill_from_nine_legs(self):
        built = sc.build_short_slips(
            copy.deepcopy(nine_legs()), booking_time=BOOKING)
        self.assertEqual(set(built), {"single_pick", "singles_basket"})
        self.assertEqual(len(built["single_pick"]["legs"]), 1)
        self.assertEqual(len(built["singles_basket"]["singles"]), 9)
        for name in ("single_pick", "singles_basket"):
            self.assertEqual(built[name]["qualified"], 9, name)
            self.assertIsNone(built[name]["empty_reason"], name)

    def test_no_qualified_legs_empty_reason_not_silent(self):
        built = sc.build_short_slips([], booking_time=BOOKING)
        top3 = built["single_pick"]
        self.assertEqual(top3["legs"], [])
        self.assertEqual(top3["qualified"], 0)
        self.assertIn("0 legs shipped from 0 qualified",
                      top3["empty_reason"])

    def test_excluded_legs_name_contract_reason(self):
        legs = [leg(i, outcome="Under 2.5") for i in range(3)]
        built = sc.build_short_slips(
            copy.deepcopy(legs), booking_time=BOOKING)
        top3 = built["single_pick"]
        self.assertEqual(top3["legs"], [])
        self.assertIn("under_direction", top3["empty_reason"])


class TestNoSilentEmpty(unittest.TestCase):
    def test_finalize_replaces_stale_pool_claim(self):
        built = {"top_3_slip_score": {
            "legs": [], "qualified": 9,
            "empty_reason": "0 qualified leg(s) from 9 eligible",
            "notes": ["overlap cap 3: 3 leg(s) removed"],
            "exclusions": [{"reason": "duplicate_fixture"}],
            "pool_counts": {"legs": 3, "qualified": None}}}
        slip_builder._finalize_empty_reasons(built)
        info = built["top_3_slip_score"]
        self.assertIn("9 qualified leg(s) but 0 shipped",
                      info["empty_reason"])
        self.assertIn("overlap cap", info["empty_reason"])
        self.assertIn("duplicate_fixture=1", info["empty_reason"])
        self.assertEqual(info["pool_counts"]["legs"], 0)
        self.assertEqual(info["pool_counts"]["qualified"], 9)

    def test_finalize_fills_missing_reason_and_clears_filled(self):
        built = {
            "a": {"legs": [], "qualified": 0, "empty_reason": None},
            "b": {"legs": [leg(0)], "qualified": 1,
                  "empty_reason": "stale"}}
        slip_builder._finalize_empty_reasons(built)
        self.assertTrue(built["a"]["empty_reason"])
        self.assertIsNone(built["b"]["empty_reason"])

    def test_empty_rate_audit_flags_silent_only(self):
        sdata = {"slips": [
            {"category": "top_3_slip_score", "legs": [],
             "qualified": 9, "empty_reason": None},
            {"category": "top_5_slip_score", "legs": [],
             "qualified": 9,
             "empty_reason": "overlap cap removed every leg"},
            {"category": "top_8_slip_score",
             "legs": [{"eventId": "sr:match:1"}],
             "qualified": 9, "empty_reason": None},
            {"category": "singles_basket", "legs": [],
             "singles": [{"legs": [{"eventId": "sr:match:2"}]}],
             "qualified": 9, "empty_reason": None}]}
        slip_legs = run_checklist.slip_legs_by_name(sdata)
        empty, rate, silent = run_checklist.empty_slip_audit(
            sdata, slip_legs)
        self.assertEqual(empty, ["top_3_slip_score",
                                 "top_5_slip_score"])
        self.assertEqual(rate, 0.5)
        self.assertEqual(silent, ["top_3_slip_score"])


if __name__ == "__main__":
    unittest.main()
