"""Q74 watchdog wiring (line 224), 18 Dec 2026.

Semantic board check by 06:30 WAT writes a timestamped record in
watchdog_alerts/ on OK and alert alike. Synthetic fixtures only.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pipeline_watchdog as wd
import suite_gate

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
        "generated_at_utc": "2026-12-19T04:45:00+00:00",
        "final_gate": {"final": True, "blocked": False},
        "items": [],
        "board_fingerprint": {"verdicts": {"sha256": "abc"}}})
    files_dir = os.path.abspath(os.path.join(
        os.path.dirname(__file__), ".."))
    log_text = "Ran 10 tests in 1s\nOK (skipped=35)\n"
    with open(os.path.join(run, "main_suite.log"), "w") as f:
        f.write(log_text)
    stamp = datetime(2026, 12, 19, 5, 0,
                     tzinfo=timezone.utc).timestamp()
    os.utime(os.path.join(run, "main_suite.log"), (stamp, stamp))
    rec = {"status": "PASS", "exit_code": 0,
           "run_date": "2026-12-19", "suite_dir": files_dir,
           "log": "main_suite.log",
           "ran_line": "Ran 10 tests in 1s",
           "result_line": "OK (skipped=35)",
           "recorded_at_utc": "2026-12-19T05:00:00+00:00",
           "suite_log_sha256": hashlib.sha256(
               log_text.encode()).hexdigest()}
    # Exact-head provenance is prepared on its own branch.
    # Use it when present so this fixture stays valid after
    # that merge, and keep the older record shape valid here.
    provenance = getattr(suite_gate, "suite_provenance", None)
    if provenance is not None:
        rec.update(provenance(files_dir))
    write(run, "suite_result.json", rec)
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
        entries = {}
        sent_at = "2026-12-19T05:05:00+00:00"
        for name, data in (
                ("telegram_codes_message.txt", b"codes"),
                ("main_chat_board_delivery.txt", b"codes"),
                ("report.html", b"report"),
                ("all_fixtures_2026-12-19.html", b"fixtures"),
                ("feeling_lucky_message.txt", b"lucky")):
            with open(os.path.join(run, name), "wb") as f:
                f.write(data)
            # Keep artefact times at the fixture board time so the
            # checklist freshness check judges the fixture, not the
            # wall clock of the test run.
            os.utime(os.path.join(run, name),
                     (1797654300, 1797654300))
        with open(os.path.join(run, "codes.json"), "rb") as f:
            codes_hash = hashlib.sha256(f.read()).hexdigest()
        hashes = {
            "codes_text": hashlib.sha256(b"codes").hexdigest(),
            "report.html": hashlib.sha256(b"report").hexdigest(),
            "all_fixtures.html": hashlib.sha256(b"fixtures").hexdigest(),
            "whatsapp_board": hashlib.sha256(b"report").hexdigest(),
            "feeling_lucky": hashlib.sha256(b"lucky").hexdigest(),
        }
        families = {
            "secret-chat": ("codes_text", "report.html",
                            "all_fixtures.html"),
            "whatsapp:secret-chat": ("whatsapp_board",
                                     "all_fixtures.html",
                                     "feeling_lucky"),
            "main:secret-chat": ("codes_text", "report.html",
                                 "all_fixtures.html"),
            "dashboard:primary": ("codes_text", "report.html",
                                  "all_fixtures.html"),
        }
        n = 0
        for chat_id, artifacts in families.items():
            for artifact in artifacts:
                n += 1
                entries["2026-12-19|%s|%s" % (artifact, chat_id)] = {
                    "run_date": "2026-12-19", "status": "SENT",
                    "artifact": artifact, "chat_id": chat_id,
                    "message_id": "msg-%d" % n,
                    "evidence": "[presentation_id: pres-1]",
                    "content_sha256": (
                        codes_hash if chat_id.startswith("dashboard:")
                        and artifact == "codes_text"
                        else hashes[artifact]),
                    "updated_at_utc": sent_at}
        entries["2026-12-18|codes_text|secret-chat"] = {"run_date": "2026-12-18",
                          "status": "FAILED_TERMINAL",
                          "artifact": "codes_text",
                          "chat_id": "secret-chat",
                          "message_id": "old-msg",
                          "updated_at_utc": sent_at}
        write(run, "delivery_ledger.json",
              {"version": 1, "entries": entries})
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
            self.assertEqual(state["ledger"]["entries_today"], 12)
            self.assertEqual(state["ledger"]["by_status"], {"SENT": 12})
            self.assertEqual(state["health"]["result"], "pass")
            with open(record["summary_path"]) as f:
                body = f.read()
            self.assertNotIn("secret-chat", body)
            self.assertNotIn("msg-1", body)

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
