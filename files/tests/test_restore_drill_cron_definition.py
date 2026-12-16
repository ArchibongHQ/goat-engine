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

    def test_enabled_false_exactly_once(self):
        self.assertEqual(self.text.count("enabled: false"), 1)
        self.assertNotIn("enabled: true", self.text)

    def test_cadence_math_never_breaches_limit(self):
        # Saturday wake only: due threshold pulled 6 days early, so a
        # 30 day cadence drills at wake age 28, never age 35, and a
        # 7 day cadence drills at wake age 7, exactly weekly.
        self.assertIn("age_days >= restore_drill_every_days - 6",
                      self.flat)
        wakes = [7, 14, 21, 28, 35]
        self.assertEqual(next(a for a in wakes if a >= 30 - 6), 28)
        self.assertLessEqual(28, 30)
        self.assertEqual(next(a for a in wakes if a >= 7 - 6), 7)
        for needle in ["age 28", "age 35", "exactly weekly"]:
            self.assertIn(needle, self.flat, needle)

    def test_due_check_order_and_missing_evidence(self):
        due = self.text.index("Due check")
        gate = self.text.index("APPROVAL GATE")
        manifest = self.text.index("Download the manifest")
        parts = self.text.index("Download each part")
        self.assertLess(due, gate)
        self.assertLess(gate, manifest)
        self.assertLess(manifest, parts)
        self.assertIn("ts_wat", self.text)
        self.assertIn("missing evidence file means the drill is due",
                      self.flat)
        self.assertIn("no pass record", self.flat)

    def test_approval_covers_manifest_plus_listed_parts_prefix(self):
        for needle in [
            "manifest plus every part object that manifest lists",
            "goat-backup/goat_history.db.xz.part",
            "outside that approved set",
            "ask Peter again",
        ]:
            self.assertIn(needle, self.flat, needle)

    def test_approval_set_includes_single_part_base_key(self):
        # The base key sits outside the part prefix, so approval
        # worded as prefix only would force a fresh ask on every
        # single-part manifest and defeat that shape. The approved
        # set is the manifest plus either the single-part base key
        # or listed parts under the part prefix; anything outside
        # that set needs a fresh ask. Gate and step 2 must agree.
        for needle in [
            "Approval covers the manifest plus either the "
            "single-part base key or listed parts under that prefix",
            "outside that approved set",
            "ask Peter again",
            "any key outside that approved set",
        ]:
            self.assertIn(needle, self.flat, needle)
        self.assertNotIn(
            "listed parts under that prefix only", self.flat)
        self.assertNotIn("outside the approved prefix", self.flat)
        self.assertNotIn("falls outside that prefix", self.flat)

    def test_next_due_wording_names_saturday_wake_lag(self):
        # The threshold date is not the drill date: the job wakes
        # only on Saturdays, so the wake that drills can fall up
        # to 6 days after the threshold date.
        for needle in [
            "next due threshold date",
            "next Saturday wake",
            "up to 6 days later",
        ]:
            self.assertIn(needle, self.flat, needle)

    def test_single_part_manifest_base_key_accepted(self):
        for needle in [
            "exactly one part whose key is the base key",
            "single-part",
            "mixed base key and part keys",
            "local name by index", "never collides",
            "sequential from part000",
        ]:
            self.assertIn(needle, self.flat, needle)

    def test_disk_sizing_uses_uncompressed_size(self):
        parts = self.text.index("Download each part")
        join = self.text.index("Join the parts")
        robot = self.text.index("xz -l --robot")
        decompress = self.text.index("xz -dc")
        self.assertLess(self.text.index("Disk check"), parts)
        self.assertLess(join, robot)
        self.assertLess(robot, decompress)
        for needle in ["two times the whole-file size",
                       "uncompressed size", "headroom"]:
            self.assertIn(needle, self.flat, needle)

    def test_decompress_writes_restore_name(self):
        self.assertIn(
            "xz -dc goat_history.db.xz > goat_history.restore.db",
            self.flat)
        self.assertNotIn("xz -dk", self.text)

    def test_evidence_format_and_pending_record(self):
        for field in ["ts_wat", "result", "manifest_key", "part_count",
                      "whole_file_size", "whole_file_sha256",
                      "uncompressed_size", "integrity_result",
                      "table_count", "total_rows", "per_table_rows",
                      "duration_secs", "failing_step", "reason"]:
            self.assertIn(field, self.text, field)
        self.assertIn("+01:00", self.text)
        self.assertIn("pending_approval", self.text)
        self.assertIn("same evidence file and format", self.flat)
        self.assertIn("null", self.flat)

    def test_safety_pins_chmod_ro_cleanup_tar_scope(self):
        for needle in ["chmod 700", "cleanup trap", "mode=ro",
                       "verify it is gone", "on pass and on fail",
                       "runs/<date>.tar.xz", "not drilled"]:
            self.assertIn(needle, self.flat, needle)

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
