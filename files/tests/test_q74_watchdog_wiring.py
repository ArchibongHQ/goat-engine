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


class SemanticSummaryArtifactTest(unittest.TestCase):
    def _ledger(self, run):
        path = os.path.join(run, "delivery_ledger.json")
        write(run, "delivery_ledger.json", {"entries": {
            "k1": {"run_date": "2026-12-19", "status": "SENT",
                   "chat_id": "secret-chat", "message_id": "111"},
            "k2": {"run_date": "2026-12-19", "status": "SENT",
                   "chat_id": "secret-chat", "message_id": "112"},
            "k3": {"run_date": "2026-12-18", "status": "FAILED_TERMINAL",
                   "chat_id": "secret-chat", "message_id": "113"}}})
        return path

    def test_summary_every_run_no_alert_artifact_when_ok(self):
        with tempfile.TemporaryDirectory() as run:
            healthy(run)
            record, _path = wd.semantic_check(
                run, "2026-12-19", NOW,
                alert_sender=lambda text: "1",
                delivery_ledger_path=self._ledger(run),
                health_runner=lambda: (0, "pipeline_health: ok"))
            self.assertEqual(record["status"], "ok")
            self.assertTrue(os.path.exists(record["summary_path"]))
            self.assertIn("summary_2026-12-19", record["summary_path"])
            self.assertIsNone(record["alert_path"])
            alerts = os.listdir(os.path.join(run, "watchdog_alerts"))
            self.assertFalse([a for a in alerts
                              if a.startswith("alert_")], alerts)
            state = record["semantic_state"]
            self.assertEqual(state["board"], "shipped")
            self.assertEqual(state["ledger"]["entries_today"], 2)
            self.assertEqual(state["ledger"]["by_status"], {"SENT": 2})
            self.assertEqual(state["health"]["result"], "pass")
            with open(record["summary_path"]) as f:
                body = f.read()
            self.assertNotIn("secret-chat", body)
            self.assertNotIn("111", body)

    def test_health_failure_reason_and_alert_artifact(self):
        with tempfile.TemporaryDirectory() as run:
            healthy(run)
            sent = []
            record, _path = wd.semantic_check(
                run, "2026-12-19", NOW,
                alert_sender=lambda text: sent.append(text) or "9",
                delivery_ledger_path=self._ledger(run),
                health_runner=lambda: (2, "ALERT: delivery incomplete"))
            self.assertEqual(record["status"], "alert")
            self.assertTrue(os.path.exists(record["summary_path"]))
            self.assertTrue(os.path.exists(record["alert_path"]))
            self.assertIn("alert_2026-12-19", record["alert_path"])
            self.assertEqual(record["semantic_state"]["health"]["result"],
                             "fail")
            self.assertIn("delivery incomplete",
                          record["semantic_state"]["health"]["reason"])
            self.assertEqual(len(sent), 1)

    def test_withheld_state_named_in_summary(self):
        with tempfile.TemporaryDirectory() as run:
            healthy(run)
            write(run, "withheld_2026-12-19.json",
                  {"status": "withheld"})
            record, _path = wd.semantic_check(
                run, "2026-12-19", NOW,
                alert_sender=lambda text: "3",
                health_runner=lambda: (0, "ok"))
            self.assertEqual(record["semantic_state"]["board"],
                             "withheld")
            self.assertTrue(os.path.exists(record["alert_path"]))

    def test_rerun_same_day_does_not_resend_alert(self):
        with tempfile.TemporaryDirectory() as run:
            healthy(run)
            write(run, "withheld_2026-12-19.json",
                  {"status": "withheld"})
            sent = []
            first, _ = wd.semantic_check(
                run, "2026-12-19", NOW,
                alert_sender=lambda text: sent.append(text) or "55",
                health_runner=lambda: (0, "ok"))
            second, _ = wd.semantic_check(
                run, "2026-12-19",
                NOW + timedelta(minutes=10),
                alert_sender=lambda text: sent.append(text) or "56",
                health_runner=lambda: (0, "ok"))
            self.assertEqual(len(sent), 1)
            self.assertEqual(first["alert_sent"]["message_id"], "55")
            self.assertNotIn("alert_sent", second)
            self.assertEqual(
                second["alert_deduped"]["message_id"], "55")
            self.assertTrue(os.path.exists(second["summary_path"]))

    def test_rerun_after_send_failure_still_alerts(self):
        with tempfile.TemporaryDirectory() as run:
            healthy(run)
            write(run, "withheld_2026-12-19.json",
                  {"status": "withheld"})
            def boom(text):
                raise RuntimeError("telegram down")
            wd.semantic_check(run, "2026-12-19", NOW,
                              alert_sender=boom,
                              health_runner=lambda: (0, "ok"))
            sent = []
            second, _ = wd.semantic_check(
                run, "2026-12-19", NOW + timedelta(minutes=10),
                alert_sender=lambda text: sent.append(text) or "57",
                health_runner=lambda: (0, "ok"))
            self.assertEqual(len(sent), 1)
            self.assertEqual(second["alert_sent"]["message_id"], "57")


if __name__ == "__main__":
    unittest.main()
