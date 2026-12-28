"""Lane 4651: answered work carries, never re-queried.

Lane 4642 review: generation carry reset answered tasks to pending
even though the answers file already holds the verbatim answer, so
the next owner re-queried work already done. Only a claimed task
has no answer yet. Answered, accepted and joined tasks keep state,
attempts and funnel milestones across carry and takeover, and a
consumed record can still close them with no new evidence.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_acquisition_owner import AcquisitionJob
from aimode_owner_caller import run_caller


def pack():
    return {"tiers": [{"tier": "xg_all_fixtures", "entries": [
        {"eventId": "e1", "query": "xg A", "side": "home",
         "field": "xg"}]}], "excluded_fixtures": []}


def job_with(states):
    tasks = [{"task_id": "t%d" % i, "event_id": "e1", "field": "xg",
              "side": "home", "query": "q%d" % i}
             for i in range(len(states))]
    job = AcquisitionJob("2026-12-28", "early", tasks,
                         batch_size=10, pace_seconds=0)
    job.claim("agent-a", 1000.0)
    job.next_batch("agent-a", 1000.0)
    for i, state in enumerate(states):
        task_id = "t%d" % i
        if state == "claimed":
            continue
        job.record("agent-a", task_id, "answered", 1001.0)
        if state in ("accepted", "joined"):
            job.record("agent-a", task_id, "accepted", 1002.0)
        if state == "joined":
            job.record("agent-a", task_id, "joined", 1003.0)
    return job


class AnsweredCarryTest(unittest.TestCase):
    def test_carry_keeps_answered_accepted_joined_resets_claimed(self):
        job = job_with(["claimed", "answered", "accepted", "joined"])
        result = job.carry_to_generation("main")
        self.assertEqual(result["reset_task_ids"], ["t0"])
        self.assertEqual(result["kept_answered_task_ids"],
                         ["t1", "t2", "t3"])
        self.assertEqual(job.tasks["t0"]["state"], "pending")
        self.assertEqual(job.tasks["t0"]["reason"],
                         "generation_carry_resume")
        for task_id, state in (("t1", "answered"), ("t2", "accepted"),
                               ("t3", "joined")):
            self.assertEqual(job.tasks[task_id]["state"], state)
            self.assertIn("answered",
                          job.tasks[task_id]["milestones"])
        # Kept tasks are not served again for re-query.
        batch = job.next_batch("agent-a", 1100.0)
        self.assertEqual([t["task_id"] for t in batch["tasks"]], ["t0"])

    def test_takeover_keeps_answered_resets_claimed(self):
        job = job_with(["claimed", "answered"])
        claim = job.claim("agent-b", 5000.0)
        self.assertTrue(claim["resumed"])
        self.assertEqual(job.tasks["t0"]["state"], "pending")
        self.assertEqual(job.tasks["t0"]["reason"],
                         "owner_takeover_resume")
        self.assertEqual(job.tasks["t1"]["state"], "answered")

    def test_caller_early_answered_main_consumed_no_evidence(self):
        run_dir = tempfile.mkdtemp(prefix="lane4651-")
        early = run_caller(run_dir, "2026-12-28", "early", pack(),
                           "agent-one", {"xg A": "1.40"}, now=1000.0)
        self.assertEqual(early["census"]["by_state"]["answered"], 1)
        with open(os.path.join(run_dir, "aimode_owner_job.json")) as fh:
            ids = [t["task_id"] for t in json.load(fh)["tasks"]]
        # Main generation, different agent, no evidence re-supplied:
        # the verbatim answer already persisted, so the consumed
        # record closes the task and the gate opens.
        # Lane 4688 single head: consumed carries accepted and
        # joined proof, a bare consumed record refuses by name.
        main = run_caller(run_dir, "2026-12-28", "main", pack(),
                          "agent-two", {}, consumed_ids=ids,
                          accepted_ids=ids, joined_ids=ids,
                          now=2000.0)
        self.assertEqual(main["carried_from_generation"], "early")
        self.assertEqual(main["exit_code"], 0)
        self.assertEqual(main["census"]["by_state"]["consumed"], 1)
        self.assertEqual(main["census"]["funnel"]["answered"], 1)
        with open(os.path.join(run_dir,
                               "aimode_owner_answers.json")) as fh:
            self.assertEqual(json.load(fh), {"xg A": "1.40"})


if __name__ == "__main__":
    unittest.main()
