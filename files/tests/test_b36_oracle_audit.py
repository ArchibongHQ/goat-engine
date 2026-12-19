"""B36 (18 Dec 2026): Oracle audit paired grading record + receipt.

paired_grading existed in oracle_adopt but nothing wrote a daily
record and nothing recorded delivery of the audit report, so the
audit had no proof surface. These tests pin the record, the
delivery receipt in the existing ledger, and the cron wiring.
No sends, no network, no secret reads in these tests.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import delivery_ledger as dl  # noqa: E402
import oracle_audit as oa  # noqa: E402

DATE = "2026-12-18"
ORACLE = [
    {"eventId": "sr:match:1", "market": "1X2", "outcome": "Home",
     "odds": 2.0, "result": "win", "private_note": "must-not-leak"},
    {"eventId": "sr:match:2", "market": "Over 2.5", "outcome": "Yes",
     "odds": 1.9, "result": "loss"},
    {"eventId": "sr:match:3", "market": "BTTS", "outcome": "Yes",
     "odds": 1.8, "result": "win"},
]
GOAT = [
    {"eventId": "sr:match:1", "market": "Over 1.5", "outcome": "Yes",
     "odds": 1.4, "result": "loss"},
    {"eventId": "sr:match:2", "market": "Under 3.5", "outcome": "Yes",
     "odds": 1.3, "result": "loss"},
    {"eventId": "sr:match:4", "market": "1X2", "outcome": "Away",
     "odds": 2.5, "result": "win"},
]


class RecordTests(unittest.TestCase):
    def test_paired_record_buckets_and_counts(self):
        rec = oa.build_record(DATE, ORACLE, GOAT,
                              generated_at_utc="2026-12-18T14:00:00+00:00")
        self.assertEqual(rec["kind"], "oracle_audit_paired_grading")
        self.assertEqual(rec["counts"], {"oracle_picks": 3,
                                         "goat_picks": 3,
                                         "overlap": 2,
                                         "oracle_only": 1,
                                         "goat_only": 1})
        self.assertEqual(rec["buckets"]["oracle_hit_goat_loss"], 1)
        self.assertEqual(rec["buckets"]["both_loss"], 1)
        self.assertEqual(len(rec["rows"]), 2)
        self.assertIsNone(rec["checklist_item"])
        self.assertEqual(rec["receipt_count_at_build"], 0)

    def test_record_whitelists_pick_fields(self):
        rec = oa.build_record(DATE, ORACLE, GOAT)
        self.assertNotIn("must-not-leak", json.dumps(rec))
        self.assertNotIn("private_note", json.dumps(rec))

    def test_empty_overlap_is_honest_zero(self):
        rec = oa.build_record(DATE, [], [])
        self.assertEqual(rec["counts"]["overlap"], 0)
        self.assertIn("overlap 0", oa.render_report(rec))
        self.assertIn("receipt count 0", oa.render_report(rec))

    def test_write_record_atomic_pair(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        rec = oa.build_record(DATE, ORACLE, GOAT)
        json_path, txt_path = oa.write_record(tmp, rec)
        self.assertEqual(os.path.basename(json_path),
                         "oracle_audit_%s.json" % DATE)
        self.assertEqual(json.load(open(json_path))["counts"]["overlap"], 2)
        self.assertIn("Oracle audit", open(txt_path).read())
        self.assertEqual([f for f in os.listdir(tmp) if f.endswith(".tmp")],
                         [])


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.ledger = os.path.join(self.tmp, "delivery_ledger.json")
        dl.init_ledger(self.ledger)
        rec = oa.build_record(DATE, ORACLE, GOAT)
        _, self.report = oa.write_record(self.tmp, rec)

    def test_count_zero_until_recorded_then_dedupes(self):
        self.assertEqual(oa.receipt_count(self.ledger, DATE), 0)
        out = oa.record_receipt(self.ledger, DATE, "main:chat1",
                                "cron run verified", self.report)
        self.assertEqual(out["status"], "SENT")
        self.assertFalse(out["deduplicated"])
        self.assertEqual(oa.receipt_count(self.ledger, DATE), 1)
        again = oa.record_receipt(self.ledger, DATE, "main:chat1",
                                  "cron run verified", self.report)
        self.assertTrue(again["deduplicated"])
        self.assertEqual(oa.receipt_count(self.ledger, DATE), 1)
        self.assertEqual(oa.receipt_count(self.ledger, "2026-12-17"), 0)

    def test_receipt_requires_evidence_channel_and_file(self):
        with self.assertRaises(ValueError):
            oa.record_receipt(self.ledger, DATE, "main:chat1", "  ",
                              self.report)
        with self.assertRaises(ValueError):
            oa.record_receipt(self.ledger, DATE, "chat1", "evidence",
                              self.report)
        with self.assertRaises(ValueError):
            oa.record_receipt(self.ledger, DATE, "main:chat1", "evidence",
                              os.path.join(self.tmp, "missing.txt"))
        self.assertEqual(oa.receipt_count(self.ledger, DATE), 0)


class CliAndCronTests(unittest.TestCase):
    def test_cli_build_and_receipt_count(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for name, picks in (("oracle.json", ORACLE), ("goat.json", GOAT)):
            with open(os.path.join(tmp, name), "w") as f:
                json.dump({"picks": picks}, f)
        rc = oa.main(["build", "--run-dir", tmp, "--date", DATE,
                      "--oracle-picks", os.path.join(tmp, "oracle.json"),
                      "--goat-picks", os.path.join(tmp, "goat.json")])
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.exists(
            os.path.join(tmp, "oracle_audit_%s.json" % DATE)))
        ledger = os.path.join(tmp, "ledger.json")
        dl.init_ledger(ledger)
        self.assertEqual(oa.main(["receipt-count", "--ledger", ledger,
                                  "--date", DATE]), 0)
        self.assertEqual(oa.receipt_count(ledger, DATE), 0)

    def test_cli_missing_input_fails_loud(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        rc = oa.main(["build", "--run-dir", tmp, "--date", DATE,
                      "--oracle-picks", os.path.join(tmp, "no.json"),
                      "--goat-picks", os.path.join(tmp, "no2.json")])
        self.assertEqual(rc, 2)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "oracle_audit_%s.json" % DATE)))

    def test_cron_specs_wire_record_and_receipt(self):
        for rel in ("crons/daily/"
                    "daily-oracle-nightly-scorecard__daily@23:59:00.md",
                    "crons/daily/"
                    "daily-oracle-morning-scoring__daily@06:45:00.md"):
            text = open(os.path.join(REPO, rel), encoding="utf-8").read()
            self.assertIn("oracle_audit.py build", text, rel)
            self.assertIn("oracle_audit.py record-delivery", text, rel)
            self.assertIn("oracle_audit.py receipt-count", text, rel)
            self.assertIn("no Oracle checklist item", text, rel)


if __name__ == "__main__":
    unittest.main()
