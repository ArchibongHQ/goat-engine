#!/usr/bin/env python3
"""Short category board integration.

Peter retired Top 3, Short 5, Top 8 and Non-Under Three on
23 Dec 2026. Single Pick, Double Pick and Singles Basket remain
core. Every active slip carries metrics and the no-bet list rides
build_board. Fixture verdicts only, no booking.
"""
import copy
import os
import sys
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import slip_builder  # noqa: E402
from test_ds19_slip_contract import BOOKING, leg, pool  # noqa: E402

SHORT = ["single_pick", "steady_2", "singles_basket"]
RETIRED = ["top_3_slip_score", "top_5_slip_score",
           "top_8_slip_score", "non_under_three",
           "verified_three", "plus_line_away_five"]


def build(vs):
    cfg = slip_builder.load_config()
    with mock.patch.object(slip_builder, "_early_overnight_legs",
                           return_value=None):
        return slip_builder.build_slips(
            copy.deepcopy(vs), None, cfg,
            regen_time=BOOKING.isoformat())


class TestShortSlipsBoard(unittest.TestCase):
    def test_config_categories_and_caps(self):
        cfg = slip_builder.load_config()
        for name in SHORT:
            self.assertIn(name, cfg["approved_slips"])
        for name in RETIRED:
            self.assertNotIn(name, cfg["approved_slips"])
        retired = {c["name"]: c for c in cfg["retired_categories"]}
        for name in RETIRED:
            self.assertIn("23 Dec 2026", retired[name]["retired_reason"])
        cats = {c["name"]: c for c in cfg["categories"]}
        # Test-change-reason: five Best 40 categories added
        # 28 Dec 2026, twenty-six active in total.
        self.assertEqual(len(cats), 26)
        self.assertTrue(cats["singles_basket"]["singles"])
        self.assertNotIn("double_pick", cfg["approved_slips"])
        self.assertEqual(cats["steady_2"]["display"], "Double Pick")
        self.assertEqual(cats["corners_10"]["display"],
                         "Corners Rush 10")
        self.assertEqual(slip_builder.singles_categories(cfg),
                         ["singles_basket"])
        for cat in cfg["categories"]:
            self.assertLessEqual(cat["max_legs"], 50)
        # Peter probe ruling, 24 Dec 2026: EV+ Six keeps its
        # positive-value definition and draws priced evaluated
        # legs. Audit and M1 labels penalty-rank, never fence.
        self.assertEqual(
            cats["ev_plus_six"]["build"]["filters"],
            {"min_ev_exclusive": 0})
        self.assertTrue(
            cats["ev_plus_six"]["build"]["priced_legs_pool"])

    def test_active_short_shapes_and_every_slip_metrics(self):
        built = build(pool(60))
        # Test-change-reason: five Best 40 rows build beside
        # the twenty-one, twenty-six built rows in total.
        self.assertEqual(len(built), 26)
        self.assertTrue(set(RETIRED).isdisjoint(built))
        shapes = {n: len(built[n]["legs"]) for n in SHORT}
        self.assertEqual(shapes, {
            "single_pick": 1, "steady_2": 2, "singles_basket": 10})
        self.assertEqual(len(built["singles_basket"]["singles"]), 10)
        self.assertTrue(all(
            len(s["legs"]) == 1
            for s in built["singles_basket"]["singles"]))
        for name, info in built.items():
            self.assertIn("slip_metrics", info, name)
            self.assertIn("label_class", info, name)
            self.assertTrue(info["metrics_line"], name)
            self.assertLessEqual(len(info["legs"]), 50, name)
            outcomes = [str(l.get("outcome") or "").lower()
                        for l in info["legs"]]
            self.assertFalse(
                any(o.startswith("under") for o in outcomes), name)
        self.assertIn("1-in-", built["single_pick"]["metrics_line"])
        self.assertEqual(built["lottery_ticket"]["label_class"],
                         "lottery")
        self.assertEqual(built["single_pick"]["board_type"], "main")
        self.assertEqual(
            built["single_pick"]["empty_majority_gate"]
            ["config_version"],
            "empty-majority-core-2026-12-28-v2")

    def test_gate_failed_never_pads_and_no_bet_list(self):
        vs = pool(2) + [leg(9, conf=99.0, thin_data=True),
                        leg(10, verdict="NO_BET",
                            no_bet_reason="thin_data")]
        built = build(vs)
        # Short active slips ship short with the reason named
        # and never pad with the thin or no-bet legs.
        self.assertLessEqual(len(built["singles_basket"]["legs"]), 2)
        shipped = {l["eventId"]
                   for l in built["singles_basket"]["legs"]}
        self.assertNotIn(vs[2]["eventId"], shipped)
        self.assertNotIn(vs[3]["eventId"], shipped)
        cfg = slip_builder.load_config()
        with mock.patch.object(slip_builder, "_early_overnight_legs",
                               return_value=None):
            board = slip_builder.build_board(
                copy.deepcopy(vs), cfg,
                regen_time=BOOKING.isoformat())
        reasons = {r["eventId"]: r["reason"]
                   for r in board["no_bet_list"]}
        self.assertIn(vs[3]["eventId"], reasons)

    def test_slips_document_carries_metrics_and_singles(self):
        built = build(pool(60))
        doc = slip_builder.slips_document(built)
        by_cat = {s["category"]: s for s in doc["slips"]}
        self.assertIn("joint_hit_probability",
                      by_cat["single_pick"]["slip_metrics"])
        self.assertEqual(len(by_cat["singles_basket"]["singles"]), 10)
        self.assertTrue(set(RETIRED).isdisjoint(by_cat))
        self.assertEqual(doc["board_type"], "main")
        self.assertEqual(
            doc["empty_majority_gate"]["config_version"],
            "empty-majority-core-2026-12-28-v2")


if __name__ == "__main__":
    unittest.main()
