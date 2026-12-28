"""Tests for the agent-agnostic AI Mode acquisition owner job.

The job exists so any available OddxG agent can drive daily cloud shard
acquisition to completion before analysis, and a replacement agent can
resume the same saved state when the first owner stops.
"""

import unittest

from aimode_acquisition_owner import AcquisitionJob


def make_job():
    return AcquisitionJob(
        board_date="2026-12-28",
        generation_id="gen-1",
        tasks=[
            {"task_id": "t-xg-home", "event_id": "sr:match:1", "field": "xg", "side": "home", "query": "q1"},
            {"task_id": "t-xg-away", "event_id": "sr:match:1", "field": "xg", "side": "away", "query": "q2"},
            {"task_id": "t-ref", "event_id": "sr:match:2", "field": "referee", "side": None, "query": "q3"},
        ],
        batch_size=2,
        pace_seconds=60,
        lease_seconds=300,
    )


class AcquisitionOwnerTest(unittest.TestCase):
    def test_any_agent_claims_and_live_lease_blocks_second_owner(self):
        job = make_job()
        self.assertTrue(job.claim("agent-a", now=1000)["claimed"])
        blocked = job.claim("agent-b", now=1100)
        self.assertFalse(blocked["claimed"])
        self.assertEqual(blocked["owner"], "agent-a")

    def test_expired_lease_takeover_resumes_unfinished_tasks(self):
        job = make_job()
        job.claim("agent-a", now=1000)
        batch = job.next_batch("agent-a", now=1000)
        self.assertEqual([t["task_id"] for t in batch["tasks"]], ["t-xg-home", "t-xg-away"])
        job.record("agent-a", "t-xg-home", "consumed", now=1010)
        takeover = job.claim("agent-b", now=1400)
        self.assertTrue(takeover["claimed"])
        self.assertTrue(takeover["resumed"])
        gate = job.analysis_gate(now=1400)
        self.assertEqual(gate["state"], "wait")
        self.assertIn("t-xg-away", gate["pending_task_ids"])

    def test_heartbeat_extends_lease(self):
        job = make_job()
        job.claim("agent-a", now=1000)
        job.heartbeat("agent-a", now=1200)
        self.assertFalse(job.claim("agent-b", now=1400)["claimed"])
        self.assertTrue(job.claim("agent-b", now=1600)["claimed"])

    def test_pacing_holds_next_batch_until_allowed_time(self):
        job = make_job()
        job.claim("agent-a", now=1000)
        job.next_batch("agent-a", now=1000)
        held = job.next_batch("agent-a", now=1030)
        self.assertEqual(held["tasks"], [])
        self.assertEqual(held["next_allowed_at"], 1060)
        job.record("agent-a", "t-xg-home", "consumed", now=1030)
        job.record("agent-a", "t-xg-away", "consumed", now=1030)
        later = job.next_batch("agent-a", now=1060)
        self.assertEqual([t["task_id"] for t in later["tasks"]], ["t-ref"])

    def test_stopped_shard_returns_claimed_tasks_to_pending(self):
        job = make_job()
        job.claim("agent-a", now=1000)
        job.next_batch("agent-a", now=1000)
        job.stop_shard("agent-a", "usage_limit", now=1010)
        census = job.census()
        self.assertEqual(census["by_state"]["pending"], 3)
        self.assertEqual(census["stop_reason"], "usage_limit")

    def test_census_names_expected_goals_separately(self):
        job = make_job()
        job.claim("agent-a", now=1000)
        job.next_batch("agent-a", now=1000)
        job.record("agent-a", "t-xg-home", "consumed", now=1010)
        census = job.census()
        self.assertEqual(census["xg"]["total"], 2)
        self.assertEqual(census["xg"]["consumed"], 1)
        self.assertEqual(census["by_field"]["referee"]["pending"], 1)

    def test_gate_ready_only_when_every_task_terminal(self):
        job = make_job()
        job.claim("agent-a", now=1000)
        job.next_batch("agent-a", now=1000)
        job.record("agent-a", "t-xg-home", "consumed", now=1010)
        job.record("agent-a", "t-xg-away", "unavailable_named", now=1010, reason="route_blocked")
        self.assertEqual(job.analysis_gate(now=1010)["state"], "wait")
        job.next_batch("agent-a", now=1060)
        job.record("agent-a", "t-ref", "expired", now=1070, reason="kickoff_buffer")
        gate = job.analysis_gate(now=1070)
        self.assertEqual(gate["state"], "ready")
        self.assertEqual(gate["pending_task_ids"], [])

    def test_duplicate_task_and_unknown_state_refused(self):
        with self.assertRaises(ValueError):
            AcquisitionJob(
                board_date="2026-12-28",
                generation_id="gen-1",
                tasks=[
                    {"task_id": "t1", "event_id": "e1", "field": "xg", "side": "home", "query": "q"},
                    {"task_id": "t1", "event_id": "e1", "field": "xg", "side": "away", "query": "q"},
                ],
            )
        job = make_job()
        job.claim("agent-a", now=1000)
        with self.assertRaises(ValueError):
            job.record("agent-a", "t-xg-home", "done", now=1000)


if __name__ == "__main__":
    unittest.main()
