#!/usr/bin/env python3
"""Slice DI: Peter approved owner decisions D1-D5, D10, D12, D13B
(19 Dec 2026). Fixture slips only. No booking, no network.

Queued, not run in the implementing slice (load queue). Run from
files/: python3 -m pytest tests/test_ds19_owner_decisions.py -q
"""
import copy
import os
import sys
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import leg_parity as parity  # noqa: E402
import slip_builder  # noqa: E402
import slip_contract as sc  # noqa: E402
from test_ds19_slip_contract import BOOKING, leg, pool  # noqa: E402

P_CATS = ["single_pick", "steady_2", "top_3_slip_score",
          "top_5_slip_score", "top_8_slip_score",
          "non_under_three", "singles_basket"]
CAP_CATS = ["top_3_slip_score", "top_5_slip_score",
            "top_8_slip_score", "non_under_three"]


def cfg():
    return slip_builder.load_config()


def cats(c):
    return {x["name"]: x for x in c["categories"]}


def retired_cats(c):
    return {x["name"]: x
            for x in c.get("retired_categories") or []}


def any_cat(c, name):
    """Active definition, or the preserved historical one.

    Test-change-reason: Peter retired the P3 to P6 categories
    on 23 Dec 2026 at 18:22 WAT. Their trial and display
    records stay readable in retired config, while the active
    board must not contain or build them.
    """
    return cats(c).get(name) or retired_cats(c)[name]


class TestOwnerDecisionsConfig(unittest.TestCase):
    def test_d1_provisional_label_everywhere_slip_score_shown(self):
        c = cfg()
        for name in ("top_3_slip_score", "top_5_slip_score",
                     "top_8_slip_score"):
            # Historical display and metrics stay provisional;
            # the category itself is retired and unbuildable.
            self.assertNotIn(name, cats(c))
            self.assertNotIn(name, c["approved_slips"])
            self.assertNotIn(name, c["global"]["build_order"])
            display = retired_cats(c)[name]["display"]
            self.assertIn("Slip Score", display)
            self.assertIn("provisional", display)
            line = sc.metrics_line(name, pool(2))
            self.assertIn("provisional", line)
            self.assertIn("trial", line)
        specs = {s[0]: s[1] for s in sc.SHORT_SLIP_SPECS}
        self.assertEqual(set(specs), {"single_pick"})

    def test_d4_p4_renamed_short_5_existing_top_5_keeps_name(self):
        c = cfg()
        # Historical name preserved in retired config only.
        self.assertNotIn("top_5_slip_score", cats(c))
        display = retired_cats(c)["top_5_slip_score"]["display"]
        self.assertTrue(display.startswith("Short 5"))
        self.assertNotIn("Top 5", display)

    def test_d2_trial_after_existing_and_labelled_trial(self):
        c = cfg()
        order = c["global"]["build_order"]
        # Test-change-reason: Verified Three and the P3 to P6
        # trial slips were retired on 23 Dec 2026 at 18:22
        # WAT, so they have no build-order position. The active
        # P1 and P7 trial slips still build after the existing
        # core slips, and every P label, active or historical,
        # still prints its trial line when read back.
        for retired in ("verified_three", "top_3_slip_score",
                        "top_5_slip_score", "top_8_slip_score",
                        "non_under_three"):
            self.assertNotIn(retired, order)
        for existing in ("banker_treble", "steady_2"):
            for trial in ("single_pick", "singles_basket"):
                self.assertLess(order.index(existing),
                                order.index(trial))
        for name in P_CATS:
            line = sc.metrics_line(name, pool(2))
            self.assertIn("trial", line, name)
            self.assertIn("not approved permanent", line, name)

    def test_d3_overlap_note_records_both_orders_truthfully(self):
        c = cfg()
        self.assertEqual(
            c["global"]["overlap_cap"]["priority"],
            list(slip_builder.OVERLAP_PRIORITY))
        self.assertNotEqual(c["global"]["build_order"],
                            c["global"]["overlap_cap"]["priority"])
        note = c["global"]["build_order_note"]
        self.assertIn("not identical", note)

    def test_d10_trial_14_scored_days_kill_below_minus_7(self):
        c = cfg()
        for name in P_CATS:
            trial = any_cat(c, name)["trial"]
            self.assertEqual(trial["scored_days"], 14, name)
            self.assertEqual(trial["kill_profit_units"], -7.0, name)
            self.assertEqual(trial["status"], "approved-trial", name)

    def test_d13b_availability_extension_case_by_case_only(self):
        c = cfg()
        for name in P_CATS:
            trial = any_cat(c, name)["trial"]
            self.assertEqual(
                trial["availability_extension"],
                "case-by-case owner approval only; no standing "
                "extension to 28 scored days", name)

    def test_d12_cap_1000_applies_p3_to_p6_config_key(self):
        c = cfg()
        spec = c["global"]["combined_odds_cap"]
        self.assertEqual(spec["cap"], 1000.0)
        for name in CAP_CATS:
            self.assertNotIn(name, spec["exempt"], name)

    def test_owner_decisions_recorded_with_source_and_date(self):
        rec = cfg()["global"]["owner_decisions"]
        self.assertEqual(rec["approved"], "2026-12-19")
        for key in ("D1", "D2", "D3", "D4", "D5", "D10", "D12",
                    "D13"):
            self.assertIn(key, rec["decisions"])


class TestOwnerDecisionsBehaviour(unittest.TestCase):
    def test_d5_favourable_drift_kept_flagged_band_passes(self):
        # Test-change-reason: confidence sixty five at odds two
        # claims a fifteen point edge, inside the implausible
        # edge cap. Confidence eighty claimed thirty points and
        # quarantined before the drift rule was judged, so the
        # favourable drift assertion never ran.
        one = leg(0, conf=65.0, odds=2.0)
        self.assertTrue(parity.drift_admission_ok(
            "top_3_slip_score", one, 2.6))
        self.assertEqual(parity.drift_flag(one, 2.6),
                         "favourable_bind_drift")

    def test_adverse_drift_over_25_kept_flagged(self):
        # Peter 24 Dec 2026 supersedes D5 drop.
        one = leg(0, conf=65.0, odds=2.0)
        self.assertTrue(parity.drift_admission_ok(
            "top_3_slip_score", one, 1.4))
        out = sc.reprice_slip(
            "top_3_slip_score", [one],
            {one["eventId"]: 1.4}, booking_time=BOOKING)
        self.assertEqual(len(out["legs"]), 1)
        self.assertEqual(out["dropped"], [])

    def test_d12_cap_drops_lowest_ranked_p3_to_p6(self):
        # Test-change-reason: Peter retired P3 to P6 on
        # 23 Dec 2026 at 18:22 WAT, so build_short_slips must
        # never build them again. The 1000 combined-odds cap
        # itself still binds the active top-number categories
        # named in config. Rank order falls with i and 11^3
        # busts the cap, so each active capped category drops
        # its lowest-ranked legs down to the first two.
        vs = [leg(i, conf=12.0 - i * 0.1, odds=11.0, lb_ev=0.05)
              for i in range(10)]
        built = sc.build_short_slips(
            copy.deepcopy(vs), booking_time=BOOKING, cfg=cfg())
        for name in CAP_CATS:
            self.assertNotIn(name, built)
        self.assertEqual(set(built),
                         {"single_pick", "singles_basket"})
        for name in sorted(sc.COMBINED_CAP_CATEGORIES):
            kept, dropped = sc.apply_combined_odds_cap(
                name, copy.deepcopy(vs[:5]), cfg())
            combined = 1.0
            for one in kept:
                combined *= one["odds"]
            self.assertLessEqual(combined, 1000.0, name)
            self.assertEqual(
                [one["eventId"] for one in kept],
                [vs[i]["eventId"] for i in range(2)], name)
            self.assertEqual(len(dropped), 3, name)

    def test_d3_board_envelope_carries_config_hash(self):
        with mock.patch.object(slip_builder,
                               "_early_overnight_legs",
                               return_value=None):
            board = slip_builder.build_board(
                copy.deepcopy(pool(20)), cfg(),
                regen_time=BOOKING.isoformat())
        self.assertEqual(len(board["config_hash"]), 64)


if __name__ == "__main__":
    unittest.main()
