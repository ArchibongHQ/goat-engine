#!/usr/bin/env python3
"""14 Dec 2026: revised WhatsApp board/all-fixtures self-records
deduplicated against the morning entries. The revised jobs reused
the morning job ids, so the evidence string (job id only) was
identical, and record_channel_delivery deduplicated on evidence
alone, ignoring the changed content hash from --source-file.

Fix pinned here: dedupe requires a content-hash match when a source
file is supplied (same evidence + different hash = new attempt,
same evidence + same hash = deduplicated), and the self-record
evidence carries the artifact sha256.
"""
import hashlib
import importlib.util
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(FILES, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


dl = _load("delivery_ledger")
wa = _load("create_whatsapp_jobs")

WA = "whatsapp:63900d8c-9e95-41f7-9cae-791f1141a763"
DATE = "2026-12-14"
BOARD_JOB = f"goat-board-whatsapp-{DATE}"
FL_JOB = f"goat-feeling-lucky-whatsapp-{DATE}"
BOARD_EVIDENCE = (f"whatsapp job {BOARD_JOB} fired; "
                  "final reply is the delivery")
FL_EVIDENCE = (f"whatsapp job {FL_JOB} fired; "
               "final reply is the delivery")


class DedupeContentHashTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "ledger.json")
        dl.init_ledger(self.path)
        self.report = os.path.join(self.tmp.name, "report.html")

    def _write_report(self, body):
        with open(self.report, "w", encoding="utf-8") as f:
            f.write(body)

    def _record_board(self):
        return dl.record_channel_delivery(
            self.path, DATE, WA, "whatsapp_board", BOARD_EVIDENCE,
            source_file=self.report)

    def test_revised_same_job_id_different_hash_records_attempt_2(self):
        self._write_report("<html>morning board</html>")
        morning = self._record_board()
        self.assertFalse(morning["deduplicated"])
        # Revised board: same job id, same evidence string, new bytes.
        self._write_report("<html>revised board</html>")
        revised = self._record_board()
        self.assertFalse(revised["deduplicated"])
        self.assertIn("attempt-2", revised["key"])
        entries = dl.load_ledger(self.path)["entries"]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[revised["key"]]["prior_key"],
                         morning["key"])
        self.assertNotEqual(
            entries[morning["key"]]["content_sha256"],
            entries[revised["key"]]["content_sha256"])
        self.assertEqual(
            entries[revised["key"]]["content_sha256"],
            hashlib.sha256(b"<html>revised board</html>").hexdigest())

    def test_identical_repeat_same_hash_deduplicates(self):
        self._write_report("<html>morning board</html>")
        first = self._record_board()
        again = self._record_board()
        self.assertTrue(again["deduplicated"])
        self.assertEqual(again["key"], first["key"])
        self.assertEqual(len(dl.load_ledger(self.path)["entries"]), 1)

    def test_feeling_lucky_distinct_job_id_unaffected(self):
        fl_file = os.path.join(self.tmp.name, "feeling_lucky_message.txt")
        with open(fl_file, "w", encoding="utf-8") as f:
            f.write("feeling lucky\n")
        fl = dl.record_channel_delivery(
            self.path, DATE, WA, "feeling_lucky", FL_EVIDENCE,
            source_file=fl_file)
        self.assertFalse(fl["deduplicated"])
        # Revised board records attempt-2; the FL entry is untouched
        # and its identical repeat still deduplicates.
        self._write_report("<html>morning board</html>")
        self._record_board()
        self._write_report("<html>revised board</html>")
        revised = self._record_board()
        self.assertIn("attempt-2", revised["key"])
        fl_again = dl.record_channel_delivery(
            self.path, DATE, WA, "feeling_lucky", FL_EVIDENCE,
            source_file=fl_file)
        self.assertTrue(fl_again["deduplicated"])
        self.assertEqual(fl_again["key"], fl["key"])
        entries = dl.load_ledger(self.path)["entries"]
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[fl["key"]]["attempt_number"], 1)

    def test_supplied_hash_against_hashless_entry_deduplicates(self):
        # A legacy hashless SENT entry cannot prove it carried
        # different bytes, so the hashed claim deduplicates to it
        # instead of recording a second send.
        first = dl.record_channel_delivery(
            self.path, DATE, WA, "whatsapp_board", BOARD_EVIDENCE)
        self._write_report("<html>revised board</html>")
        out = self._record_board()
        self.assertTrue(out["deduplicated"])
        self.assertEqual(out["key"], first["key"])

    def test_no_source_file_repeat_still_deduplicates(self):
        first = dl.record_channel_delivery(
            self.path, DATE, WA, "whatsapp_board", BOARD_EVIDENCE)
        again = dl.record_channel_delivery(
            self.path, DATE, WA, "whatsapp_board", BOARD_EVIDENCE)
        self.assertTrue(again["deduplicated"])
        self.assertEqual(again["key"], first["key"])


class SelfRecordEvidenceHashTest(unittest.TestCase):
    def test_evidence_carries_artifact_sha256(self):
        with tempfile.TemporaryDirectory() as d:
            report = os.path.join(d, "report.html")
            with open(report, "w", encoding="utf-8") as f:
                f.write("morning")
            morning = wa.self_record_instruction(
                DATE, BOARD_JOB, "whatsapp_board", report)
            with open(report, "w", encoding="utf-8") as f:
                f.write("revised")
            revised = wa.self_record_instruction(
                DATE, BOARD_JOB, "whatsapp_board", report)
        self.assertIn(
            "artifact sha256:"
            + hashlib.sha256(b"morning").hexdigest(), morning)
        self.assertIn(
            "artifact sha256:"
            + hashlib.sha256(b"revised").hexdigest(), revised)
        self.assertNotEqual(morning, revised)

    def test_evidence_without_source_file_unchanged(self):
        body = wa.self_record_instruction(DATE, FL_JOB, "feeling_lucky")
        self.assertIn(f'--evidence "{FL_EVIDENCE}"', body)
        self.assertNotIn("artifact sha256:", body)


if __name__ == "__main__":
    unittest.main()
