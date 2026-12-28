#!/usr/bin/env python3
"""Lane 5762: sidecar writes use exclusive temp inodes.

The sidecar snapshot and hash writes must never be written through a
name planted at the old fixed temp path, a symlink target must be
replaced rather than followed, existing permissions must survive
with special bits masked, a new file must land 0o644, and a failed
replace must keep the old target, clean only its own temp, and
re-raise so archive_sidecar keeps returning ok False.
"""
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fixed_temp_census as census
import sidecar_archive

_MODULE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "sidecar_archive.py")


class TestSidecarArchiveTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.folder = os.path.join(self.root, "sidecar")
        os.makedirs(self.folder)
        self.target = os.path.join(self.folder, "fixtures.json.gz")
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def _write(self, data=b"snapshot-bytes"):
        sidecar_archive._atomic_write_bytes(self.target, data)

    def test_planted_hardlink_at_fixed_temp_name_untouched(self):
        victim = os.path.join(self.root, "victim.bin")
        with open(victim, "wb") as f:
            f.write(b"victim")
        os.link(victim, self.target + ".tmp")
        self._write()
        with open(victim, "rb") as f:
            self.assertEqual(f.read(), b"victim")
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), b"snapshot-bytes")

    def test_symlink_target_replaced_not_followed(self):
        victim = os.path.join(self.root, "victim.bin")
        with open(victim, "wb") as f:
            f.write(b"victim")
        os.symlink(victim, self.target)
        self._write()
        self.assertFalse(os.path.islink(self.target))
        with open(victim, "rb") as f:
            self.assertEqual(f.read(), b"victim")
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), b"snapshot-bytes")
        self.assertEqual(self._mode(self.target), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        with open(self.target, "wb") as f:
            f.write(b"old")
        os.chmod(self.target, 0o4751)
        self._write()
        self.assertEqual(self._mode(self.target), 0o751)

    def test_new_file_mode_and_bytes_exact(self):
        data = b"\x00\xff\xfe binary \xc3\xa1 bytes\n"
        self._write(data)
        self.assertEqual(self._mode(self.target), 0o644)
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), data)

    def test_failed_replace_keeps_old_cleans_own_temp_reraises(self):
        with open(self.target, "wb") as f:
            f.write(b"old")
        with mock.patch.object(sidecar_archive.os, "replace",
                               side_effect=OSError("replace refused")):
            with self.assertRaises(OSError):
                self._write()
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), b"old")
        self.assertEqual(sorted(os.listdir(self.folder)),
                         ["fixtures.json.gz"])

    def test_archive_failure_contract_and_census_ratchet(self):
        source = os.path.join(self.root, "fixtures.json")
        with open(source, "wb") as f:
            f.write(b"{}")
        with mock.patch.object(sidecar_archive, "_atomic_write_bytes",
                               side_effect=OSError("disk refused")):
            result = sidecar_archive.archive_sidecar(source, self.root)
        self.assertFalse(result["ok"])
        self.assertIn("disk refused", result["error"])
        self.assertNotIn("sidecar_archive.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 14)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0],
                         "stage_early_board.py")
        with open(_MODULE, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertFalse(any(census.is_fixed_temp_line(line)
                             for line in lines))


if __name__ == "__main__":
    unittest.main()
