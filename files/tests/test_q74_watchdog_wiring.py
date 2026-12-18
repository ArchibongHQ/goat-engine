"""Q74 watchdog wiring (line 224), 18 Dec 2026.

Semantic board check by 06:30 WAT writes a timestamped record in
watchdog_alerts/ on OK and alert alike. Synthetic fixtures only.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pipeline_watchdog as wd

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 19, 6, 25, tzinfo=WAT)


def write(run, name, doc):
    with open(os.path.join(run, name), "w") as f:
        json.dump(doc, f)


def healthy(run):
    write(run, "codes.json", {
        "date": "2026-12-19",
        "generated_at_utc": "2026-12-19T04:30:00+00:00",
        "codes": {"Steady 2": "ABC123", "Steady 5": "DEF456",
                  "Bold 10": "GHI789"},
        "slips": []})
    write(run, "checklist.json", {
        "final_gate": {"blocked": False},
        "board_fingerprint": {"verdicts": {"sha256": "abc"}}})
    write(run, "bundle_ledger.jsonl", None) if False else None
    with open(os.path.join(run, "bundle_ledger.jsonl"), "w") as f:
        f.write(json.dumps({"kind": "bundle_commitment",
                            "date": "2026-12-19",
                            "bundle_hash": "abc"}) + "\n")


class SemanticWatchdogTest(unittest.TestCase):
    def test_healthy_board_ok_record_no_alert(self):
        with tempfile.TemporaryDirectory() as run:
            healthy(run)
            sent = []
            record, path = wd.semantic_check(
                run, "2026-12-19", NOW,
                alert_sender=lambda text: sent.append(text) or "1")
            self.assertEqual(record["status"], "ok")
            self.assertEqual(sent, [])
            self.assertTrue(os.path.exists(path))
            self.assertIn("watchdog_alerts", path)
            self.assertEqual(record["deadline_wat"],
                             "2026-12-19 06:30 WAT")
            self.assertTrue(record["semantic_checks"])
            self.assertIn("RUNBOOKS.md", record["runbook_route"])

    def test_withheld_board_alerts_with_message_id(self):
        with tempfile.TemporaryDirectory() as run:
            healthy(run)
            write(run, "withheld_2026-12-19.json",
                  {"status": "withheld"})
            record, _path = wd.semantic_check(
                run, "2026-12-19", NOW,
                alert_sender=lambda text: "4242")
            self.assertEqual(record["status"], "alert")
            self.assertEqual(record["board_identity"], "withheld")
            self.assertEqual(record["alert_sent"]["message_id"],
                             "4242")

    def test_missing_board_alerts_never_ok(self):
        with tempfile.TemporaryDirectory() as run:
            record, _path = wd.semantic_check(
                run, "2026-12-19", NOW,
                alert_sender=lambda text: "7")
            self.assertEqual(record["status"], "alert")
            self.assertEqual(record["board_identity"], "missing")

    def test_alert_send_failure_recorded_status_stays_alert(self):
        with tempfile.TemporaryDirectory() as run:
            def boom(text):
                raise RuntimeError("telegram down")
            record, path = wd.semantic_check(
                run, "2026-12-19", NOW, alert_sender=boom)
            self.assertEqual(record["status"], "alert")
            self.assertIn("telegram down",
                          record["alert_send_failed"]["error"])
            self.assertTrue(os.path.exists(path))

    def test_late_check_recorded_late_never_backdated(self):
        with tempfile.TemporaryDirectory() as run:
            healthy(run)
            late = datetime(2026, 12, 19, 7, 5, tzinfo=WAT)
            record, _path = wd.semantic_check(
                run, "2026-12-19", late,
                alert_sender=lambda text: "1")
            self.assertTrue(record["late"])
            self.assertIn("07:05", record["checked_at_wat"])


if __name__ == "__main__":
    unittest.main()
