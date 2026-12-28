"""Lane 4847: AI Mode entry fix3, lane 4843 review blockers.

Early cron drives the backfill entry as sole owner claim after
the producers. Main cron paragraph order matches producers
first. No fixtures wait carries exit code and census. Census
counts duplicate or idless tasks consistently.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import google_ai_mode as gam  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CALLER_CLAIM = ("aimode_owner_caller.py --run-dir <run folder> "
                "--date <board date>")


def cron_text(name):
    return (ROOT / "crons" / "daily" / name).read_text(
        encoding="utf-8")


class EarlyCronEntryTest(unittest.TestCase):
    def test_early_producers_then_backfill_sole_claim(self):
        text = cron_text(
            "daily-oracle-early-pass__daily@22:00:00.md")
        self.assertIn("--mode backfill", text)
        self.assertIn("--owner-agent <agent identity>", text)
        self.assertIn("--owner-evidence", text)
        self.assertIn("--owner-generation <generation>", text)
        self.assertIn("sole owner claim", text)
        self.assertNotIn(CALLER_CLAIM, text)
        self.assertLess(text.index("aimode_pack_producer.py"),
                        text.index("--mode backfill"))
        self.assertLess(text.index("aimode_evidence_producer.py"),
                        text.index("--mode backfill"))
        self.assertLess(text.index("aimode_consumed_producer.py"),
                        text.index("--mode backfill"))
        self.assertLess(text.index("--mode backfill"),
                        text.index("--gate-only"))


class MainCronOrderTest(unittest.TestCase):
    def test_main_owner_paragraph_before_backfill(self):
        text = cron_text(
            "daily-oracle-pipeline__daily@01:00:00.md")
        self.assertLess(text.index("AI MODE OWNER STEP"),
                        text.index("AI MODE BACKFILL STEP"))
        self.assertLess(text.index("aimode_pack_producer.py"),
                        text.index("--mode backfill"))
        self.assertLess(text.index("aimode_evidence_producer.py"),
                        text.index("--mode backfill"))
        self.assertLess(text.index("aimode_consumed_producer.py"),
                        text.index("--mode backfill"))
        self.assertLess(text.index("--mode backfill"),
                        text.index("--gate-only"))
        self.assertIn("sole owner claim", text)
        self.assertNotIn(CALLER_CLAIM, text)
        self.assertNotIn("backfill stage above", text)


class NoFixturesWaitTest(unittest.TestCase):
    def test_no_fixtures_wait_exit_and_census(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = gam._owner_entry([], "2026-12-28", tmp,
                                   {"tiers": []}, "agent", {},
                                   "main", 0)
            self.assertEqual(out["gate"]["state"], "wait")
            self.assertEqual(out["gate"]["reason"],
                             "no_fixtures_seen")
            self.assertEqual(out["exit_code"], 2)
            self.assertEqual(out["census"]["total"], 0)
            self.assertEqual(
                out["census"]["by_state"]["pending"], 0)
            self.assertIn("no_fixtures_seen", out["refusal"])


class CensusConsistencyTest(unittest.TestCase):
    def test_duplicate_idless_tasks_count_once(self):
        tasks = [{"task_id": "t1", "field": "xg"},
                 {"field": "xg"}, "junk",
                 {"task_id": "t1", "field": "xg"}]
        out = gam._owner_wait("a", {}, tasks, "r", "ref")
        self.assertEqual(out["gate"]["pending_task_ids"], ["t1"])
        census = out["census"]
        self.assertEqual(census["total"], 3)
        self.assertEqual(census["by_state"]["pending"], 3)
        self.assertEqual(
            census["by_field"]["xg"]["total"],
            census["total"])


if __name__ == "__main__":
    unittest.main()
