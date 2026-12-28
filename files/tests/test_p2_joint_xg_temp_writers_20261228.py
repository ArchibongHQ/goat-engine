"""Day-effect refit write must not follow a planted temp name.

Purpose: prove refit_day_effect stores the merged document through
an exclusive temp inode, so a hardlink or symlink planted at the old
fixed .tmp name, or at the target itself, never truncates an outside
file, and the written JSON bytes stay exactly as before.
Inputs: temporary folders, an empty runs root per test.
Outputs: assertions only.
Failure behaviour: a failed replace keeps the old target, removes
only its own temp, and re-raises. A missing parent folder still
raises and is not created.
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixed_temp_census
import p2_joint_xg as p2

NOW = "2026-12-28T11:42:00+01:00"


class RefitDayEffectTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.runs = self.root / "runs"
        self.runs.mkdir()
        self.target = self.root / "p2_day_effect.json"

    def refit(self, out=None):
        return p2.refit_day_effect(
            str(self.runs), str(out or self.target), now=NOW)

    def expected_bytes(self, doc):
        return (json.dumps(doc, indent=1) + "\n").encode("utf-8")

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.root / "p2_day_effect.json.tmp")
        summary = self.refit()
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertTrue(summary["enabled"])
        doc = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(doc["refit"]["fitted_at"], NOW)

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        self.refit()
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        doc = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertIn("day_effect", doc)

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_bytes(b"{}")
        os.chmod(self.target, 0o4751)
        self.refit()
        self.assertEqual(
            stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)

    def test_new_file_mode_0644(self):
        self.refit()
        self.assertEqual(
            stat.S_IMODE(os.lstat(self.target).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.target.write_bytes(b'{"old": true}')
        with mock.patch.object(p2.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                self.refit()
        self.assertEqual(self.target.read_bytes(), b'{"old": true}')
        names = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(names, ["p2_day_effect.json", "runs"])

    def test_bytes_exact_and_summary_shape(self):
        self.target.write_text(
            json.dumps({"note": "cafe", "day_effect": {
                "status": "measured", "rho": 0.1, "day_sd": 0.02,
                "n_rows": 40, "n_days": 5}}), encoding="utf-8")
        summary = self.refit()
        doc = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(self.target.read_bytes(),
                         self.expected_bytes(doc))
        self.assertEqual(doc["note"], "cafe")
        self.assertEqual(doc["day_effect"]["status"], "measured")
        self.assertEqual(doc["refit"]["status"], "kept_previous")
        self.assertEqual(summary["status"], "kept_previous")
        self.assertEqual(summary["rho"], 0.1)
        self.assertEqual(summary["scores_files"], 0)
        self.assertEqual(summary["out"], str(self.target))

    def test_bare_filename_target_writes_in_current_folder(self):
        old_cwd = os.getcwd()
        os.chdir(self.root)
        try:
            summary = p2.refit_day_effect(
                str(self.runs), "p2_day_effect.json", now=NOW)
        finally:
            os.chdir(old_cwd)
        self.assertTrue(summary["enabled"])
        self.assertTrue(self.target.exists())

    def test_missing_parent_raises_and_creates_nothing(self):
        out = self.root / "missing" / "p2_day_effect.json"
        with self.assertRaises(OSError):
            self.refit(out)
        self.assertFalse((self.root / "missing").exists())

    def test_no_fixed_temp_line_left(self):
        source = (Path(__file__).resolve().parents[1]
                  / "p2_joint_xg.py").read_text(encoding="utf-8")
        found = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("p2_joint_xg.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(
            sum(fixed_temp_census.FROZEN_COUNTS.values()), 35)


if __name__ == "__main__":
    unittest.main()
