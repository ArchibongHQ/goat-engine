"""State guard tests for the AI Mode acquisition owner job.

The analysis gate is only truthful if a task cannot reach a terminal
state without being driven there, a terminal record cannot be
rewritten, and a replacement owner can resume every in flight task a
dead owner left behind.
"""

import unittest

from aimode_acquisition_owner import AcquisitionJob


def make_job():
    return AcquisitionJob(
        board_date="2026-12-28",
        generation_id="gen-1",
        tasks=[
            {"task_id": "t-xg", "event_id": "sr:match:1", "field": "xg",
             "side": "home", "query": "q1"},
            {"task_id": "t-ref", "event_id": "sr:match:2",
             "field": "referee", "side": None, "query": "q2"},
        ],
        batch_size=2,
        pace_seconds=60,
        lease_seconds=300,
    )


class OwnerStateGuardTest(unittest.TestCase):
    def test_pending_cannot_be_consumed_or_answered_without_claim(self):
        job = make_job()
        job.claim("agent-a", now=1000)
        with self.assertRaises(ValueError):
            job.record("agent-a", "t-xg", "consumed", now=1000)
        with self.assertRaises(ValueError):
            job.record("agent-a", "t-xg", "answered", now=1000)
        self.assertEqual(job.tasks["t-xg"]["state"], "pending")
        self.assertEqual(job.analysis_gate(now=1000)["state"], "wait")

    def test_terminal_states_cannot_be_rewritten(self):
        job = make_job()
        job.claim("agent-a", now=1000)
        job.next_batch("agent-a", now=1000)
        job.record("agent-a", "t-xg", "consumed", now=1010)
        job.record("agent-a", "t-ref", "expired", now=1010,
                   reason="kickoff_buffer")
        with self.assertRaises(ValueError):
            job.record("agent-a", "t-xg", "pending", now=1020)
        with self.assertRaises(ValueError):
            job.record("agent-a", "t-ref", "consumed", now=1020)
        with self.assertRaises(ValueError):
            job.record("agent-a", "t-ref", "expired", now=1020,
                       reason="rewritten")
        self.assertEqual(job.tasks["t-ref"]["reason"], "kickoff_buffer")
        self.assertEqual(job.analysis_gate(now=1020)["state"], "ready")

    def test_lawful_routes_still_pass(self):
        job = make_job()
        job.claim("agent-a", now=1000)
        job.next_batch("agent-a", now=1000)
        job.record("agent-a", "t-xg", "answered", now=1010)
        job.record("agent-a", "t-xg", "accepted", now=1010)
        job.record("agent-a", "t-xg", "joined", now=1010)
        job.record("agent-a", "t-xg", "consumed", now=1010)
        # A rejected answer returns to pending for a fresh attempt.
        job.record("agent-a", "t-ref", "answered", now=1010)
        job.record("agent-a", "t-ref", "pending", now=1010,
                   reason="answer_rejected")
        self.assertEqual(job.tasks["t-ref"]["state"], "pending")

    def test_takeover_resumes_in_flight_tasks(self):
        # Test change reason, lane 4651: answered and joined work
        # already holds verbatim evidence in the saved answers
        # record, so takeover keeps it instead of re-querying.
        # Only claimed tasks resume as pending.
        job = make_job()
        job.claim("agent-a", now=1000)
        job.next_batch("agent-a", now=1000)
        job.record("agent-a", "t-xg", "answered", now=1010)
        takeover = job.claim("agent-b", now=1400)
        self.assertTrue(takeover["resumed"])
        self.assertEqual(job.tasks["t-xg"]["state"], "answered")
        self.assertEqual(job.tasks["t-ref"]["state"], "pending")
        self.assertEqual(job.tasks["t-ref"]["reason"],
                         "owner_takeover_resume")
        batch = job.next_batch("agent-b", now=1400)
        self.assertEqual({t["task_id"] for t in batch["tasks"]},
                         {"t-ref"})

    def test_corrupt_saved_state_refused_by_name(self):
        job = make_job()
        job.tasks["t-xg"]["state"] = "done"
        with self.assertRaises(ValueError) as caught:
            job.census()
        self.assertIn("t-xg", str(caught.exception))
        self.assertIn("done", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
