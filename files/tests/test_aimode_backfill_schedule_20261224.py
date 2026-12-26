import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import aimode_backfill_schedule as sched

NOW = datetime(2026, 12, 24, 2, 0, tzinfo=timezone.utc)


def gap(event, field="xg.home", hours=6, markets=200, severity=2):
    return {"event_id": event, "field": field,
            "query": "%s expected goals" % event,
            "kickoff_utc": (NOW + timedelta(hours=hours)).isoformat(),
            "market_count": markets, "severity": severity}


class FakeClock:
    def __init__(self, start):
        self.now = start
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class TestQueue(unittest.TestCase):
    def test_no_40_query_cap(self):
        tasks = sched.build_queue([gap("e%d" % i) for i in range(250)])
        self.assertEqual(len(tasks), 250)

    def test_dedupe_same_event_field_query(self):
        tasks = sched.build_queue([gap("e1"), gap("e1"),
                                   gap("e1", field="xg.away")])
        self.assertEqual(len(tasks), 2)

    def test_priority_earliest_kickoff_then_severity_then_markets(self):
        tasks = sched.build_queue([
            gap("late", hours=10), gap("soon-low", hours=2, severity=1),
            gap("soon-high", hours=2, severity=3, markets=10),
            gap("soon-high-big", hours=2, severity=3, markets=300)])
        self.assertEqual([t.event_id for t in tasks],
                         ["soon-high-big", "soon-high", "soon-low", "late"])


class TestWorkersAndShards(unittest.TestCase):
    def test_worker_count_from_load_and_route_pages_no_fixed_cap(self):
        tasks = sched.build_queue([gap("e%d" % i) for i in range(100)])
        routes = [sched.Route("cloud", pages=20),
                  sched.Route("hp", pages=20)]
        quiet = sched.worker_count(tasks, routes, load1=0.0, now=0)
        loaded = sched.worker_count(tasks, routes, load1=7.5, now=0)
        self.assertGreater(quiet, 8)          # no arbitrary cap
        self.assertEqual(loaded, 1)           # load headroom governs
        self.assertEqual(
            sched.worker_count(tasks, routes, load1=9.0, now=0), 1)

    def test_captcha_route_gets_no_shards(self):
        tasks = sched.build_queue([gap("e%d" % i) for i in range(10)])
        routes = [sched.Route("vm", pages=4, cooldown_until=9999),
                  sched.Route("cloud", pages=2)]
        shards = sched.shard_queue(tasks, routes, load1=0.0, now=100)
        self.assertTrue(shards)
        self.assertEqual({s["route"] for s in shards}, {"cloud"})
        # One page answers many queries in sequence inside its shard.
        self.assertEqual(sum(len(s["tasks"]) for s in shards), 10)

    def test_no_healthy_route_no_workers(self):
        tasks = sched.build_queue([gap("e1")])
        routes = [sched.Route("vm", healthy=False)]
        self.assertEqual(sched.worker_count(tasks, routes, 0.0, 0), 0)
        self.assertEqual(sched.shard_queue(tasks, routes, 0.0, 0), [])


class TestGateAndLateMerge(unittest.TestCase):
    def test_analysis_waits_only_inside_named_deadline(self):
        tasks = sched.build_queue([
            gap("soon", hours=2),      # buffer deadline NOW+90m
            gap("later", hours=12),    # never blocks analysis
            gap("started", hours=-1)])  # inside buffer already
        decision = sched.analysis_gate(
            tasks, NOW, NOW + timedelta(hours=3))
        self.assertTrue(decision["wait"])
        self.assertEqual(len(decision["blocking_task_ids"]), 1)
        self.assertEqual(len(decision["continuing_task_ids"]), 1)
        self.assertEqual(len(decision["expired_task_ids"]), 1)

    def test_far_fixtures_never_block_analysis(self):
        tasks = sched.build_queue([gap("later", hours=12)])
        decision = sched.analysis_gate(
            tasks, NOW, NOW + timedelta(hours=3))
        self.assertFalse(decision["wait"])

    def test_late_merge_before_arbiter_and_slips_only(self):
        task = sched.build_queue([gap("e1", hours=6)])[0]
        self.assertTrue(sched.late_merge_allowed(task, NOW, "before_arbiter"))
        self.assertTrue(sched.late_merge_allowed(task, NOW, "before_slips"))
        self.assertFalse(sched.late_merge_allowed(task, NOW, "after_slips"))
        inside = NOW + timedelta(hours=5, minutes=45)
        self.assertFalse(
            sched.late_merge_allowed(task, inside, "before_arbiter"))


class TestRunBackfill(unittest.TestCase):
    def _run(self, tasks, routes, ask, clock=None, **kw):
        buckets = {}

        def merge(task, answer):
            node = buckets.setdefault(task.event_id, {})
            parts = task.field.split(".")
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = answer

        clock = clock or FakeClock(NOW.timestamp())
        result = sched.run_backfill(
            tasks, routes, ask, merge,
            lambda t: buckets.get(t.event_id, {}),
            clock=clock, sleep=clock.sleep, **kw)
        return result, buckets, clock

    def test_merged_not_consumed_without_real_reader(self):
        tasks = sched.build_queue([gap("e1"), gap("e2")])

        def ask(route, task):
            return {"status": "answered", "answer": 1.42}

        result, buckets, _ = self._run(
            tasks, [sched.Route("cloud", pages=2)], ask)
        self.assertEqual(result["merged"], 2)
        self.assertEqual(result["consumed"], 0)
        self.assertEqual(buckets["e1"]["xg"]["home"], 1.42)

    def test_merge_that_writes_nothing_is_not_consumed(self):
        tasks = sched.build_queue([gap("e1")])
        result = sched.run_backfill(
            tasks, [sched.Route("cloud")],
            lambda r, t: {"status": "answered", "answer": 1.0},
            lambda t, a: None, lambda t: {},
            clock=FakeClock(NOW.timestamp()), sleep=lambda s: None)
        self.assertEqual(result["merged"], 1)
        self.assertEqual(result["consumed"], 0)

    def test_captcha_switches_route_and_finishes(self):
        tasks = sched.build_queue([gap("e%d" % i) for i in range(6)])
        routes = [sched.Route("vm", pages=2),
                  sched.Route("cloud", pages=2)]

        def ask(route, task):
            if route == "vm":
                return {"status": "captcha"}
            return {"status": "answered", "answer": 1.1}

        result, _, _ = self._run(tasks, routes, ask)
        self.assertEqual(result["merged"], 6)
        self.assertEqual(result["consumed"], 0)
        vm = [r for r in routes if r.name == "vm"][0]
        self.assertGreater(vm.captcha_count, 0)
        self.assertTrue(all("cloud" in t.routes_tried for t in tasks))

    def test_error_retries_with_backoff_then_answers(self):
        tasks = sched.build_queue([gap("e1")])
        calls = []

        def ask(route, task):
            calls.append(route)
            if len(calls) < 3:
                return {"status": "error", "error": "timeout"}
            return {"status": "answered", "answer": 0.9}

        result, _, clock = self._run(
            tasks, [sched.Route("cloud")], ask)
        self.assertEqual(result["merged"], 1)
        self.assertEqual(result["consumed"], 0)
        self.assertEqual(tasks[0].attempts, 3)
        self.assertTrue(clock.slept)
        self.assertGreaterEqual(min(clock.slept), sched.BACKOFF_BASE_S)

    def test_expired_fixture_recorded_late_unmerged_not_asked(self):
        tasks = sched.build_queue([gap("gone", hours=0.2)])
        asked = []
        result, _, _ = self._run(
            tasks, [sched.Route("cloud")],
            lambda r, t: asked.append(t) or {"status": "answered",
                                             "answer": 1.0})
        self.assertEqual(asked, [])
        self.assertEqual(result["late_unmerged"], 1)

    def test_shards_run_in_parallel(self):
        import threading
        tasks = sched.build_queue([gap("e%d" % i) for i in range(8)])
        live = {"now": 0, "peak": 0}
        lock = threading.Lock()
        # Barrier, not a fixed sleep: under pool load a 50ms sleep
        # can elapse before a second shard thread is scheduled, so
        # peak read 1 on a parallel run (26 Dec 2026 suite red).
        # Waiting for a partner proves concurrency deterministically;
        # a sequential run times out and peak stays 1.
        barrier = threading.Barrier(2)

        def ask(route, task):
            with lock:
                live["now"] += 1
                live["peak"] = max(live["peak"], live["now"])
            try:
                barrier.wait(timeout=10)
            except threading.BrokenBarrierError:
                pass
            with lock:
                live["now"] -= 1
            return {"status": "answered", "answer": 1.0}
        result, _, _ = self._run(
            tasks, [sched.Route("cloud", pages=4),
                    sched.Route("hp", pages=4)], ask, load1=0.0)
        self.assertEqual(result["merged"], 8)
        self.assertEqual(result["consumed"], 0)
        self.assertGreater(live["peak"], 1)

    def test_empty_on_every_route_is_completed_unknown(self):
        tasks = sched.build_queue([gap("e1")])
        result, _, _ = self._run(
            tasks, [sched.Route("cloud"), sched.Route("vm")],
            lambda r, t: {"status": "empty", "error": "no data"})
        self.assertEqual(result["unavailable"], 1)
        self.assertEqual(result["pending"], 0)
        self.assertEqual(set(tasks[0].empty_routes), {"cloud", "vm"})

    def test_no_cap_run_over_40_tasks(self):
        tasks = sched.build_queue([gap("e%d" % i) for i in range(120)])
        result, _, _ = self._run(
            tasks, [sched.Route("cloud", pages=16)],
            lambda r, t: {"status": "answered", "answer": 1.0})
        self.assertEqual(result["merged"], 120)
        self.assertEqual(result["consumed"], 0)


class TestCheckpoint(unittest.TestCase):
    def test_resume_keeps_done_and_requeues_in_progress(self):
        tasks = sched.build_queue([gap("e1"), gap("e2"), gap("e3")])
        tasks[0].status = "merged"
        tasks[0].answer = 1.4
        tasks[0].fetched_at = NOW.isoformat()
        assert sched.stamp_consumed_by_reader(
            tasks[0], "story_selector", None, 1.4)
        tasks[1].status = "in_progress"
        tasks[1].attempts = 2
        routes = [sched.Route("cloud", pages=2, captcha_count=1)]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "checkpoint.json")
            sched.Checkpoint(path).save(tasks, routes)
            loaded_tasks, loaded_routes = sched.Checkpoint(path).load()
        by_event = {t.event_id: t for t in loaded_tasks}
        self.assertEqual(by_event["e1"].status, "consumed")
        self.assertEqual(by_event["e2"].status, "pending")
        self.assertEqual(by_event["e2"].attempts, 2)
        self.assertEqual(loaded_routes[0].captcha_count, 1)

    def test_stage_plan_gap_scan_right_after_acquisition(self):
        stages = [row["stage"] for row in sched.stage_plan()]
        self.assertEqual(stages[0], "acquire_fixtures")
        self.assertEqual(stages[1], "aimode_gap_scan")
        self.assertIn("late_merge_before_arbiter", stages)
        self.assertIn("late_merge_before_slips", stages)


if __name__ == "__main__":
    unittest.main()
