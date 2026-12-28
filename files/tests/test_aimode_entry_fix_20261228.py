"""Lane 4799: AI Mode entry fix, lane 4790 review blockers.

Hostile owner shapes fail closed by name with a gate wait in the
summary, never raise out of the stage, and never open the gate.
The main cron backfill command names the owner agent, evidence
and generation so the production entry is actually driven.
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


class HostileEntryTest(unittest.TestCase):
    def run_stage(self, tmp, **kw):
        return gam.run_backfill_stage(
            [event()], DATE, tmp, owner_agent="agent-one",
            owner_generation="main", now=NOW, **kw)

    def test_non_dict_evidence_waits_named(self):
        for bad in (["x"], 5, "text"):
            with tempfile.TemporaryDirectory() as tmp:
                out = self.run_stage(tmp, owner_evidence=bad)
                owner = out["summary"]["acquisition_owner"]
                self.assertFalse(owner["claimed"])
                self.assertEqual(owner["gate"]["state"], "wait")
                self.assertEqual(owner["gate"]["reason"],
                                 "owner_evidence_not_object")
                self.assertIn("owner_evidence_not_object",
                              owner["refusal"])

    def test_non_text_evidence_value_waits_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.run_stage(tmp, owner_evidence={"q": 5})
            owner = out["summary"]["acquisition_owner"]
            self.assertFalse(owner["claimed"])
            self.assertEqual(owner["gate"]["reason"],
                             "owner_evidence_not_object")

    def test_corrupt_answers_file_waits_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(
                    tmp, "aimode_owner_answers.json"), "w") as fh:
                fh.write("{bad")
            out = self.run_stage(tmp, owner_evidence={})
            owner = out["summary"]["acquisition_owner"]
            self.assertFalse(owner["claimed"])
            self.assertEqual(owner["gate"]["state"], "wait")
            self.assertEqual(owner["gate"]["reason"],
                             "owner_answers_unreadable")

    def test_non_dict_answers_file_waits_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(
                    tmp, "aimode_owner_answers.json"), "w") as fh:
                fh.write("[1, 2]")
            out = self.run_stage(tmp, owner_evidence={})
            owner = out["summary"]["acquisition_owner"]
            self.assertEqual(owner["gate"]["reason"],
                             "owner_answers_unreadable")

    def test_inconsistent_matched_record_waits_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = gam.build_cloud_query_pack([event()], DATE, tmp)
            state = gam._owner_entry(
                [event()], DATE, tmp, pack, "agent-one", {},
                "main", NOW)
            task = state["tasks"][0]
            record = {"field": task["field"],
                      "eventId": task["event_id"],
                      "side": task.get("side"), "accepted": 1,
                      "joined_bucket": 1, "consumed": 1,
                      "still_missing": 1}
            out = gam._owner_reconcile(
                state, DATE, tmp, "agent-one", {}, "main", NOW,
                [record])
            self.assertEqual(out["gate"]["state"], "wait")
            self.assertEqual(out["gate"]["reason"],
                             "inconsistent_apply_record")
            self.assertIn("still_missing", out["refusal"])
            self.assertEqual(out["derived"],
                             {"accepted": 0, "joined": 0,
                              "consumed": 0})


class CronEntryNamingTest(unittest.TestCase):
    def test_main_cron_backfill_names_owner(self):
        path = (ROOT / "crons" / "daily" /
                "daily-oracle-pipeline__daily@01:00:00.md")
        text = path.read_text(encoding="utf-8")
        backfill = [line for line in text.splitlines()
                    if line.startswith("AI MODE BACKFILL STEP")]
        self.assertEqual(len(backfill), 1)
        line = backfill[0]
        self.assertIn("--owner-agent <agent identity>", line)
        self.assertIn(
            "--owner-evidence <run folder>/aimode_owner_evidence.json",
            line)
        self.assertIn("--owner-generation <generation>", line)
        owner = [line for line in text.splitlines()
                 if line.startswith("AI MODE OWNER STEP")]
        self.assertEqual(len(owner), 1)
        self.assertIn("same agent identity and generation", owner[0])


if __name__ == "__main__":
    unittest.main()
