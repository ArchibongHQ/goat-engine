"""Lane 4620: caller expansion, excluded resume, retry truth.

Lane 4615 fresh review blockers 1 to 3 on the lane 4609 head:
the deterministic caller raised on fixture expansion, raised on
resume after an excluded fixture was saved, and three runs with
no evidence terminalised a task unavailable_named by retry cap,
opening the analysis gate with zero consumed. Absent evidence is
not a shard attempt and must never close a task.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_owner_caller import run_caller  # noqa: E402


def entry(event_id, query, field="xg"):
    return {"eventId": event_id, "query": query, "side": "home",
            "field": field}


def pack(entries, excluded=None):
    return {"date": "2026-12-28", "excluded_fixtures": excluded or [],
            "tiers": [{"tier": "xg_all_fixtures",
                       "queries": len(entries), "entries": entries}]}


class CallerExpansionRetryTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lane4620-")

    def record(self):
        with open(os.path.join(self.dir, "aimode_owner_job.json")) as fh:
            return json.load(fh)

    def test_expansion_merges_new_fixture_pending_keeps_consumed(self):
        first = pack([entry("e1", "xg A")])
        result = run_caller(self.dir, "2026-12-28", "main", first,
                            "agent-one", {"xg A": "1.40"}, now=1000.0)
        self.assertEqual(result["exit_code"], 2)
        ids = [t["task_id"] for t in self.record()["tasks"]]
        # Lane 4688 single head: consumed carries accepted and
        # joined proof, a bare consumed record refuses by name.
        result = run_caller(self.dir, "2026-12-28", "main", first,
                            "agent-one", {}, consumed_ids=ids,
                            accepted_ids=ids, joined_ids=ids,
                            now=1010.0)
        self.assertEqual(result["exit_code"], 0)
        grown = pack([entry("e1", "xg A"), entry("e2", "xg C")])
        result = run_caller(self.dir, "2026-12-28", "main", grown,
                            "agent-one", {}, now=1020.0)
        self.assertEqual(result["exit_code"], 2)
        states = {t["event_id"]: t["state"]
                  for t in self.record()["tasks"]}
        self.assertEqual(states, {"e1": "consumed", "e2": "pending"})
        self.assertEqual(len(result["gate"]["pending_task_ids"]), 1)

    def test_resume_after_excluded_fixture_saved(self):
        with_excluded = pack(
            [entry("e1", "xg A")],
            excluded=[{"eventId": "e9", "reason": "no_market"}])
        for now in (1000.0, 1010.0):
            result = run_caller(self.dir, "2026-12-28", "main",
                                with_excluded, "agent-one",
                                {"xg A": "1.40"}, now=now)
            self.assertEqual(result["exit_code"], 2)
        states = {t["event_id"]: (t["state"], t["reason"])
                  for t in self.record()["tasks"]}
        self.assertEqual(states["e9"],
                         ("unavailable_named", "no_market"))
        ids = [t["task_id"] for t in self.record()["tasks"]
               if t["event_id"] == "e1"]
        # Lane 4688 single head: consumed carries accepted and
        # joined proof, a bare consumed record refuses by name.
        result = run_caller(self.dir, "2026-12-28", "main",
                            with_excluded, "agent-one", {},
                            consumed_ids=ids, accepted_ids=ids,
                            joined_ids=ids, now=1020.0)
        self.assertEqual(result["exit_code"], 0)

    def test_no_evidence_runs_never_terminalise_or_open_gate(self):
        only = pack([entry("e1", "xg A")])
        for index in range(5):
            result = run_caller(self.dir, "2026-12-28", "main", only,
                                "agent-one", {},
                                now=1000.0 + 10 * index)
            self.assertEqual(result["exit_code"], 2)
            self.assertEqual(result["gate"]["state"], "wait")
        task = self.record()["tasks"][0]
        self.assertEqual(task["state"], "pending")
        self.assertEqual(task["reason"], "evidence_not_yet_gathered")
        self.assertEqual(result["census"]["by_state"]["consumed"], 0)
        self.assertEqual(
            result["census"]["by_state"]["unavailable_named"], 0)

    def test_identity_mismatch_on_saved_task_id_raises(self):
        first = pack([entry("e1", "xg A")])
        run_caller(self.dir, "2026-12-28", "main", first,
                   "agent-one", {"xg A": "1.40"}, now=1000.0)
        record = self.record()
        record["tasks"][0]["query"] = "tampered question"
        with open(os.path.join(self.dir, "aimode_owner_job.json"),
                  "w") as fh:
            json.dump(record, fh)
        with self.assertRaises(ValueError):
            run_caller(self.dir, "2026-12-28", "main", first,
                       "agent-one", {}, now=1010.0)


if __name__ == "__main__":
    unittest.main()
