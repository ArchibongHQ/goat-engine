"""Lane 4597: deterministic owner caller, lane 4591 critical 2.

Cron prose is not a caller. These tests drive the command line
caller end to end on a real pack dict: create or resume the saved
job in the run folder, claim the lease, ingest evidence verbatim,
record consumption only from the apply path record, persist
atomically, and enforce the analysis gate by exit code.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_owner_caller import gate_only, main, run_caller  # noqa: E402


def pack():
    return {
        "date": "2026-12-28", "egress": "cloud", "generatedAt": "x",
        "execution": {}, "excluded_fixtures": [],
        "tiers": [
            {"tier": "xg_all_fixtures", "queries": 1, "entries": [
                {"rank": 1, "tier": "xg_all_fixtures", "eventId": "e1",
                 "home": "A", "away": "B", "league": "L",
                 "query": "xg A", "cache_path": "c", "validation": {},
                 "side": "home", "team": "A", "field": "xg"}]},
            {"tier": "rate_fields", "queries": 1, "entries": [
                {"rank": 2, "tier": "rate_fields", "eventId": "e1",
                 "home": "A", "away": "B", "league": "L",
                 "query": "corners A", "cache_path": "c",
                 "validation": {}, "side": "home", "team": "A",
                 "field": "corners_rate"}]},
        ],
    }


class CallerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lane4597-")

    def job_record(self):
        with open(os.path.join(self.dir, "aimode_owner_job.json")) as fh:
            return json.load(fh)

    def test_evidence_answered_gate_waits_then_consumed_opens(self):
        result = run_caller(self.dir, "2026-12-28", "main", pack(),
                            "agent-one",
                            {"xg A": "1.40", "corners A": "5.1"},
                            now=1000.0)
        self.assertEqual(result["exit_code"], 2)
        self.assertFalse(result["gate"]["state"] == "ready")
        self.assertEqual(result["census"]["by_state"]["answered"], 2)
        self.assertEqual(result["census"]["xg"]["answered"], 1)
        with open(os.path.join(self.dir,
                               "aimode_owner_answers.json")) as fh:
            self.assertEqual(json.load(fh),
                             {"xg A": "1.40", "corners A": "5.1"})
        ids = [t["task_id"] for t in self.job_record()["tasks"]]
        # Lane 4679 test change reason: a bare consumed record no
        # longer opens the gate, accepted and joined proof rides
        # with it, as the validator and apply path records do.
        result = run_caller(self.dir, "2026-12-28", "main", pack(),
                            "agent-one", {}, consumed_ids=ids,
                            accepted_ids=ids, joined_ids=ids,
                            now=1010.0)
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["gate"]["state"] == "ready")
        self.assertEqual(result["census"]["by_state"]["consumed"], 2)

    def test_missing_evidence_pending_named_and_unknown_refused(self):
        result = run_caller(self.dir, "2026-12-28", "main", pack(),
                            "agent-one",
                            {"xg A": "1.40", "nobody asked": "x"},
                            now=1000.0)
        self.assertEqual(result["exit_code"], 2)
        self.assertEqual(result["refused_unknown_queries"],
                         ["nobody asked"])
        # Answered is not terminal, so both tasks wait at the gate
        # while only the missing-evidence task is pending by state.
        self.assertEqual(len(result["gate"]["pending_task_ids"]), 2)
        self.assertEqual(result["census"]["by_state"]["pending"], 1)
        self.assertEqual(result["census"]["by_state"]["answered"], 1)
        with open(os.path.join(self.dir,
                               "aimode_owner_answers.json")) as fh:
            self.assertNotIn("nobody asked", json.load(fh))

    def test_live_lease_refused_record_untouched_then_takeover(self):
        run_caller(self.dir, "2026-12-28", "main", pack(),
                   "agent-one", {}, now=1000.0)
        before = open(os.path.join(
            self.dir, "aimode_owner_job.json"), "rb").read()
        result = run_caller(self.dir, "2026-12-28", "main", pack(),
                            "agent-two", {"xg A": "1.40"}, now=1100.0)
        self.assertEqual(result["exit_code"], 3)
        self.assertEqual(result["owner"], "agent-one")
        after = open(os.path.join(
            self.dir, "aimode_owner_job.json"), "rb").read()
        self.assertEqual(before, after)
        result = run_caller(self.dir, "2026-12-28", "main", pack(),
                            "agent-two", {"xg A": "1.40",
                                          "corners A": "5.1"},
                            now=2000.0)
        self.assertTrue(result["resumed"])
        self.assertEqual(result["census"]["by_state"]["answered"], 2)

    def test_consumed_unknown_or_pending_raises_nothing_marked(self):
        run_caller(self.dir, "2026-12-28", "main", pack(),
                   "agent-one", {"xg A": "1.40"}, now=1000.0)
        with self.assertRaises(ValueError):
            run_caller(self.dir, "2026-12-28", "main", pack(),
                       "agent-one", {}, consumed_ids=["nope"],
                       now=1010.0)
        pending = [t["task_id"] for t in self.job_record()["tasks"]
                   if t["state"] == "pending"]
        with self.assertRaises(ValueError):
            run_caller(self.dir, "2026-12-28", "main", pack(),
                       "agent-one", {}, consumed_ids=pending,
                       now=1020.0)
        states = {t["task_id"]: t["state"]
                  for t in self.job_record()["tasks"]}
        self.assertNotIn("consumed", states.values())

    def test_resume_pack_mismatch_and_gate_only(self):
        run_caller(self.dir, "2026-12-28", "main", pack(),
                   "agent-one", {}, now=1000.0)
        other = pack()
        other["tiers"][0]["entries"][0]["eventId"] = "e9"
        # Lane 4620 test change reason: a changed pack is fixture
        # expansion plus retention, not a mismatch. The new e9 task
        # enters pending, retained e1 tasks still gate, and only a
        # date, generation or identity mismatch raises.
        result = run_caller(self.dir, "2026-12-28", "main", other,
                            "agent-one", {}, now=1010.0)
        self.assertEqual(result["exit_code"], 2)
        self.assertEqual(result["census"]["total"], 3)
        self.assertEqual(len(result["gate"]["pending_task_ids"]), 3)
        with self.assertRaises(ValueError):
            run_caller(self.dir, "2026-12-29", "main", pack(),
                       "agent-one", {}, now=1010.0)
        result = gate_only(self.dir, now=1020.0)
        self.assertEqual(result["exit_code"], 2)
        self.assertEqual(len(result["gate"]["pending_task_ids"]), 3)

    def test_main_cli_exit_codes(self):
        pack_path = os.path.join(self.dir, "pack.json")
        evidence_path = os.path.join(self.dir, "evidence.json")
        with open(pack_path, "w") as fh:
            json.dump(pack(), fh)
        with open(evidence_path, "w") as fh:
            json.dump({"xg A": "1.40", "corners A": "5.1"}, fh)
        code = main(["--run-dir", self.dir, "--date", "2026-12-28",
                     "--generation", "main", "--pack", pack_path,
                     "--agent", "agent-one", "--evidence",
                     evidence_path, "--now", "1000"])
        self.assertEqual(code, 2)
        code = main(["--run-dir", self.dir, "--gate-only",
                     "--now", "1010"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
