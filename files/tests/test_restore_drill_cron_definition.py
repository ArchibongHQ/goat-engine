"""Restore drill cron definition (Q07): definition only, never installed
by this test. Pins the cadence parameter, the approval gate before any
Cloudflare download, and the exact drill steps so a later edit cannot
silently drop one.
"""
import os
import re
import unittest
from pathlib import Path

ROOT = Path(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
DEF = ROOT / "crons" / "weekly" / "goat-restore-drill__weekly@Sat-13:00:00.md"


class RestoreDrillCronDefinition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = DEF.read_text(encoding="utf-8")
        cls.flat = re.sub(r"\s+", " ", cls.text)

    def test_definition_only_not_enabled(self):
        self.assertIn("id: goat-restore-drill", self.text)
        self.assertIn("enabled: false", self.text)
        self.assertIn("owner: goal:daily-oracle-report-pipeline", self.text)
        self.assertIn("timezone: Africa/Lagos", self.text)
        self.assertIn("kind: weekly", self.text)
        self.assertIn("dow: [Sat]", self.text)
        self.assertIn("time: 13:00:00", self.text)

    def test_cadence_parameter_pending_decision_default_30(self):
        # One line carries the cadence. Default matches the existing
        # 30 day policy; weekly is the same line set to 7.
        self.assertEqual(self.text.count("restore_drill_every_days: 30"), 1)
        self.assertIn("PENDING Peter decision", self.text)
        self.assertIn("restore_drill_every_days: 7", self.text)

    def test_approval_gate_before_download(self):
        gate = self.text.index("APPROVAL GATE")
        download = self.text.index("Download the manifest")
        self.assertLess(gate, download)
        self.assertIn("goat-ai-bundles", self.text)
        self.assertIn("goat-backup/goat_history.db.xz.manifest.json",
                      self.text)
        self.assertIn("Do not download anything before that approval",
                      self.flat)

    def test_exact_drill_steps_present(self):
        for needle in [
            "part000", "join the parts in order", "sha256",
            "isolated", "xz -t", "pragma integrity_check",
            "foreign_key_check", "row counts", "cleanup",
            "never overwrite the live", "last verified restore",
        ]:
            self.assertIn(needle, self.flat.lower(), needle)

    def test_no_banned_dashes(self):
        self.assertNotIn("\u2014", self.text)
        self.assertNotIn("\u2013", self.text)

    def test_writing_scan_covers_definition(self):
        qa = (ROOT / "qa.toml").read_text(encoding="utf-8")
        self.assertIn(
            '"crons/weekly/goat-restore-drill__weekly@Sat-13:00:00.md"',
            qa)


if __name__ == "__main__":
    unittest.main()
