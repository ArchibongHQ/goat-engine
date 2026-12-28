"""Lane 4679: provenance gate, lane 4671 round 4 blockers.

An empty pack opened the analysis gate with no producer provenance,
and a bare supplied consumed record opened it with accepted, joined
and affected all zero. Empty is ready only when the pack producer
stamp proves it, and consumed needs accepted plus joined proof.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_owner_caller import run_caller  # noqa: E402


def empty_pack(stamp=None):
    pack = {"tiers": [{"tier": "xg_all_fixtures", "entries": []}]}
    if stamp is not None:
        pack["producer"] = stamp
    return pack


def proven_stamp():
    return {"board_date": "2026-12-28", "generation": "main",
            "fixture_count": 82, "total_queries": 0,
            "task_count": 0, "proven_empty": True}


def one_pack():
    return {"tiers": [{"tier": "xg_all_fixtures", "entries": [
        {"rank": 1, "eventId": "e1", "query": "xg A",
         "side": "home", "field": "xg"}]}]}


class ProvenanceGateTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lane4679-")

    def test_empty_pack_without_provenance_refuses(self):
        with self.assertRaisesRegex(ValueError, "provenance"):
            run_caller(self.dir, "2026-12-28", "main", empty_pack(),
                       "agent-one", {}, now=1000.0)
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "aimode_owner_job.json")))

    def test_empty_pack_unproven_stamp_refuses(self):
        stamp = dict(proven_stamp(), proven_empty=False)
        with self.assertRaisesRegex(ValueError, "provenance"):
            run_caller(self.dir, "2026-12-28", "main",
                       empty_pack(stamp), "agent-one", {},
                       now=1000.0)

    def test_empty_pack_wrong_generation_stamp_refuses(self):
        stamp = dict(proven_stamp(), generation="early")
        with self.assertRaisesRegex(ValueError, "provenance"):
            run_caller(self.dir, "2026-12-28", "main",
                       empty_pack(stamp), "agent-one", {},
                       now=1000.0)

    def test_proven_empty_pack_opens_gate(self):
        result = run_caller(self.dir, "2026-12-28", "main",
                            empty_pack(proven_stamp()),
                            "agent-one", {}, now=1000.0)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["census"]["total"], 0)

    def test_bare_consumed_record_refuses_gate_stays_waiting(self):
        run_caller(self.dir, "2026-12-28", "main", one_pack(),
                   "agent-one", {"xg A": "1.40"}, now=1000.0)
        with open(os.path.join(self.dir,
                               "aimode_owner_job.json")) as fh:
            ids = [t["task_id"] for t in json.load(fh)["tasks"]]
        with self.assertRaisesRegex(ValueError, "accepted.*joined"):
            run_caller(self.dir, "2026-12-28", "main", one_pack(),
                       "agent-one", {}, consumed_ids=ids,
                       now=1010.0)
        with open(os.path.join(self.dir,
                               "aimode_owner_job.json")) as fh:
            states = [t["state"] for t in json.load(fh)["tasks"]]
        self.assertEqual(states, ["answered"])

    def test_consumed_with_accepted_joined_proof_opens(self):
        run_caller(self.dir, "2026-12-28", "main", one_pack(),
                   "agent-one", {"xg A": "1.40"}, now=1000.0)
        with open(os.path.join(self.dir,
                               "aimode_owner_job.json")) as fh:
            ids = [t["task_id"] for t in json.load(fh)["tasks"]]
        result = run_caller(self.dir, "2026-12-28", "main",
                            one_pack(), "agent-one", {},
                            consumed_ids=ids, accepted_ids=ids,
                            joined_ids=ids, now=1010.0)
        self.assertEqual(result["exit_code"], 0)
        funnel = result["census"]["xg"]["funnel"]
        self.assertEqual(
            (funnel["accepted"], funnel["joined"],
             funnel["consumed"]), (1, 1, 1))


if __name__ == "__main__":
    unittest.main()
