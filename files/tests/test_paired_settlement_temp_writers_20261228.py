"""Paired settlement JSON lines write must not follow a planted name.

Purpose: prove _write_jsonl stores rows through an exclusive temp
inode, so a hardlink or symlink planted at the old fixed .tmp name,
or at the target itself, never truncates an outside file, and the
written JSON lines bytes stay exactly as before.
Inputs: temporary folders and row dicts per test.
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
import paired_settlement as ps

ROWS = [{"b": 2, "a": "cafe"}, {"slot": 1, "status": "pending"}]


class WriteJsonlTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.target = self.root / "goals_rich_paired.jsonl"

    def expected_bytes(self, rows=ROWS):
        return "".join(
            json.dumps(row, sort_keys=True) + "\n"
            for row in rows).encode("utf-8")

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.root / "goals_rich_paired.jsonl.tmp")
        ps._write_jsonl(str(self.target), ROWS)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        ps._write_jsonl(str(self.target), ROWS)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_bytes(b"old\n")
        os.chmod(self.target, 0o4751)
        ps._write_jsonl(str(self.target), ROWS)
        self.assertEqual(
            stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)

    def test_new_file_mode_0644(self):
        ps._write_jsonl(str(self.target), ROWS)
        self.assertEqual(
            stat.S_IMODE(os.lstat(self.target).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.target.write_bytes(b'{"old": true}\n')
        with mock.patch.object(ps.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                ps._write_jsonl(str(self.target), ROWS)
        self.assertEqual(self.target.read_bytes(), b'{"old": true}\n')
        names = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(names, ["goals_rich_paired.jsonl"])

    def test_bytes_exact_and_empty_rows(self):
        ps._write_jsonl(str(self.target), ROWS)
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())
        ps._write_jsonl(str(self.target), [])
        self.assertEqual(self.target.read_bytes(), b"")

    def test_bare_filename_target_writes_in_current_folder(self):
        old_cwd = os.getcwd()
        os.chdir(self.root)
        try:
            ps._write_jsonl("goals_rich_paired.jsonl", ROWS)
        finally:
            os.chdir(old_cwd)
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_missing_parent_raises_and_creates_nothing(self):
        out = self.root / "missing" / "goals_rich_paired.jsonl"
        with self.assertRaises(OSError):
            ps._write_jsonl(str(out), ROWS)
        self.assertFalse((self.root / "missing").exists())

    def test_no_fixed_temp_line_left(self):
        source = (Path(__file__).resolve().parents[1]
                  / "paired_settlement.py").read_text(encoding="utf-8")
        found = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("paired_settlement.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(
            sum(fixed_temp_census.FROZEN_COUNTS.values()), 34)


if __name__ == "__main__":
    unittest.main()
