"""Lane 4770: PR 1148 entry wiring extracted onto Muse owner.

The backfill stage is the production entry. With an owner agent
named, the stage itself claims the saved job, ingests shard
evidence verbatim, feeds answers to collectors, derives the
funnel from consumption records after apply, and reports census
and gate in the summary. Answered is never consumed on trust.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-28"
NOW = datetime(2026, 12, 28, 6, 0, tzinfo=timezone.utc)


def event():
    return {"eventId": "sr:match:1", "home": "Alpha FC",
            "away": "Beta FC", "league": "Test League",
            "kickoff_wat": DATE + "T20:00:00+01:00",
            "marketCount_listing": 100, "stats": {}}


class EntryTest(unittest.TestCase):
    def test_owner_entry_claims_and_gate_waits_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = gam.run_backfill_stage(
                [event()], DATE, tmp, owner_agent="agent-one",
                owner_evidence={}, owner_generation="main",
                now=NOW)
            owner = out["summary"]["acquisition_owner"]
            self.assertTrue(owner["claimed"])
            self.assertEqual(owner["owner"], "agent-one")
            self.assertEqual(owner["gate"]["state"], "wait")
            self.assertTrue(owner["gate"]["pending_task_ids"])
            self.assertTrue(os.path.exists(
                os.path.join(tmp, "aimode_owner_job.json")))
            with open(os.path.join(
                    tmp, "aimode_owner_answers.json")) as fh:
                self.assertEqual(json.load(fh), {})

    def test_evidence_answered_never_consumed_unknown_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = gam.build_cloud_query_pack([event()], DATE, tmp)
            query = pack["tiers"][0]["entries"][0]["query"]
            out = gam.run_backfill_stage(
                [event()], DATE, tmp, owner_agent="agent-one",
                owner_evidence={query: "verbatim answer",
                                "nobody asked": "x"},
                owner_generation="main", now=NOW)
            owner = out["summary"]["acquisition_owner"]
            self.assertEqual(owner["refused_unknown_queries"],
                             ["nobody asked"])
            self.assertGreaterEqual(
                owner["census"]["by_state"]["answered"], 1)
            self.assertEqual(
                owner["census"]["by_state"].get("consumed", 0), 0)
            self.assertEqual(owner["gate"]["state"], "wait")

    def test_no_owner_behaviour_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = gam.run_backfill_stage([event()], DATE, tmp,
                                         now=NOW)
            self.assertNotIn("acquisition_owner", out["summary"])
            self.assertFalse(os.path.exists(
                os.path.join(tmp, "aimode_owner_job.json")))


if __name__ == "__main__":
    unittest.main()
