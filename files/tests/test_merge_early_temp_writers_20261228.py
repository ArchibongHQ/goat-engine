"""Early board JSON rewrite must not follow a planted temp name.

Purpose: prove atomic_write stores early board JSON through an
exclusive temp inode, so a hardlink or symlink planted at the old
fixed .tmp name, or at the target itself, never truncates an
outside file.
Inputs: temporary folders and objects built per test.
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
import merge_early


def payload():
    return {"date": "2026-12-28", "home": "café", "legs": [1, 2]}


class MergeEarlyTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.target = self.root / "early_slips.json"

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.root / "early_slips.json.tmp")
        merge_early.atomic_write(str(self.target), payload())
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(json.loads(self.target.read_text(encoding="utf-8")),
                         payload())

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        merge_early.atomic_write(str(self.target), payload())
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(json.loads(self.target.read_text(encoding="utf-8")),
                         payload())

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_bytes(b"old\n")
        os.chmod(self.target, 0o4751)
        merge_early.atomic_write(str(self.target), payload())
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)

    def test_new_file_mode_0644(self):
        merge_early.atomic_write(str(self.target), payload())
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.target.write_bytes(b"old\n")
        with mock.patch.object(merge_early.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                merge_early.atomic_write(str(self.target), payload())
        self.assertEqual(self.target.read_bytes(), b"old\n")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["early_slips.json"])

    def test_bytes_exact_no_trailing_newline(self):
        merge_early.atomic_write(str(self.target), payload())
        expected = json.dumps(payload(), ensure_ascii=False,
                              indent=1).encode("utf-8")
        self.assertEqual(self.target.read_bytes(), expected)

    def test_no_fixed_temp_line_left(self):
        source = (Path(__file__).resolve().parents[1]
                  / "merge_early.py").read_text(encoding="utf-8")
        found = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("merge_early.py", fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 41)


if __name__ == "__main__":
    unittest.main()
