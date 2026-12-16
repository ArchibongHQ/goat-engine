"""Backup age checker: stale fires, fresh silent, bad record loud.

No network, no message send anywhere in the checker: an alert is a
stdout ALERT line, exit 2, and an optional append to a named
--alert-file (the test destination). Synthetic mode fabricates the
last-success time so stale and fresh can be proven without touching
the real manifest or any live destination.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(FILES, "backup_age_check.py")
NOW = "2026-12-16T13:00:00+01:00"  # WAT


def run(*args):
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True, text=True, timeout=60)


class BackupAgeCheck(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.dir = Path(self.td.name)
        self.manifest = self.dir / "r2_backup_manifest.jsonl"
        self.alert_file = self.dir / "backup_age_alerts_test.log"

    def write_manifest(self, *ts_list):
        lines = [json.dumps({"key": "goat-backup/goat_history.db.xz",
                              "ts": ts}) for ts in ts_list]
        self.manifest.write_text("\n".join(lines) + "\n")

    def check(self, *extra):
        return run("--manifest", str(self.manifest),
                   "--log", str(self.dir / "r2_backup.log"),
                   "--alert-file", str(self.alert_file),
                   "--now", NOW, *extra)

    def test_stale_over_25h_fires_to_alert_file(self):
        # Last success 26h before now (WAT): 2026-12-15 11:00 WAT.
        self.write_manifest("2026-12-15T10:00:00+00:00")
        r = self.check()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("ALERT", r.stdout)
        self.assertIn("age_hours=26.00", r.stdout)
        self.assertIn("2026-12-15 11:00", r.stdout)  # shown in WAT
        self.assertIn("ALERT", self.alert_file.read_text())

    def test_fresh_is_silent(self):
        self.write_manifest("2026-12-16T10:05:00+00:00")  # 1h55m old
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OK", r.stdout)
        self.assertFalse(self.alert_file.exists())

    def test_exactly_25h_is_not_over(self):
        self.write_manifest("2026-12-15T11:00:00+00:00")  # exactly 25h
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_bad_timestamp_fails_loud(self):
        self.write_manifest("not-a-date")
        r = self.check()
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("ERROR", r.stdout + r.stderr)

    def test_missing_manifest_and_log_fails_loud(self):
        r = self.check()
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("ERROR", r.stdout + r.stderr)

    def test_log_fallback_last_clean_done_line(self):
        log = self.dir / "r2_backup.log"
        log.write_text(
            "2026-12-14T10:00:00+00:00 done uploaded=['db'] failed=[]\n"
            "2026-12-15T10:00:00+00:00 done uploaded=[] failed=['db']\n")
        r = run("--manifest", str(self.manifest), "--log", str(log),
                "--alert-file", str(self.alert_file), "--now", NOW)
        # Only the clean 14 Dec run counts: age 50h, alert.
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("age_hours=50.00", r.stdout)

    def test_synthetic_stale_and_fresh_test_destination_only(self):
        r = run("--synthetic", "stale",
                "--alert-file", str(self.alert_file), "--now", NOW)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("ALERT", self.alert_file.read_text())
        self.alert_file.unlink()
        r = run("--synthetic", "fresh",
                "--alert-file", str(self.alert_file), "--now", NOW)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(self.alert_file.exists())

    def test_future_timestamp_fails_loud(self):
        self.write_manifest("2026-12-17T10:00:00+00:00")
        r = self.check()
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("ERROR", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
