#!/usr/bin/env python3
"""Lane 5661: flags file writes use exclusive temp inodes.

The flags file write must never be written through a name planted
at the old fixed temp path, a symlink target must be replaced rather
than followed, existing permissions must survive with special bits
masked, a new file must land 0o644, and a failed replace must keep
the old target, clean only its own temp, and re-raise.
"""
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fixed_temp_census as census
import shadow

_MODULE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "shadow.py")


class TestShadowTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.folder = os.path.join(self.root, "flags")
        os.makedirs(self.folder)
        self.target = os.path.join(self.folder, "flags.json")
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def _write(self):
        flags = shadow.default_flags()
        flags["corners"] = shadow.FLAG_SHADOW
        return shadow.write_flags(self.target, flags, by="Ad\u00e1eze",
                                  reason="kill switch drill")

    def _expected(self):
        with open(self.target, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["updated_by"], "Ad\u00e1eze")
        self.assertEqual(data["reason"], "kill switch drill")
        self.assertEqual(data["flags"]["corners"], shadow.FLAG_SHADOW)
        self.assertEqual(list(data["flags"]), sorted(data["flags"]))
        self.assertIn("updated_at_utc", data)
        return (json.dumps(data, indent=2) + "\n").encode("utf-8")

    def test_planted_hardlink_at_fixed_temp_name_untouched(self):
        victim = os.path.join(self.root, "victim")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("victim")
        os.link(victim, self.target + ".tmp")
        self._write()
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "victim")
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), self._expected())

    def test_symlink_target_replaced_not_followed_mode_0644(self):
        victim = os.path.join(self.root, "victim.json")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("before")
        os.symlink(victim, self.target)
        self._write()
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "before")
        self.assertFalse(os.path.islink(self.target))
        self.assertEqual(self._mode(self.target), 0o644)
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), self._expected())

    def test_existing_mode_preserved_special_bits_masked(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("before")
        os.chmod(self.target, 0o4751)
        self._write()
        self.assertEqual(self._mode(self.target), 0o751)

    def test_new_file_mode_0644_under_restrictive_umask(self):
        with self.assertRaises(shadow.ShadowError):
            shadow.write_flags(self.target, shadow.default_flags())
        self.assertFalse(os.path.exists(self.target))
        payload = self._write()
        self.assertEqual(payload["flags"]["corners"], shadow.FLAG_SHADOW)
        self.assertEqual(self._mode(self.target), 0o644)
        self.assertEqual(sorted(os.listdir(self.folder)), ["flags.json"])
        with open(self.target, "rb") as f:
            raw = f.read()
        self.assertEqual(raw, self._expected())
        self.assertTrue(raw.endswith(b"\n"))
        self.assertFalse(raw.endswith(b"\n\n"))

    def test_failed_replace_keeps_old_target_cleans_own_temp_reraises(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("before")

        def refused_replace(src, dst):
            raise OSError("replace refused")

        with mock.patch.object(shadow.os, "replace", refused_replace):
            with self.assertRaises(OSError):
                self._write()
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "before")
        self.assertEqual(sorted(os.listdir(self.folder)), ["flags.json"])

    def test_census_ratchet(self):
        self.assertNotIn("shadow.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 16)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0], "sharp_closing.py")
        with open(_MODULE, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(
            [line for line in lines if census.is_fixed_temp_line(line)], [])


if __name__ == "__main__":
    unittest.main()
