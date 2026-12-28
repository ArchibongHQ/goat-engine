"""Learning outcomes rewrite must not follow a planted temp name.

Purpose: prove upsert_rows stores outcomes.jsonl through an
exclusive temp inode, so a hardlink or symlink planted at the old
fixed .tmp name, or at the target itself, never truncates an
outside file.
Inputs: temporary folders and rows built per test.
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
import learning


def row(event="E1", outcome=1):
    return {"date": "2026-12-28", "eventId": event,
            "type_key": "goals_over", "home": "café",
            "outcome": outcome, "p_raw": 0.5}


class LearningTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.target = self.root / "outcomes.jsonl"

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.root / "outcomes.jsonl.tmp")
        inserted, replaced, _ = learning.upsert_rows(
            [row()], str(self.target))
        self.assertEqual((inserted, replaced), (1, 0))
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(learning.load_outcomes(str(self.target)), [row()])

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        learning._write_outcomes_atomic(str(self.target), b'{"a":1}\n')
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.target.read_bytes(), b'{"a":1}\n')

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_bytes(b"old\n")
        os.chmod(self.target, 0o4751)
        learning._write_outcomes_atomic(str(self.target), b"new\n")
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)
        self.assertEqual(self.target.read_bytes(), b"new\n")

    def test_new_file_mode_0644_and_parent_created(self):
        nested = self.root / "deep" / "outcomes.jsonl"
        inserted, _, _ = learning.upsert_rows([row()], str(nested))
        self.assertEqual(inserted, 1)
        self.assertEqual(stat.S_IMODE(os.lstat(nested).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.target.write_bytes(b"old\n")
        with mock.patch.object(learning.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                learning._write_outcomes_atomic(str(self.target), b"new\n")
        self.assertEqual(self.target.read_bytes(), b"old\n")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["outcomes.jsonl"])

    def test_bytes_exact_trailing_newline_and_empty(self):
        learning.upsert_rows([row(), row("E2", 0)], str(self.target))
        expected = "".join(
            json.dumps(r, ensure_ascii=False) + "\n"
            for r in (row(), row("E2", 0))).encode("utf-8")
        self.assertEqual(self.target.read_bytes(), expected)
        empty = self.root / "empty.jsonl"
        learning.upsert_rows([], str(empty))
        self.assertEqual(empty.read_bytes(), b"")

    def test_no_fixed_temp_line_left(self):
        source = (Path(__file__).resolve().parents[1]
                  / "learning.py").read_text(encoding="utf-8")
        found = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("learning.py", fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 42)


if __name__ == "__main__":
    unittest.main()
