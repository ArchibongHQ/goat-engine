"""Lane 4594 owner pacing and blocked tests.

Lane 4591 fresh review found the stage drove one batch of 6 per call
at default pace, retried a blocked shard inside the same call, never
capped retries, and sent duplicate exact queries once per task.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_owner_pipeline as stage


def tiers(count, query_prefix="xg query"):
    return [{"tier": "xg_all_fixtures", "entries": [
        {"eventId": "sr:match:%d" % i, "side": "home",
         "query": "%s %d" % (query_prefix, i)}
        for i in range(count)]}]


class PacingBlockedTest(unittest.TestCase):
    def test_real_clock_drives_more_than_one_batch_at_pace(self):
        clock = [1000.0]
        sleeps = []

        def sleeper(seconds):
            sleeps.append(seconds)
            clock[0] += seconds

        seen = []

        def runner(queries):
            seen.extend(queries)
            return {q: "raw " + q for q in queries}

        result = stage.run_owner_stage(
            tiers(14), "2026-12-28", "gen-1", "agent-a", runner,
            now=lambda: clock[0], pace_seconds=60, batch_size=6,
            sleeper=sleeper)
        self.assertEqual(len(seen), 14)
        self.assertEqual(len(result["answers"]), 14)
        self.assertEqual(result["batches"], 3)
        self.assertEqual(sleeps, [60, 60])
        self.assertEqual(result["queries_sent"], 14)

    def test_blocked_shard_stops_this_call_pending_named(self):
        calls = []

        def runner(queries):
            calls.append(list(queries))
            return {queries[0]: "captcha challenge"}

        result = stage.run_owner_stage(
            tiers(4), "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["stopped_reason"], "shard_blocked")
        self.assertEqual(result["answers"], {})
        self.assertEqual(result["census"]["by_state"]["pending"], 4)
        self.assertEqual(len(result["gate"]["pending_task_ids"]), 4)

    def test_dropped_query_hits_retry_cap_named_terminal(self):
        calls = []

        def runner(queries):
            calls.append(list(queries))
            return {}

        result = stage.run_owner_stage(
            tiers(1), "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0, max_attempts=3)
        self.assertEqual(len(calls), 3)
        self.assertEqual(
            result["census"]["by_state"]["unavailable_named"], 1)
        task = list(result["job"].tasks.values())[0]
        self.assertIn("retry_cap_exceeded", task["reason"])
        self.assertEqual(task["attempts"], 3)
        self.assertEqual(result["gate"]["state"], "ready")

    def test_duplicate_exact_query_sent_once_both_answered(self):
        pack = [{"tier": "xg_all_fixtures", "entries": [
            {"eventId": "sr:match:1", "side": "home",
             "query": "same team xg query"},
            {"eventId": "sr:match:2", "side": "away",
             "query": "same team xg query"}]}]
        seen = []

        def runner(queries):
            seen.extend(queries)
            return {q: "raw answer" for q in queries}

        result = stage.run_owner_stage(
            pack, "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0)
        self.assertEqual(seen, ["same team xg query"])
        self.assertEqual(result["queries_sent"], 1)
        self.assertEqual(result["census"]["by_state"]["answered"], 2)
        self.assertEqual(
            result["answers"], {"same team xg query": "raw answer"})


if __name__ == "__main__":
    unittest.main()
