"""Held Arbiter binding writes must not follow a planted fixed temp name.

Purpose: prove the two-stage binding writer stores its exact bytes
through an exclusive temp inode, so a hardlink or symlink planted at
the old fixed binding path plus .tmp name, or at the target itself,
never truncates an outside file.
Inputs: temporary folders built per test. Outputs: assertions only.
Failure behaviour: a failed replace keeps the old target, removes
only its own temp, and re-raises; a missing folder raises and
creates nothing.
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
import held_arbiter_reflection as held


class HeldBindingTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.canonical = self.root / "canonical"
        self.held_output = self.root / "held"
        self.canonical.mkdir()
        self.held_output.mkdir()
        self.target = self.held_output / "binding.json"

    def write_binding(self):
        return held._write_binding_two_stage(
            self.target, {}, self.canonical, {}, self.held_output)

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.held_output / "binding.json.tmp")
        stored = self.write_binding()
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(stored["codes"], [])
        self.assertEqual(stored["code_count"], 0)

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        held._write_binding_atomic(self.target, b'{"a":1}')
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.target.read_bytes(), b'{"a":1}')

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_bytes(b"old")
        os.chmod(self.target, 0o4751)
        held._write_binding_atomic(self.target, b"new")
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)
        self.assertEqual(self.target.read_bytes(), b"new")

    def test_new_file_mode_0644(self):
        held._write_binding_atomic(self.target, b"new")
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.target.write_bytes(b"old")
        with mock.patch.object(held.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                held._write_binding_atomic(self.target, b"new")
        self.assertEqual(self.target.read_bytes(), b"old")
        self.assertEqual(sorted(p.name for p in self.held_output.iterdir()),
                         ["binding.json"])

    def test_missing_folder_raises_and_creates_nothing(self):
        missing = self.root / "missing" / "binding.json"
        with self.assertRaises(OSError):
            held._write_binding_atomic(missing, b"new")
        self.assertFalse((self.root / "missing").exists())

    def test_binding_bytes_exact_no_trailing_newline(self):
        stored = self.write_binding()
        raw = self.target.read_bytes()
        self.assertEqual(raw, json.dumps(
            stored, sort_keys=True, separators=(",", ":")).encode())
        self.assertFalse(raw.endswith(b"\n"))

    def test_census_entry_removed(self):
        self.assertNotIn("held_arbiter_reflection.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 45)

    def test_no_fixed_temp_line_left(self):
        source = Path(held.__file__).read_text(encoding="utf-8")
        fixed = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(fixed, [])


if __name__ == "__main__":
    unittest.main()
