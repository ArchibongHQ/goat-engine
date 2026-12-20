#!/usr/bin/env python3
"""B31: per-category strategy scorecard from booked_slips.

The scorecard reads the booked series only. Kill thresholds stay
draft pending Peter approval except the approved Double Pick and
P category trials (19 Dec 2026), verdicts are recommendations
for the weekly review, and Corners plus xG carry their special
pool rules.
"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import strategy_scorecard as sc  # noqa: E402

CONFIG = os.path.join(FILES, "slips_config.json")


def stats(n, graded, win, loss, profit, verdict="L", push=0):
    return {"n": n, "n_graded": graded, "n_win": win, "n_loss": loss,
            "n_push": push, "profit_units": profit,
            "slip_verdict": verdict}


def write_day(root, day, booked, legs=None):
    folder = os.path.join(root, day)
    os.makedirs(folder)
    doc = {"booked_slips": booked}
    if legs is not None:
        doc["booked_slip_legs"] = legs
    with open(os.path.join(folder, "scores.json"), "w") as f:
        json.dump(doc, f)


def rows_by_name(card):
    return {r["name"]: r for r in card["categories"]}


# Test-change-reason: the approved P categories and Double Pick
# (steady_2) carry an approved trial from 19 Dec 2026. xg_10,
# nonsenior and three_odds_enhanced joined on 20 Dec 2026: they
# already ship live and booked, so the draft label was stale
# under Peter no-shadow order. Every other category stays draft
# pending owner approval.
APPROVED_TRIAL = {"steady_2", "single_pick", "top_3_slip_score",
                  "top_5_slip_score", "top_8_slip_score",
                  "non_under_three", "singles_basket", "xg_10",
                  "nonsenior", "three_odds_enhanced"}


class TestConfigThresholds(unittest.TestCase):
    def test_every_category_has_draft_trial(self):
        cfg = sc.load_config(CONFIG)
        for cat in cfg["categories"]:
            trial = cat["trial"]
            self.assertEqual(
                trial["status"],
                "approved-trial" if cat["name"] in APPROVED_TRIAL
                else "draft-pending-owner-approval", cat["name"])
            self.assertIsInstance(trial["kill_profit_units"],
                                  (int, float), cat["name"])
            self.assertGreaterEqual(trial["scored_days"], 7, cat["name"])
            self.assertIn("booked_slips", trial["feed"], cat["name"])

    def test_corners_and_xg_windows_are_seven_days(self):
        cfg = sc.load_config(CONFIG)
        cats = {c["name"]: c for c in cfg["categories"]}
        self.assertEqual(cats["corners_10"]["trial"]["scored_days"], 7)
        self.assertEqual(cats["xg_10"]["trial"]["scored_days"], 7)
        self.assertIn("under 3 legs", cats["corners_10"]["trial"]["kill_if"])
        self.assertIn("duplicate", cats["xg_10"]["trial"]["kill_if"])


class TestScorecard(unittest.TestCase):
    def setUp(self):
        self.cfg = sc.load_config(CONFIG)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_aggregates_booked_slips_and_renamed_labels(self):
        write_day(self.root, "2026-12-17", {
            "Steady 2": {"code": "AAA", "n_legs": 4,
                         "stats": stats(4, 4, 3, 1, 0.5)},
            "Bold 20 (achieved 16.04 odds)": {
                "code": "BBB", "n_legs": 10,
                "stats": stats(10, 10, 8, 2, -1.25)},
            "Clean Sheet (1 legs)": {"code": "CCC", "n_legs": 1,
                                     "stats": stats(1, 1, 1, 0, 0.4, "W")},
            "Defensible 10": {"code": "DDD", "n_legs": 10,
                              "stats": stats(10, 10, 9, 1, 2.0)},
        })
        card = sc.scorecard(self.root, self.cfg)
        rows = rows_by_name(card)
        self.assertEqual(card["shipped_days"], 1)
        self.assertEqual(rows["steady_2"]["scored_days"], 1)
        self.assertEqual(rows["steady_2"]["profit_units"], 0.5)
        self.assertEqual(rows["bold_20"]["days_booked"], 1)
        self.assertEqual(rows["clean_sheet"]["days_under_3_legs"], 1)
        self.assertEqual(rows["clean_sheet"]["slips_won"], 1)
        # Retired categories never enter the scorecard.
        self.assertNotIn("defensible_10", rows)
        # One day is inside every trial window. Threshold status
        # mirrors the config trial: approved for Double Pick and
        # the P categories, draft for the rest (19 Dec 2026).
        # The booked label here is the retired Steady 2 name; it
        # must still aggregate to steady_2 above.
        for row in card["categories"]:
            self.assertEqual(row["verdict"], "insufficient_data", row["name"])
            self.assertEqual(
                row["threshold_status"],
                "approved-trial" if row["name"] in APPROVED_TRIAL
                else "draft-pending-owner-approval", row["name"])

    def test_kill_candidate_only_after_window(self):
        for i in range(14):
            write_day(self.root, "2026-12-%02d" % (i + 1), {
                "Steady 2": {"code": "A%d" % i, "n_legs": 4,
                             "stats": stats(4, 4, 1, 3, -0.6)},
                "Steady 5": {"code": "B%d" % i, "n_legs": 6,
                             "stats": stats(6, 6, 5, 1, 0.3)},
            })
        rows = rows_by_name(sc.scorecard(self.root, self.cfg))
        self.assertEqual(rows["steady_2"]["scored_days"], 14)
        self.assertEqual(rows["steady_2"]["verdict"], "kill_candidate")
        self.assertEqual(rows["steady_5"]["verdict"], "keep_candidate")

    def test_corners_pool_rule(self):
        for i in range(7):
            write_day(self.root, "2026-12-%02d" % (i + 1), {
                "Corners 10": {"code": "C%d" % i, "n_legs": 2,
                               "stats": stats(2, 2, 2, 0, 0.2, "W")},
            })
        rows = rows_by_name(sc.scorecard(self.root, self.cfg))
        self.assertEqual(rows["corners_10"]["verdict"], "kill_candidate")
        self.assertIn("under 3 legs", rows["corners_10"]["verdict_reason"])

    def test_xg_fail_to_book_and_duplication_rules(self):
        # xG books on 2 of 7 shipped days, and every leg duplicates.
        for i in range(7):
            booked = {"Steady 2": {"code": "S%d" % i, "n_legs": 4,
                                   "stats": stats(4, 4, 3, 1, 0.1)}}
            legs = {"Steady 2": {"category": "steady_2", "legs": [
                {"eventId": "sr:match:1"}, {"eventId": "sr:match:2"}]}}
            if i < 2:
                booked["xG 10"] = {"code": "X%d" % i, "n_legs": 2,
                                   "stats": stats(2, 2, 2, 0, 0.2, "W")}
                legs["xG 10"] = {"category": "xg_10", "legs": [
                    {"eventId": "sr:match:1"}, {"eventId": "sr:match:2"}]}
            write_day(self.root, "2026-12-%02d" % (i + 1), booked, legs)
        # xG needs 7 scored days of its own before a verdict, so extend
        # its booked run while keeping the duplication.
        for i in range(7, 12):
            write_day(self.root, "2026-12-%02d" % (i + 1), {
                "Steady 2": {"code": "S%d" % i, "n_legs": 4,
                             "stats": stats(4, 4, 3, 1, 0.1)},
                "xG 10": {"code": "X%d" % i, "n_legs": 2,
                          "stats": stats(2, 2, 2, 0, 0.2, "W")},
            }, {
                "Steady 2": {"category": "steady_2", "legs": [
                    {"eventId": "sr:match:1"}, {"eventId": "sr:match:2"}]},
                "xG 10": {"category": "xg_10", "legs": [
                    {"eventId": "sr:match:1"}, {"eventId": "sr:match:2"}]},
            })
        rows = rows_by_name(sc.scorecard(self.root, self.cfg))
        self.assertEqual(rows["xg_10"]["duplicate_leg_share"], 1.0)
        self.assertEqual(rows["xg_10"]["verdict"], "kill_candidate")

    def test_missing_and_corrupt_days_are_skipped_not_invented(self):
        os.makedirs(os.path.join(self.root, "2026-12-01"))
        with open(os.path.join(self.root, "2026-12-01", "scores.json"),
                  "w") as f:
            f.write("not json")
        card = sc.scorecard(self.root, self.cfg)
        self.assertEqual(card["shipped_days"], 0)
        self.assertEqual(card["days_skipped"], ["2026-12-01"])

    def test_weekly_record_keeps_thresholds_draft(self):
        card = sc.scorecard(self.root, self.cfg)
        record = sc.weekly_verdict_record(card, week_label="2026-W51")
        self.assertEqual(record["threshold_status"],
                         "draft-pending-owner-approval")
        self.assertIn("Peter", record["note"])
        self.assertEqual(record["shipped_days"], 0)
        self.assertEqual(len(record["categories"]),
                         len(self.cfg["categories"]))


if __name__ == "__main__":
    unittest.main()
