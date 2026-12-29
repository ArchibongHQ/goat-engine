"""Lane 4822: AI Mode entry fix2, lane 4813 review blockers.

Gate wait names every pending task with exit code and census.
A FIFO answers file refuses by name, never hangs. The cron
owner step runs producers before the backfill entry and the
stage entry is the sole owner claim.
"""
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
ROOT = Path(__file__).resolve().parents[2]


def event():
    return {"eventId": "sr:match:1", "home": "Alpha FC",
            "away": "Beta FC", "league": "Test League",
            "kickoff_wat": DATE + "T20:00:00+01:00",
            "marketCount_listing": 100, "stats": {}}


class GateWaitTruthTest(unittest.TestCase):
    def test_wait_names_pending_exit_and_census(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = gam.run_backfill_stage(
                [event()], DATE, tmp, owner_agent="agent-one",
                owner_generation="main", now=NOW,
                owner_evidence=["x"])
            owner = out["summary"]["acquisition_owner"]
            self.assertEqual(owner["gate"]["state"], "wait")
            pending = owner["gate"]["pending_task_ids"]
            self.assertTrue(pending)
            self.assertEqual(owner["exit_code"], 2)
            census = owner["census"]
            self.assertEqual(census["total"], len(pending))
            self.assertEqual(census["by_state"]["pending"],
                             len(pending))
            self.assertTrue(census["by_field"])


class AnswersFileGuardTest(unittest.TestCase):
    def test_fifo_answers_refuses_named_no_hang(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.mkfifo(os.path.join(
                tmp, "aimode_owner_answers.json"))
            out = gam.run_backfill_stage(
                [event()], DATE, tmp, owner_agent="agent-one",
                owner_generation="main", now=NOW,
                owner_evidence={})
            owner = out["summary"]["acquisition_owner"]
            self.assertEqual(owner["gate"]["state"], "wait")
            self.assertEqual(owner["gate"]["reason"],
                             "owner_answers_unreadable")
            self.assertIn("not a regular file", owner["refusal"])

    def test_directory_answers_refuses_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(
                tmp, "aimode_owner_answers.json"))
            out = gam.run_backfill_stage(
                [event()], DATE, tmp, owner_agent="agent-one",
                owner_generation="main", now=NOW,
                owner_evidence={})
            owner = out["summary"]["acquisition_owner"]
            self.assertEqual(owner["gate"]["reason"],
                             "owner_answers_unreadable")


class CronOrderTest(unittest.TestCase):
    def test_producers_before_backfill_sole_claim(self):
        path = (ROOT / "crons" / "daily" /
                "daily-oracle-pipeline__daily@01:00:00.md")
        text = path.read_text(encoding="utf-8")
        owner = [line for line in text.splitlines()
                 if "ENRICHMENT OWNER SEQUENCE" in line]
        self.assertGreaterEqual(len(owner), 1)
        line = owner[0]
        self.assertIn("before batch split and analysis", line)
        self.assertIn("one claim path only", line)
        self.assertNotIn("--gate-only", line)
        self.assertLess(text.index("ENRICHMENT OWNER SEQUENCE"),
                        text.index("--gate-only"))
        self.assertNotIn(
            "aimode_owner_caller.py --run-dir <run folder> "
            "--date <board date>", line)


if __name__ == "__main__":
    unittest.main()
