"""Lane 4630: early generation carries into main generation.

Pending early tasks must reach the main pass in the same saved job,
never redone, never lost, funnel truth intact. Another board date
still refuses by name.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_acquisition_owner import AcquisitionJob
from aimode_owner_caller import run_caller
from aimode_owner_pipeline import load_job, save_job


def pack(extra=False):
    entries = [{"eventId": "e1", "query": "xg A", "side": "home",
                "field": "xg"}]
    if extra:
        entries.append({"eventId": "e2", "query": "xg C",
                        "side": "home", "field": "xg"})
    return {"tiers": [{"tier": "xg_all_fixtures", "entries": entries}],
            "excluded_fixtures": []}


class GenerationCarryTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lane4630-")

    def record(self):
        with open(os.path.join(self.dir, "aimode_owner_job.json")) as fh:
            return json.load(fh)

    def test_early_pending_carries_into_main_same_job(self):
        early = run_caller(self.dir, "2026-12-28", "early", pack(),
                           "agent-one", {}, now=1000.0)
        self.assertEqual(early["exit_code"], 2)
        main = run_caller(self.dir, "2026-12-28", "main",
                          pack(extra=True), "agent-one",
                          {"xg C": "1.10"}, now=1010.0)
        self.assertEqual(main["exit_code"], 2)
        self.assertEqual(main["carried_from_generation"], "early")
        census = main["census"]
        self.assertEqual(census["generation_id"], "main")
        self.assertEqual(census["generation_history"], ["early"])
        self.assertEqual(census["total"], 2)
        # Early xg task still pending and gating, main task answered.
        self.assertEqual(census["by_state"]["pending"], 1)
        self.assertEqual(census["by_state"]["answered"], 1)
        self.assertEqual(len(main["gate"]["pending_task_ids"]), 2)
        saved = self.record()
        self.assertEqual(saved["generation_id"], "main")
        self.assertEqual(saved["generation_history"], ["early"])

    def test_consumed_and_funnel_survive_carry_not_redone(self):
        run_caller(self.dir, "2026-12-28", "early", pack(),
                   "agent-one", {"xg A": "1.40"}, now=1000.0)
        ids = [t["task_id"] for t in self.record()["tasks"]]
        # Lane 4688 single head: consumed carries accepted and
        # joined proof, a bare consumed record refuses by name.
        run_caller(self.dir, "2026-12-28", "early", pack(),
                   "agent-one", {}, consumed_ids=ids,
                   accepted_ids=ids, joined_ids=ids, now=1005.0)
        main = run_caller(self.dir, "2026-12-28", "main", pack(),
                          "agent-two", {}, now=2000.0)
        self.assertEqual(main["exit_code"], 0)
        self.assertEqual(main["census"]["by_state"]["consumed"], 1)
        self.assertEqual(main["census"]["funnel"]["consumed"], 1)
        self.assertEqual(main["answers"], {})

    def test_other_board_date_still_refuses(self):
        run_caller(self.dir, "2026-12-28", "early", pack(),
                   "agent-one", {}, now=1000.0)
        with self.assertRaises(ValueError):
            run_caller(self.dir, "2026-12-29", "main", pack(),
                       "agent-one", {}, now=1010.0)

    def test_owner_carry_resets_in_flight_keeps_terminal(self):
        job = AcquisitionJob("2026-12-28", "early", [
            {"task_id": "t1", "event_id": "e1", "field": "xg",
             "side": "home", "query": "xg?"},
            {"task_id": "t2", "event_id": "e1", "field": "referee",
             "side": None, "query": "ref?"},
        ], batch_size=10, pace_seconds=0)
        job.claim("agent-a", 1000.0)
        job.next_batch("agent-a", 1000.0)
        job.record("agent-a", "t1", "answered", 1001.0)
        job.record("agent-a", "t1", "consumed", 1002.0)
        result = job.carry_to_generation("main")
        self.assertEqual(result["carried_from_generation"], "early")
        self.assertEqual(result["reset_task_ids"], ["t2"])
        self.assertEqual(job.tasks["t1"]["state"], "consumed")
        self.assertEqual(job.tasks["t2"]["state"], "pending")
        self.assertEqual(job.tasks["t2"]["reason"],
                         "generation_carry_resume")
        # Same generation again is a no-op, history not duplicated.
        again = job.carry_to_generation("main")
        self.assertEqual(again["reset_task_ids"], [])
        self.assertEqual(job.generation_history, ["early"])
        with self.assertRaises(ValueError):
            job.carry_to_generation("")
        # History round trips through save and load.
        loaded = load_job(save_job(job))
        self.assertEqual(loaded.generation_id, "main")
        self.assertEqual(loaded.generation_history, ["early"])
        self.assertEqual(loaded.census()["carried_from_generation"],
                         "early")


if __name__ == "__main__":
    unittest.main()
