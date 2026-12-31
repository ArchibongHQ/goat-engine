"""Failing-first regressions for J scoring guard sequence.

Historical and fresh scoring routes stay separate, run on isolated
copies with fakes only. Historical route moves the tracker from 21 to
exactly 22, refuses stale fetch reuse, holds disputed fixtures out by
name, cites hash change and row readback, and refuses a second run for
the same date. Fresh route holds unfinished, postponed and void
fixtures out by name, reconciles output to shipped legs, and reports
hit rate against claimed confidence first and closing line value
second.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import scoring_guard_sequence as sgs


def make_tracker(tmp):
    path = os.path.join(tmp, "tracker.json")
    days = [{"date": "2026-12-%02d" % d} for d in range(1, 22)]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"days": days}, fh)
    return path


def rows():
    return [
        {"event_id": "sr:1", "status": "finished", "home_goals": 2,
         "away_goals": 1, "result": "Home"},
        {"event_id": "sr:2", "status": "finished", "home_goals": 0,
         "away_goals": 0, "result": "Draw"},
    ]


def legs():
    return [{"event_id": "sr:1", "outcome": "Home", "odds": 1.5},
            {"event_id": "sr:2", "outcome": "Draw", "odds": 3.2}]


class HistoricalRouteTests(unittest.TestCase):
    def test_21_to_22_with_hash_change_and_row_readback(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = make_tracker(tmp)
            primary = sgs.fetch_results(rows(), source="betexplorer",
                                        fetched_at="2026-12-31T09:00:00Z")
            secondary = sgs.fetch_results(rows(), source="secondsource",
                                          fetched_at="2026-12-31T09:01:00Z")
            result = sgs.historical_route(
                tracker, primary=primary, secondary=secondary,
                shipped_legs=legs(),
                claimed_confidences={"sr:1": 0.7, "sr:2": 0.4},
                closing_lines={"sr:1": 0.05, "sr:2": -0.02},
                expected_before=21)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["route"], "historical")
            self.assertEqual(result["tracker_before"]["rows"], 21)
            self.assertEqual(result["tracker_after"]["rows"], 22)
            self.assertNotEqual(result["tracker_before"]["sha256"],
                                result["tracker_after"]["sha256"])
            self.assertEqual(result["tracker_row_readback"]["date"],
                             "2026-12-24")
            self.assertEqual(result["metrics"]["order"], [
                "hit_rate_against_claimed_confidence",
                "closing_line_value"])
            self.assertEqual(
                result["metrics"]["hit_rate_against_claimed_confidence"],
                1.0)
            self.assertEqual(result["metrics"]["claimed_confidence_mean"],
                             0.55)
            self.assertEqual(result["metrics"]["closing_line_value_mean"],
                             0.015)

    def test_stale_fetch_reuse_refused_and_tracker_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = make_tracker(tmp)
            before = sgs.read_tracker(tracker)
            primary = sgs.fetch_results(rows(), source="betexplorer",
                                        fetched_at="2026-12-25T05:00:00Z",
                                        stale=True)
            secondary = sgs.fetch_results(
                rows(), source="secondsource",
                fetched_at="2026-12-31T09:00:00Z")
            result = sgs.historical_route(
                tracker, primary=primary, secondary=secondary,
                shipped_legs=legs())
            self.assertFalse(result["ok"])
            self.assertIn("stale_fetch_reuse", result["stopped"])
            self.assertEqual(sgs.read_tracker(tracker)["sha256"],
                             before["sha256"])

    def test_disputed_fixture_held_out_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = make_tracker(tmp)
            other = rows()
            other[0] = dict(other[0], home_goals=3)
            primary = sgs.fetch_results(rows(), source="betexplorer",
                                        fetched_at="2026-12-31T09:00:00Z")
            secondary = sgs.fetch_results(other, source="seconds",
                                          fetched_at="2026-12-31T09:01:00Z")
            result = sgs.historical_route(
                tracker, primary=primary, secondary=secondary,
                shipped_legs=legs())
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["disputed"], ["sr:1"])
            held = {row["event_id"]: row["state"]
                    for row in result["held_out"]}
            self.assertEqual(held.get("sr:1"), "disputed")
            self.assertEqual(len(result["scored"]), 1)

    def test_second_run_same_date_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = make_tracker(tmp)
            primary = sgs.fetch_results(rows(), source="betexplorer",
                                        fetched_at="2026-12-31T09:00:00Z")
            secondary = sgs.fetch_results(
                rows(), source="secondsource",
                fetched_at="2026-12-31T09:01:00Z")
            first = sgs.historical_route(
                tracker, primary=primary, secondary=secondary,
                shipped_legs=legs())
            self.assertTrue(first["ok"])
            after_first = sgs.read_tracker(tracker)
            second = sgs.historical_route(
                tracker, primary=primary, secondary=secondary,
                shipped_legs=legs())
            self.assertFalse(second["ok"])
            self.assertIn("second_run_same_date", second["stopped"])
            self.assertEqual(sgs.read_tracker(tracker)["sha256"],
                             after_first["sha256"])

    def test_identity_by_team_name_and_route_conflation_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = make_tracker(tmp)
            primary = sgs.fetch_results(rows(), source="betexplorer",
                                        fetched_at="2026-12-31T09:00:00Z")
            secondary = sgs.fetch_results(
                rows(), source="secondsource",
                fetched_at="2026-12-31T09:01:00Z")
            bad_legs = [dict(l, identity_by="team_name") for l in legs()]
            result = sgs.historical_route(
                tracker, primary=primary, secondary=secondary,
                shipped_legs=bad_legs, route=sgs.FRESH)
            self.assertFalse(result["ok"])
            self.assertIn("identity_by_team_name", result["stopped"])
            self.assertIn("route_conflated", result["stopped"])


class FreshRouteTests(unittest.TestCase):
    def test_unfinished_postponed_void_held_out_and_reconciled(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = make_tracker(tmp)
            results = sgs.fetch_results([
                {"event_id": "sr:1", "status": "finished",
                 "home_goals": 1, "away_goals": 0, "result": "Home"},
                {"event_id": "sr:2", "status": "postponed"},
                {"event_id": "sr:3", "status": "finished",
                 "home_goals": 2, "away_goals": 2, "result": "Draw"},
            ], source="fresh", fetched_at="2026-12-31T18:00:00Z")
            shipped = [
                {"event_id": "sr:1", "outcome": "Home"},
                {"event_id": "sr:2", "outcome": "Home"},
                {"event_id": "sr:3", "outcome": "Home"},
            ]
            result = sgs.fresh_route(
                tracker, board_date="2026-12-31",
                generation_id="gen-fresh-35", results=results,
                shipped_legs=shipped,
                claimed_confidences={"sr:1": 0.6, "sr:3": 0.5},
                closing_lines={"sr:1": 0.03, "sr:3": -0.01})
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["route"], "fresh")
            self.assertEqual(result["reconciliation"],
                             {"shipped": 3, "scored": 2, "held_out": 0,
                              "void": 1})
            self.assertEqual([r["event_id"] for r in result["void"]],
                             ["sr:2"])
            self.assertEqual(result["tracker_after"]["rows"], 22)

    def test_unfinished_fixture_named_held_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = make_tracker(tmp)
            results = sgs.fetch_results([
                {"event_id": "sr:1", "status": "finished",
                 "home_goals": 1, "away_goals": 0, "result": "Home"},
                {"event_id": "sr:2", "status": "in_play"},
            ], source="fresh", fetched_at="2026-12-31T18:00:00Z")
            shipped = [{"event_id": "sr:1", "outcome": "Home"},
                       {"event_id": "sr:2", "outcome": "Home"}]
            result = sgs.fresh_route(
                tracker, board_date="2026-12-31",
                generation_id="gen-fresh-35", results=results,
                shipped_legs=shipped)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["held_out"],
                             [{"event_id": "sr:2", "state": "in_play"}])
            self.assertEqual(len(result["scored"]), 1)

    def test_fresh_route_rejects_historical_label_and_missing_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = make_tracker(tmp)
            results = sgs.fetch_results(rows(), source="fresh",
                                        fetched_at="2026-12-31T18:00:00Z")
            result = sgs.fresh_route(
                tracker, board_date="2026-12-31", generation_id=None,
                results=results, shipped_legs=legs(),
                route=sgs.HISTORICAL)
            self.assertFalse(result["ok"])
            self.assertIn("route_conflated", result["stopped"])
            self.assertIn("generation_missing", result["stopped"])

    def test_second_reader_reconciles_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = make_tracker(tmp)
            results = sgs.fetch_results(rows(), source="fresh",
                                        fetched_at="2026-12-31T18:00:00Z")
            verdict = sgs.fresh_route(
                tracker, board_date="2026-12-31",
                generation_id="gen-fresh-35", results=results,
                shipped_legs=legs())
            check = sgs.second_reader_reconcile([verdict], tracker)
            self.assertTrue(check["ok"], check["mismatches"])
            self.assertEqual(check["counts"]["tracker_rows"], 22)
            self.assertFalse(sgs.second_reader_reconcile("bad", tracker)["ok"])


if __name__ == "__main__":
    unittest.main()
