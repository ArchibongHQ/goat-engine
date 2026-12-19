#!/usr/bin/env python3
"""DS19 Slice C board integration: P1-P7 categories build through
slip_builder, every slip carries Q11 metrics, P8 no-bet list rides
build_board. Fixture verdicts only, no booking."""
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

SHORT = ["single_pick", "top_3_slip_score", "top_5_slip_score",
         "top_8_slip_score", "non_under_three", "singles_basket"]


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
        cats = {c["name"]: c for c in cfg["categories"]}
        self.assertTrue(cats["top_8_slip_score"]["step_up_only"])
        self.assertFalse(cats["top_8_slip_score"]["default"])
        self.assertTrue(cats["singles_basket"]["singles"])
        # P2 Double Pick reuses steady_2, display name only.
        self.assertNotIn("double_pick", cfg["approved_slips"])
        self.assertEqual(cats["steady_2"]["display"], "Double Pick")
        for name in ("top_3_slip_score", "top_5_slip_score",
                     "top_8_slip_score"):
            self.assertEqual(cats[name]["rank_key"], "slip_score")
            self.assertNotIn(name, cfg["global"]
                             ["combined_odds_cap"]["exempt"])
            self.assertEqual(cats[name]["trial"]["scored_days"], 14)
        self.assertEqual(slip_builder.singles_categories(cfg),
                         ["singles_basket"])
        for cat in cfg["categories"]:
            self.assertLessEqual(cat["max_legs"], 50)
        self.assertNotIn(
            "UNVERIFIABLE",
            cats["ev_plus_six"]["build"]["filters"]["audit_in"])

    def test_p_shapes_and_every_slip_metrics(self):
        built = build(pool(60))
        shapes = {n: len(built[n]["legs"]) for n in SHORT}
        self.assertEqual(shapes, {
            "single_pick": 1, "top_3_slip_score": 3,
            "top_5_slip_score": 5, "top_8_slip_score": 8,
            "non_under_three": 3, "singles_basket": 10})
        self.assertEqual(len(built["singles_basket"]["singles"]), 10)
        self.assertTrue(all(
            len(s["legs"]) == 1
            for s in built["singles_basket"]["singles"]))
        self.assertTrue(built["top_8_slip_score"]["step_up_only"])
        for name, info in built.items():
            self.assertIn("slip_metrics", info, name)
            self.assertIn("label_class", info, name)
            self.assertTrue(info["metrics_line"], name)
            self.assertLessEqual(len(info["legs"]), 50, name)
            outcomes = [str(l.get("outcome") or "").lower()
                        for l in info["legs"]]
            self.assertFalse(
                any(o.startswith("under") for o in outcomes), name)
        self.assertIn("1-in-", built["top_3_slip_score"]["metrics_line"])
        self.assertEqual(built["lottery_ticket"]["label_class"],
                         "lottery")

    def test_gate_failed_never_pads_and_no_bet_list(self):
        vs = pool(2) + [leg(9, conf=99.0, thin_data=True),
                        leg(10, verdict="NO_BET",
                            no_bet_reason="thin_data")]
        built = build(vs)
        # Overlap cap: the two legs already sit on three earlier
        # clean slips, so Top 5 ships short with the reason named
        # and never pads with the thin or no-bet legs.
        self.assertLessEqual(len(built["top_5_slip_score"]["legs"]), 2)
        shipped = {l["eventId"] for l in built["top_5_slip_score"]["legs"]}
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
                      by_cat["top_3_slip_score"]["slip_metrics"])
        self.assertEqual(len(by_cat["singles_basket"]["singles"]), 10)
        self.assertTrue(by_cat["top_8_slip_score"]["step_up_only"])


if __name__ == "__main__":
    unittest.main()
