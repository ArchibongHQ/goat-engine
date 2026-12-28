"""Hypothesis registry saves must not follow a planted fixed temp name.

Purpose: prove save stores its exact bytes through an exclusive temp
inode, so a hardlink or symlink planted at the old fixed registry
path plus .tmp name, or at the target itself, never truncates an
outside file.
Inputs: temporary folders built per test. Outputs: assertions only.
Failure behaviour: a failed replace keeps the old target, removes
only its own temp, and re-raises; save still creates the parent
folder, as it did before.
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
import hypothesis_registry as registry


class HypothesisRegistryTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.target = self.root / "hypothesis_registry.json"
        self.payload = {"hypotheses": [{"id": "H-1", "title": "caf\u00e9"}]}

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.root / "hypothesis_registry.json.tmp")
        registry.save(self.payload, str(self.target))
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(json.loads(self.target.read_text(encoding="utf-8")),
                         self.payload)

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        registry._write_registry_atomic(str(self.target), b'{"a":1}')
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.target.read_bytes(), b'{"a":1}')

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_bytes(b"old")
        os.chmod(self.target, 0o4751)
        registry._write_registry_atomic(str(self.target), b"new")
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)
        self.assertEqual(self.target.read_bytes(), b"new")

    def test_new_file_mode_0644(self):
        registry._write_registry_atomic(str(self.target), b"new")
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.target.write_bytes(b"old")
        with mock.patch.object(registry.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                registry._write_registry_atomic(str(self.target), b"new")
        self.assertEqual(self.target.read_bytes(), b"old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["hypothesis_registry.json"])

    def test_save_still_creates_parent_folder(self):
        nested = self.root / "karpathy-loop" / "hypothesis_registry.json"
        registry.save(self.payload, str(nested))
        self.assertEqual(json.loads(nested.read_text(encoding="utf-8")),
                         self.payload)

    def test_registry_bytes_exact_with_trailing_newline(self):
        registry.save(self.payload, str(self.target))
        raw = self.target.read_bytes()
        self.assertEqual(raw, (json.dumps(
            self.payload, indent=1, sort_keys=True) + "\n").encode("utf-8"))
        self.assertTrue(raw.endswith(b"\n"))

    def test_census_entry_removed(self):
        self.assertNotIn("hypothesis_registry.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 44)

    def test_no_fixed_temp_line_left(self):
        source = Path(registry.__file__).read_text(encoding="utf-8")
        fixed = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(fixed, [])


if __name__ == "__main__":
    unittest.main()
