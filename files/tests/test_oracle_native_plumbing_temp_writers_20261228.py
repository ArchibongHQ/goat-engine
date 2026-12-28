"""Frozen sidecar write must not follow a planted temp name.

Purpose: prove freeze_sidecar stores the frozen copy through an
exclusive temp inode, so a hardlink or symlink planted at the old
fixed .tmp name, or at the target itself, never truncates an
outside file, and the frozen bytes stay byte for byte equal.
Inputs: temporary folders with a source sidecar per test.
Outputs: assertions only.
Failure behaviour: a failed replace keeps the old target, removes
only its own temp, and re-raises.
"""

import hashlib
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixed_temp_census
import oracle_native_plumbing as plumbing

DATA = b'{"home": "caf\xc3\xa9", "legs": [1, 2]}\n'


class FreezeSidecarTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "sidecar.json"
        self.source.write_bytes(DATA)
        self.target = self.root / "frozen.json"

    def freeze(self):
        return plumbing.freeze_sidecar(
            str(self.source), str(self.target))

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.root / "frozen.json.tmp")
        proof = self.freeze()
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(self.target.read_bytes(), DATA)
        self.assertTrue(proof["equal"])

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        self.freeze()
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.target.read_bytes(), DATA)

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_bytes(b"old")
        os.chmod(self.target, 0o4751)
        self.freeze()
        self.assertEqual(
            stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)

    def test_new_file_mode_0644(self):
        self.freeze()
        self.assertEqual(
            stat.S_IMODE(os.lstat(self.target).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.target.write_bytes(b"old")
        with mock.patch.object(plumbing.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                self.freeze()
        self.assertEqual(self.target.read_bytes(), b"old")
        names = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(names, ["frozen.json", "sidecar.json"])

    def test_bytes_exact_and_hash_proof(self):
        proof = self.freeze()
        self.assertEqual(self.target.read_bytes(), DATA)
        digest = hashlib.sha256(DATA).hexdigest()
        self.assertEqual(proof["sha256"], digest)
        self.assertEqual(proof["frozen_sha256"], digest)
        self.assertEqual(proof["bytes"], len(DATA))

    def test_no_fixed_temp_line_left(self):
        source = (Path(__file__).resolve().parents[1]
                  / "oracle_native_plumbing.py").read_text(
                      encoding="utf-8")
        found = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("oracle_native_plumbing.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(
            sum(fixed_temp_census.FROZEN_COUNTS.values()), 36)


if __name__ == "__main__":
    unittest.main()
