"""Fixtures rewrite must not follow a planted temp name.

Purpose: prove stamp_fixtures_early_flags stores fixtures.json
through an exclusive temp inode, so a hardlink or symlink planted
at the old fixed .tmp name, or at the target itself, never
truncates an outside file.
Inputs: temporary folders with fixtures and early events per test.
Outputs: assertions only.
Failure behaviour: a failed replace keeps the old target, removes
only its own temp, and re-raises.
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
import merge_early_pass


def fixtures():
    return [{"eventId": "sr:match:123", "home": "café",
             "early_pass_done": False}]


class MergeEarlyPassTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.target = self.root / "fixtures.json"
        (self.root / "early_events.json").write_text(
            json.dumps([{"eventId": "sr:match:123"}]),
            encoding="utf-8")
        (self.root / "raw").mkdir()
        (self.root / "raw" / "early_odds_123.json").write_text(
            "{}", encoding="utf-8")
        self.target.write_text(
            json.dumps(fixtures(), ensure_ascii=False, indent=1),
            encoding="utf-8")

    def stamped(self):
        rows = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertTrue(rows[0]["early_pass_window"])
        self.assertTrue(rows[0]["early_pass_done"])

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.root / "fixtures.json.tmp")
        self.assertEqual(
            merge_early_pass.stamp_fixtures_early_flags(str(self.root)), 1)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.stamped()

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        self.target.unlink()
        os.symlink(outside, self.target)
        # Target content must be readable fixtures for stamping, so
        # point the link at a fixtures copy and prove it is intact.
        outside.write_text(
            json.dumps(fixtures(), ensure_ascii=False, indent=1),
            encoding="utf-8")
        before = outside.read_bytes()
        merge_early_pass.stamp_fixtures_early_flags(str(self.root))
        self.assertEqual(outside.read_bytes(), before)
        self.assertFalse(self.target.is_symlink())
        self.stamped()

    def test_existing_mode_preserved_special_bits_masked(self):
        os.chmod(self.target, 0o4751)
        merge_early_pass.stamp_fixtures_early_flags(str(self.root))
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        before = self.target.read_bytes()
        with mock.patch.object(merge_early_pass.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                merge_early_pass.stamp_fixtures_early_flags(str(self.root))
        self.assertEqual(self.target.read_bytes(), before)
        names = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(names, ["early_events.json", "fixtures.json",
                                 "raw"])

    def test_bytes_exact_no_trailing_newline(self):
        merge_early_pass.stamp_fixtures_early_flags(str(self.root))
        rows = fixtures()
        rows[0]["early_pass_window"] = True
        rows[0]["early_pass_done"] = True
        expected = json.dumps(rows, ensure_ascii=False,
                              indent=1).encode("utf-8")
        self.assertEqual(self.target.read_bytes(), expected)

    def test_missing_files_noop(self):
        empty = self.root / "empty"
        empty.mkdir()
        self.assertEqual(
            merge_early_pass.stamp_fixtures_early_flags(str(empty)), 0)
        self.assertEqual(list(empty.iterdir()), [])

    def test_no_fixed_temp_line_left(self):
        source = (Path(__file__).resolve().parents[1]
                  / "merge_early_pass.py").read_text(encoding="utf-8")
        found = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("merge_early_pass.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 40)


if __name__ == "__main__":
    unittest.main()
