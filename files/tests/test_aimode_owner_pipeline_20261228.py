"""Lane 4577 owner pipeline wiring tests.

The stage sits after acquisition and before analysis. Any active agent
claims the job, expected goals go first, answers return verbatim, and
the analysis gate waits with named pending tasks until the caller
records consumption through the existing apply path.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_owner_pipeline as stage


def tiers():
    return [
        {"tier": "stats_gap_thin", "entries": [
            {"eventId": "sr:match:1", "side": "home", "rank": 1,
             "query": "stats home query"}]},
        {"tier": "xg_all_fixtures", "entries": [
            {"eventId": "sr:match:1", "side": "home", "rank": 1,
             "query": "xg home query"},
            {"eventId": "sr:match:1", "side": "away", "rank": 2,
             "query": "xg away query"}]},
        {"tier": "referee_injuries_shared", "entries": [
            {"eventId": "sr:match:1", "rank": 1,
             "query": "referee query"}]},
    ]


class OwnerPipelineTest(unittest.TestCase):
    def test_pack_coverage_and_xg_first(self):
        seen = []

        def runner(queries):
            seen.extend(queries)
            return {q: "raw " + q for q in queries}

        result = stage.run_owner_stage(
            tiers(), "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0)
        self.assertEqual(result["census"]["total"], 4)
        self.assertEqual(result["census"]["xg"]["total"], 2)
        self.assertEqual(seen[:2], ["xg home query", "xg away query"])
        self.assertEqual(result["answers"]["xg home query"],
                         "raw xg home query")
        # Answered is not consumed, so analysis still waits by name.
        self.assertEqual(result["gate"]["state"], "wait")
        self.assertEqual(len(result["gate"]["pending_task_ids"]), 4)

    def test_gate_ready_only_after_consumed_records(self):
        def runner(queries):
            return {q: "raw" for q in queries}

        result = stage.run_owner_stage(
            tiers(), "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0)
        job = result["job"]
        stage.mark_consumed(job, "agent-a",
                            list(job.tasks), now=1001.0)
        gate = job.analysis_gate(1001.0)
        self.assertEqual(gate["state"], "ready")
        self.assertEqual(gate["pending_task_ids"], [])

    def test_second_agent_blocked_then_resumes_after_expiry(self):
        def runner(queries):
            return {}

        first = stage.run_owner_stage(
            tiers(), "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0, max_batches=1)
        job = first["job"]
        blocked = stage.run_owner_stage(
            tiers(), "2026-12-28", "gen-1", "agent-b", runner,
            now=1010.0, pace_seconds=0, job=job)
        self.assertFalse(blocked["claimed"])
        self.assertEqual(blocked["owner"], "agent-a")

        def good_runner(queries):
            return {q: "raw" for q in queries}

        resumed = stage.run_owner_stage(
            tiers(), "2026-12-28", "gen-1", "agent-b", good_runner,
            now=1000.0 + 301, pace_seconds=0, job=job)
        self.assertTrue(resumed["claimed"])
        self.assertTrue(resumed["resumed"])
        self.assertEqual(len(resumed["answers"]), 4)

    def test_blocked_shard_returns_tasks_pending_by_name(self):
        def runner(queries):
            return {queries[0]: "captcha challenge"}

        result = stage.run_owner_stage(
            tiers(), "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0, max_batches=1)
        self.assertEqual(result["answers"], {})
        self.assertEqual(result["gate"]["state"], "wait")
        self.assertEqual(len(result["gate"]["pending_task_ids"]), 4)
        self.assertEqual(result["census"]["by_state"]["pending"], 4)

    def test_save_load_round_trip_resumes_same_job(self):
        def runner(queries):
            return {q: "raw" for q in queries}

        result = stage.run_owner_stage(
            tiers(), "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0, max_batches=1)
        record = stage.save_job(result["job"])
        loaded = stage.load_job(record)
        self.assertEqual(loaded.census()["total"], 4)
        self.assertEqual(loaded.owner, "agent-a")
        self.assertEqual(
            loaded.census()["by_state"],
            result["job"].census()["by_state"])


if __name__ == "__main__":
    unittest.main()
