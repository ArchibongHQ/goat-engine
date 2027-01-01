"""B28 (18 Dec 2026): delivery record consistency.

Faults on the 18 Dec shipped board, all in the records, not the
sends: the WhatsApp board note carried a stale artifact sha256
(the report was regenerated after the job spec was written, so the
note hash differed from the sent file hash the ledger stored);
the main-chat note named a WAT presentation time beside UTC
record stamps, which reads as a clock conflict; the WhatsApp job
specs still said registered false after the jobs fired; and the
checklist rep-deliver item stayed PENDING after delivery.

Guards: a stale evidence hash is refused before any entry is
written; records carry structured WAT clock fields and a future
presentation time is refused; a WhatsApp self-record marks its
job registered in the specs file; a main presentation record
closes rep-deliver in the run checklist. No sends in these tests.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import delivery_ledger as dl  # noqa: E402
import pipeline_health as health  # noqa: E402

DATE = "2026-12-18"
WA = "whatsapp:chat-1"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.ledger = os.path.join(self.tmp, "ledger.json")
        dl.init_ledger(self.ledger)
        self.run = os.path.join(self.tmp, DATE)
        os.makedirs(self.run)

    def write(self, name, text):
        path = os.path.join(self.run, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def entries(self):
        return dl.load_ledger(self.ledger)["entries"]


class StaleNoteHashTests(Base):
    def test_stale_evidence_hash_refused_no_entry(self):
        src = self.write("report.html", "fresh report\n")
        stale = hashlib.sha256(b"old report\n").hexdigest()
        with self.assertRaises(ValueError):
            dl.record_channel_delivery(
                self.ledger, DATE, WA, "whatsapp_board",
                "whatsapp job x fired; final reply is the delivery; "
                "artifact sha256:" + stale,
                source_file=src)
        self.assertEqual(self.entries(), {})

    def test_matching_evidence_hash_records_structured_fields(self):
        src = self.write("report.html", "fresh report\n")
        digest = hashlib.sha256(b"fresh report\n").hexdigest()
        out = dl.record_channel_delivery(
            self.ledger, DATE, WA, "whatsapp_board",
            "whatsapp job x fired; final reply is the delivery; "
            "artifact sha256:" + digest,
            source_file=src)
        entry = self.entries()[out["key"]]
        self.assertEqual(entry["evidence_sha256"], digest)
        self.assertEqual(entry["content_sha256"], digest)
        self.assertTrue(entry["recorded_at_wat"].endswith("+01:00"))


class RegisteredFlagTests(Base):
    def test_self_record_marks_job_registered_in_specs(self):
        src = self.write("report.html", "report\n")
        specs = {"run_date": DATE, "registered": False, "jobs": [
            {"id": "goat-board-whatsapp-" + DATE,
             "ledger": {"artifact": "whatsapp_board"}},
            {"id": "goat-all-fixtures-whatsapp-" + DATE,
             "ledger": {"artifact": "all_fixtures"}}]}
        with open(os.path.join(self.run, "whatsapp_job_specs.json"),
                  "w", encoding="utf-8") as f:
            json.dump(specs, f)
        dl.record_channel_delivery(
            self.ledger, DATE, WA, "whatsapp_board",
            "whatsapp job goat-board-whatsapp-%s fired" % DATE,
            source_file=src)
        with open(os.path.join(self.run, "whatsapp_job_specs.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        board, fixtures = doc["jobs"]
        self.assertTrue(board["registered"])
        self.assertTrue(board["recorded_at_wat"].endswith("+01:00"))
        self.assertFalse(fixtures.get("registered", False))
        # Top level is true only when every job is registered.
        self.assertFalse(doc["registered"])


class MainClockAndRepTests(Base):
    def seed_run(self):
        self.write("main_chat_board_delivery.txt", "codes\n")
        self.write("report.html", "report\n")
        self.write("all_fixtures_%s.html" % DATE, "fixtures\n")
        checklist = {"items": [
            {"id": "rep-deliver", "status": "PENDING",
             "evidence": "confirmed on delivery"},
            {"id": "rep-build", "status": "PASS", "evidence": "built"}]}
        with open(os.path.join(self.run, "checklist.json"),
                  "w", encoding="utf-8") as f:
            json.dump(checklist, f)

    def test_presentation_fields_and_rep_deliver_closed(self):
        self.seed_run()
        out = dl.record_main_chat_presentation(
            self.ledger, DATE, "chat-1",
            evidence="presented in main chat 00:01 WAT: "
                     "codes+report+all-fixtures in one presentation",
            run_dir=self.run)
        entry = self.entries()[out["codes_text"]["key"]]
        self.assertEqual(entry["presented_at_wat"],
                         DATE + "T00:01:00+01:00")
        self.assertTrue(entry["recorded_at_wat"].endswith("+01:00"))
        with open(os.path.join(self.run, "checklist.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        rep = [i for i in doc["items"] if i["id"] == "rep-deliver"][0]
        self.assertEqual(rep["status"], "PASS")
        self.assertIn("presentation", rep["evidence"])

    def test_future_presentation_time_refused_no_entries(self):
        self.seed_run()
        self.write("all_fixtures_2999-01-01.html", "fixtures\n")
        with self.assertRaises(ValueError):
            dl.record_main_chat_presentation(
                self.ledger, "2999-01-01", "chat-1",
                evidence="presented in main chat 23:59 WAT: "
                         "codes+report+all-fixtures in one presentation",
                run_dir=self.run)
        self.assertEqual(self.entries(), {})


class TelegramDisclosedDiffTests(Base):
    def test_receipt_carries_source_hash_and_disclosure(self):
        sent = "Cosmetic failures disclosed: x\n\ncodes\n"
        proof = dl.proof_for_text(sent)
        proof["source_sha256"] = dl.proof_for_text(
            "codes\n")["content_sha256"]
        proof["disclosure"] = "Cosmetic failures disclosed: x"
        key = dl.record_intent(self.ledger, DATE, "codes_text",
                               "111", content=proof)
        status = dl.record_result(self.ledger, key, ok=True,
                                  message_id=42, content=proof)
        self.assertEqual(status, dl.SENT)
        entry = self.entries()[key]
        self.assertEqual(entry["content_sha256"],
                         proof["content_sha256"])
        self.assertEqual(entry["source_sha256"],
                         proof["source_sha256"])
        self.assertNotEqual(entry["content_sha256"],
                            entry["source_sha256"])
        self.assertEqual(entry["disclosure"], proof["disclosure"])


class MissingLedgerTests(Base):
    def test_missing_ledger_refused_unless_explicit_init(self):
        missing = os.path.join(self.tmp, "absent.json")
        src = self.write("report.html", "report\n")
        with self.assertRaises(dl.MissingLedgerError):
            dl.load_ledger(missing)
        with self.assertRaises(dl.MissingLedgerError):
            dl.record_channel_delivery(
                missing, DATE, WA, "whatsapp_board", "job fired",
                source_file=src)
        self.assertFalse(os.path.exists(missing))
        out = dl.record_channel_delivery(
            missing, DATE, WA, "whatsapp_board", "job fired",
            source_file=src, init=True)
        self.assertEqual(out["status"], dl.SENT)
        self.assertTrue(os.path.exists(missing))

    def test_canonical_ledger_path_constant(self):
        self.assertEqual(health.CANONICAL_LEDGER_PATH,
                         dl.DEFAULT_LEDGER_PATH)
        self.assertEqual(health.DEFAULT_LEDGER_PATH,
                         health.CANONICAL_LEDGER_PATH)
        self.assertTrue(health.CANONICAL_LEDGER_PATH.endswith(
            os.path.join("hidden_files", "delivery_ledger.json")))


class ChecklistCloseAndStageTests(Base):
    def seed(self):
        self.write("main_chat_board_delivery.txt",
                   "codes ABC123 and XYZ789\n")
        self.write("report.html", "report\n")
        self.write("all_fixtures_%s.html" % DATE, "fixtures\n")
        self.write("codes.json", "codes\n")
        self.write("telegram_codes_message.txt", "codes\n")
        checklist = {
            "summary": {"PASS": 1, "FAIL": 0, "WARN": 1,
                        "N/A": 0, "PENDING": 2},
            "items": [
                {"id": "rep-build", "status": "PASS",
                 "blocking": True, "evidence": "built"},
                {"id": "rep-deliver", "status": "PENDING",
                 "blocking": True, "evidence": "confirmed on delivery"},
                {"id": "wa-deliver", "status": "PENDING",
                 "blocking": True, "evidence": "jobs not yet created"},
                {"id": "cosmetic", "status": "WARN",
                 "blocking": False, "evidence": "disclosed"}]}
        with open(os.path.join(self.run, "checklist.json"),
                  "w", encoding="utf-8") as f:
            json.dump(checklist, f)
        stage = {"date": DATE, "stages": {
            name: {"status": "ok", "detail": "",
                   "recorded_at_wat": DATE + "T04:00:00+01:00"}
            for name in ("acquire", "analyse", "gates", "book")},
            "corrections": [{"stage": "book", "note": "kept"}],
            "stopped_at": "deliver"}
        stage["stages"]["deliver"] = {
            "status": "failed", "detail": "ledger absent",
            "recorded_at_wat": DATE + "T05:00:00+01:00"}
        with open(os.path.join(self.run, "stage_results.json"),
                  "w", encoding="utf-8") as f:
            json.dump(stage, f)

    def checklist(self):
        with open(os.path.join(self.run, "checklist.json"),
                  encoding="utf-8") as f:
            return json.load(f)

    def test_wa_and_rep_close_with_summary_recomputed(self):
        self.seed()
        dl.record_main_chat_presentation(
            self.ledger, DATE, "chat-1",
            evidence="presented in main chat 00:01 WAT: "
                     "codes+report+all-fixtures in one presentation",
            run_dir=self.run)
        doc = self.checklist()
        by_id = {i["id"]: i for i in doc["items"]}
        self.assertEqual(by_id["rep-deliver"]["status"], "PASS")
        self.assertEqual(by_id["wa-deliver"]["status"], "PENDING")
        self.assertEqual(doc["summary"], {"PASS": 2, "FAIL": 0,
                                          "WARN": 1, "N/A": 0,
                                          "PENDING": 1})
        # Codes field: share codes from the presented codes text.
        codes_entry = [e for e in self.entries().values()
                       if e["artifact"] == "codes_text"][0]
        self.assertEqual(codes_entry["codes"], ["ABC123", "XYZ789"])
        # One WhatsApp family alone must not close wa-deliver.
        dl.record_channel_delivery(
            self.ledger, DATE, WA, "whatsapp_board", "board job fired",
            source_file=os.path.join(self.run, "report.html"))
        self.assertEqual(
            {i["id"]: i for i in self.checklist()["items"]}
            ["wa-deliver"]["status"], "PENDING")
        dl.record_channel_delivery(
            self.ledger, DATE, WA, "all_fixtures", "fixtures job fired",
            source_file=os.path.join(
                self.run, "all_fixtures_%s.html" % DATE))
        doc = self.checklist()
        by_id = {i["id"]: i for i in doc["items"]}
        self.assertEqual(by_id["wa-deliver"]["status"], "PASS")
        self.assertIn("ledger", by_id["wa-deliver"]["evidence"])
        self.assertEqual(doc["summary"], {"PASS": 3, "FAIL": 0,
                                          "WARN": 1, "N/A": 0,
                                          "PENDING": 0})

    def test_stage_reconcile_append_only_from_record_path(self):
        self.seed()
        sources = {
            "codes_text": "telegram_codes_message.txt",
            "report": "report.html",
            "all_fixtures": "all_fixtures_%s.html" % DATE}
        for artifact, name in sources.items():
            dl.record_channel_delivery(
                self.ledger, DATE, "telegram:111", artifact,
                "telegram message id recorded",
                source_file=os.path.join(self.run, name))
        sources["codes_text"] = "codes.json"
        for artifact, name in sources.items():
            dl.record_channel_delivery(
                self.ledger, DATE, "dashboard:primary", artifact,
                "dashboard readback recorded",
                source_file=os.path.join(self.run, name),
                generation="test-gen")
        dl.record_channel_delivery(
            self.ledger, DATE, WA, "whatsapp_board", "board job fired",
            source_file=os.path.join(self.run, "report.html"))
        stage = health.load_stage_results(self.run)
        self.assertEqual(stage["stages"]["deliver"]["status"],
                         "failed")
        dl.record_channel_delivery(
            self.ledger, DATE, WA, "all_fixtures", "fixtures job fired",
            source_file=os.path.join(
                self.run, "all_fixtures_%s.html" % DATE))
        stage = health.load_stage_results(self.run)
        self.assertEqual(stage["stages"]["deliver"]["status"], "ok")
        self.assertIsNone(stage["stopped_at"])
        # Prior correction kept, new one appended, history intact.
        self.assertEqual(len(stage["corrections"]), 2)
        corr = stage["corrections"][-1]
        self.assertEqual(corr["stage"], "deliver")
        self.assertEqual(corr["previous"]["status"], "failed")
        self.assertEqual(corr["previous"]["detail"], "ledger absent")
        self.assertIn("ledger", corr["evidence"])
        self.assertTrue(corr["reconciled_at_wat"].endswith("+01:00"))
        # A deduplicated re-record appends no second correction.
        dl.record_channel_delivery(
            self.ledger, DATE, WA, "all_fixtures", "fixtures job fired",
            source_file=os.path.join(
                self.run, "all_fixtures_%s.html" % DATE))
        stage = health.load_stage_results(self.run)
        self.assertEqual(len(stage["corrections"]), 2)


class CodesFieldTests(Base):
    def test_telegram_codes_text_entry_carries_codes(self):
        proof = dl.proof_for_text("3 odds ABC123\nTop 5 XYZ789 ABC123\n")
        self.assertEqual(proof["codes"], ["ABC123", "XYZ789"])
        key = dl.record_intent(self.ledger, DATE, "codes_text", "111",
                               content=proof)
        dl.record_result(self.ledger, key, ok=True, message_id=7,
                         content=proof)
        self.assertEqual(self.entries()[key]["codes"],
                         ["ABC123", "XYZ789"])


if __name__ == "__main__":
    unittest.main()
