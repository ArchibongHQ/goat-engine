"""Backup age alert check: fresh is quiet, stale or unreadable is loud.

No network, no sending. The checker only reads the local manifest
and log and appends one ALERT or ERROR line to the named log.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import backup_age_check as check

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def write_manifest(path, when):
    path.write_text(json.dumps(
        {"key": "goat-backup/goat_history.db.xz",
         "ts": when.isoformat()}) + "\n")


class BackupAgeCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.manifest = self.dir / "r2_backup_manifest.jsonl"
        self.log = self.dir / "r2_backup.log"

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self):
        return check.main(["--manifest", str(self.manifest),
                           "--log", str(self.log),
                           "--now", NOW.isoformat()])

    def test_fresh_is_quiet(self):
        write_manifest(self.manifest, NOW - timedelta(hours=2))
        self.assertEqual(self.run_check(), 0)
        self.assertFalse(self.log.exists())

    def test_stale_over_25h_is_loud(self):
        write_manifest(self.manifest, NOW - timedelta(hours=26))
        self.assertEqual(self.run_check(), 2)
        self.assertIn("ALERT backup stale", self.log.read_text())

    def test_missing_manifest_and_log_is_loud(self):
        self.assertEqual(self.run_check(), 3)
        self.assertIn("ERROR backup age unknown", self.log.read_text())

    def test_log_done_line_fallback(self):
        when = NOW - timedelta(hours=3)
        self.log.write_text(
            f"{when.isoformat()} done uploaded=['x'] failed=[]\n")
        self.assertEqual(self.run_check(), 0)

    def test_future_dated_manifest_is_loud(self):
        # A materially future timestamp cannot prove a fresh backup:
        # it must fail closed as ERROR (exit 3), never fresh (exit 0).
        write_manifest(self.manifest, NOW + timedelta(hours=48))
        self.assertEqual(self.run_check(), 3)
        self.assertIn("ERROR backup timestamp in future",
                      self.log.read_text())

    def test_small_clock_skew_still_fresh(self):
        write_manifest(self.manifest, NOW + timedelta(minutes=5))
        self.assertEqual(self.run_check(), 0)

    def test_non_object_manifest_line_is_loud_not_crash(self):
        self.manifest.write_text("[]\n")
        self.assertEqual(self.run_check(), 3)
        self.assertIn("ERROR backup age unknown", self.log.read_text())

    def test_invalid_utf8_manifest_is_loud_not_crash(self):
        self.manifest.write_bytes(b"\xff\xfe not utf-8 \x80\n")
        self.assertEqual(self.run_check(), 3)
        self.assertIn("ERROR backup age unknown", self.log.read_text())

    def test_cron_wires_check_before_and_after_backup(self):
        cron = Path(ROOT, "crons", "daily",
                    "goat-r2-backup__daily@11:00:00.md").read_text()
        self.assertEqual(cron.count("backup_age_check.py"), 2)


if __name__ == "__main__":
    unittest.main()
