"""19 Dec 2026 QA/security: reconciliation evidence must never
carry the Feeling Lucky code in plaintext, and WhatsApp job
definitions/specs dedupe by job id (stale earlier-time copies
removed, last spec wins)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import create_whatsapp_jobs as cw  # noqa: E402
import delivery_ledger as dl  # noqa: E402


class RedactTest(unittest.TestCase):
    def test_evidence_code_scrubbed_hash_kept(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "feeling_lucky_code.json"),
                      "w", encoding="utf-8") as f:
                json.dump({"code": "ABC123"}, f)
            out = dl.redact_feeling_lucky_code(
                "revised 08:29 code ABC123 sha256 e0e601", run)
            self.assertNotIn("ABC123", out)
            self.assertIn("[REDACTED]", out)
            self.assertIn("e0e601", out)

    def test_no_code_file_is_noop(self):
        with tempfile.TemporaryDirectory() as run:
            self.assertEqual(
                dl.redact_feeling_lucky_code("plain evidence", run),
                "plain evidence")


class DedupeTest(unittest.TestCase):
    def test_write_job_removes_superseded_definition(self):
        with tempfile.TemporaryDirectory() as crons:
            cw.write_job(crons, "goat-board-whatsapp-2026-12-19",
                         "2026-12-19T05:25:00", "Board", "body",
                         force=False)
            cw.write_job(crons, "goat-board-whatsapp-2026-12-19",
                         "2026-12-19T06:10:00", "Board", "body",
                         force=False)
            self.assertEqual(os.listdir(crons), [
                "goat-board-whatsapp-2026-12-19"
                "__runonce@2026-12-19T06:10:00.md"])

    def test_specs_dedupe_last_wins(self):
        with tempfile.TemporaryDirectory() as run:
            cw.write_job_specs(run, "2026-12-19", [
                {"id": "a", "at": "2026-12-19T05:25:00"},
                {"id": "b", "at": "2026-12-19T05:30:00"},
                {"id": "a", "at": "2026-12-19T06:10:00"},
            ])
            with open(os.path.join(run, "whatsapp_job_specs.json"),
                      encoding="utf-8") as f:
                jobs = json.load(f)["jobs"]
            self.assertEqual(
                [(j["id"], j["at"]) for j in jobs],
                [("a", "2026-12-19T06:10:00"),
                 ("b", "2026-12-19T05:30:00")])


if __name__ == "__main__":
    unittest.main()
