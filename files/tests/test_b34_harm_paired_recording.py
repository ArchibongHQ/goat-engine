"""B34 harm monitor: paired recording from shipped/scored boards.

Origin (18 Dec 2026): live paired count 3/30, goal_rush 0. The
strategy Goal Rush slip (17 Dec) bypassed the paired feed entirely,
so 18 Dec shipped with no pending pairs and no shadow slip. These
tests pin: shipped-board recording fills a missing pending feed only
from a matching recorded shadow (never invented pairs), a daily
count file states paired/informative/settled against the 30-unit
gate, GG legs settle from the final score, 30 informative units arm
the monitor, and the strategy builder stashes the without-goals-rich
take for recording against the final shipped legs.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, FILES)

import paired_settlement as ps
import slip_builder as sb


def _leg(eid, odds=1.30, market="Over/Under", outcome="Over 1.5",
         specifier="total=1.5"):
    return {"eventId": eid, "market": market, "outcome": outcome,
            "specifier": specifier, "odds": odds}


def _write(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def _run(tmp, date="2026-12-18"):
    run = os.path.join(tmp, date)
    os.makedirs(run)
    return run


def _shipped(run, legs, cat="goal_rush"):
    _write(os.path.join(run, "slips.json"),
           {"date": "2026-12-18",
            "slips": [{"category": cat, "legs": legs}]})


class TestShippedBoardRecording(unittest.TestCase):
    def test_fills_missing_pending_from_matching_shadow(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            shipped = [_leg("sr:match:76365921"),
                       _leg("sr:match:76365922")]
            _shipped(run, shipped)
            ps.record_shadow_slip(
                run, "2026-12-18", "goal_rush", shipped,
                [_leg("sr:match:76365921"),
                 _leg("sr:match:76365923")])
            out = ps.record_from_shipped_board(run, "2026-12-18")
            self.assertEqual(out["recorded_categories"], ["goal_rush"])
            rows = ps._read_jsonl(os.path.join(run, ps.PENDING_NAME))
            self.assertEqual(len(rows), 2)
            informative = [r for r in rows if r["informative"]]
            self.assertEqual(len(informative), 1)
            self.assertEqual(
                informative[0]["without"]["eventId"],
                "sr:match:76365923")
            with open(os.path.join(run, ps.DAILY_COUNT_NAME),
                      encoding="utf-8") as f:
                count = json.load(f)
            self.assertEqual(count["date"], "2026-12-18")
            self.assertEqual(count["pending_informative"], 1)
            self.assertEqual(count["pending_identical_excluded"], 1)
            self.assertEqual(count["target_paired_units"], 30)
            self.assertEqual(count["remaining_to_target"], 30)
            self.assertEqual(
                count["by_category"]["goal_rush"]
                ["pending_informative"], 1)

    def test_missing_shadow_invents_no_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            _shipped(run, [_leg("sr:match:76365921")])
            out = ps.record_from_shipped_board(run, "2026-12-18")
            self.assertEqual(out["recorded_categories"], [])
            self.assertEqual(out["missing_shadow"], ["goal_rush"])
            self.assertEqual(ps._read_jsonl(
                os.path.join(run, ps.PENDING_NAME)), [])

    def test_mismatched_shadow_invents_no_pairs(self):
        # A shadow recorded for a different slip (17 Dec: old pool
        # shadow beside the strategy slip) is not a counterfactual
        # for the shipped legs, so it must not pair against them.
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            _shipped(run, [_leg("sr:match:76365921"),
                           _leg("sr:match:76365922")])
            ps.record_shadow_slip(
                run, "2026-12-18", "goal_rush",
                [_leg("sr:match:76365929"),
                 _leg("sr:match:76365930")],
                [_leg("sr:match:76365931"),
                 _leg("sr:match:76365932")])
            out = ps.record_from_shipped_board(run, "2026-12-18")
            self.assertEqual(out["recorded_categories"], [])
            self.assertEqual(out["mismatched_shadow"], ["goal_rush"])
            self.assertEqual(ps._read_jsonl(
                os.path.join(run, ps.PENDING_NAME)), [])

    def test_existing_pending_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            shipped = [_leg("sr:match:76365921")]
            _shipped(run, shipped)
            ps.record_pending(run, "2026-12-18", "goal_rush",
                              shipped, [_leg("sr:match:76365922")])
            ps.record_shadow_slip(run, "2026-12-18", "goal_rush",
                                  shipped,
                                  [_leg("sr:match:76365923")])
            out = ps.record_from_shipped_board(run, "2026-12-18")
            self.assertEqual(out["recorded_categories"], [])
            rows = ps._read_jsonl(os.path.join(run, ps.PENDING_NAME))
            self.assertEqual(rows[0]["without"]["eventId"],
                             "sr:match:76365922")


class TestScoredBoardSettlement(unittest.TestCase):
    def test_gg_yes_settles_from_final_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            shipped = [_leg("sr:match:76365921", 1.50,
                            market="GG/NG", outcome="Yes",
                            specifier="")]
            _shipped(run, shipped)
            ps.record_shadow_slip(
                run, "2026-12-18", "goal_rush", shipped,
                [_leg("sr:match:76365922", 1.40)])
            _write(os.path.join(run, "outcome_rows.json"), {"rows": [
                {"eventId": "sr:match:76365921", "result": "2-1"},
                {"eventId": "sr:match:76365922", "result": "1-0"},
            ]})
            summary = ps.settle_run(run, "2026-12-18",
                                    today="2026-12-18")
            self.assertEqual(summary["settled_today"], 1)
            rows = ps._read_jsonl(os.path.join(run, ps.PAIRED_NAME))
            self.assertEqual(rows[0]["with"]["specifier"], "")
            self.assertAlmostEqual(rows[0]["profit_with"], 0.50)
            self.assertAlmostEqual(rows[0]["profit_without"], -1.0)
            self.assertEqual(summary["daily_count"]
                             ["settled_informative_live"], 1)
            self.assertEqual(summary["daily_count"]
                             ["remaining_to_target"], 29)

    def test_thirty_informative_units_arm_monitor(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            with_legs = [_leg("sr:match:%d" % (76366000 + i))
                         for i in range(30)]
            without = [_leg("sr:match:%d" % (76366100 + i))
                       for i in range(30)]
            ps.record_pending(run, "2026-12-18", "goal_rush",
                              with_legs, without)
            _write(os.path.join(run, "outcome_rows.json"), {"rows": [
                {"eventId": leg["eventId"], "result": "2-1"}
                for leg in with_legs + without]})
            summary = ps.settle_run(run, "2026-12-18",
                                    today="2026-12-18")
            self.assertEqual(summary["n_live_paired_units"], 30)
            self.assertNotEqual(summary["harm_status"],
                                "INSUFFICIENT")
            count = summary["daily_count"]
            self.assertEqual(count["settled_informative_live"], 30)
            self.assertEqual(count["remaining_to_target"], 0)
            self.assertEqual(
                count["by_category"]["goal_rush"]
                ["settled_informative_live"], 30)


    def test_daily_count_carries_prior_day_cumulative(self):
        with tempfile.TemporaryDirectory() as tmp:
            prior = _run(tmp, "2026-12-17")
            ps._write_jsonl(os.path.join(prior, ps.PAIRED_NAME), [
                {"date": "2026-12-17", "category": "three_odds",
                 "slot": i, "status": "settled", "source": "live",
                 "informative": True,
                 "with": _leg("sr:match:%d" % (76366300 + i)),
                 "without": _leg("sr:match:%d" % (76366400 + i)),
                 "profit_with": 0.3, "profit_without": -1.0}
                for i in range(3)])
            run = _run(tmp, "2026-12-18")
            count = ps.write_daily_count(run, "2026-12-18")
            self.assertEqual(count["settled_informative_live"], 3)
            self.assertEqual(count["remaining_to_target"], 27)
            self.assertEqual(
                count["by_category"]["goal_rush"]
                ["settled_informative_live"], 0)


class TestStrategyBuilderStash(unittest.TestCase):
    def test_without_take_is_pre_goals_rich_rank(self):
        # Pool arrives goals-rich ranked (low edge first); the
        # without take must be the plain category rank of the
        # same pool, so shipped vs without can differ.
        def pool_leg(i, edge):
            return {"eventId": "sr:match:%d" % (76366200 + i),
                    "market": "Over/Under", "outcome": "Over 1.5",
                    "specifier": "total=1.5", "odds": 1.30,
                    "value_edge": edge, "combined_score": edge,
                    "kickoff_wat": "2026-12-18 20:00"}
        pool = [pool_leg(0, 1.0), pool_leg(1, 9.0),
                pool_leg(2, 5.0)]
        cat = {"name": "goal_rush",
               "build": {"kind": "top_n", "n": 2, "family": "goals",
                         "best_line_families": ["totals"]}}
        cfg = {"global": {"goals_rich": {
            "enabled": True, "shadow": False,
            "kill_switch": False,
            "promoted_categories": ["goal_rush"]}}}
        sb._GOAL_RUSH_WITHOUT[0] = None
        with mock.patch.object(
                sb, "_family_candidates",
                return_value=(list(pool), {})):
            legs, _q, _s, _n = sb._build_top_n(cat, [], cfg)
        self.assertEqual([l["eventId"] for l in legs],
                         ["sr:match:76366200", "sr:match:76366201"])
        without = sb._GOAL_RUSH_WITHOUT[0]
        self.assertEqual([l["eventId"] for l in without],
                         ["sr:match:76366201", "sr:match:76366202"])
        # Recording shipped vs without yields informative pairs.
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            notes = []
            sb._record_goals_rich_paired(
                "goal_rush", legs, lambda: without, notes,
                run_dir=run)
            rows = ps._read_jsonl(os.path.join(run, ps.PENDING_NAME))
            self.assertTrue(any(r["informative"] for r in rows))
            self.assertTrue(os.path.exists(
                os.path.join(run, ps.DAILY_COUNT_NAME)))


if __name__ == "__main__":
    unittest.main()
