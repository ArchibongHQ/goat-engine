#!/usr/bin/env python3
"""Lane 5625: message file writes use exclusive temp inodes.

The message file write must never be written through a name planted
at the old fixed temp path, a symlink target must be replaced rather
than followed, existing permissions must survive with special bits
masked, a new file must land 0o644, and a failed replace must keep
the old target, clean only its own temp, and re-raise.
"""
import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fixed_temp_census as census
import send_feeling_lucky

_MODULE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "send_feeling_lucky.py")
_SLIP = {"date": "2026-12-28", "legs": [], "excluded": {}}


class TestSendFeelingLuckyTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.run_dir = os.path.join(self.root, "run")
        self.out_dir = os.path.join(self.root, "out")
        os.makedirs(self.run_dir)
        os.makedirs(self.out_dir)
        with open(os.path.join(self.run_dir, "feeling_lucky.json"),
                  "w", encoding="utf-8") as f:
            json.dump(_SLIP, f)
        self.target = os.path.join(self.out_dir, "feeling_lucky_message.txt")
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def _expected(self):
        msg = send_feeling_lucky.build_message(_SLIP, None)
        return (msg + "\n").encode("utf-8")

    def _run_main(self):
        argv = ["send_feeling_lucky.py", "--run-dir", self.run_dir,
                "--out-dir", self.out_dir]
        with mock.patch.object(sys, "argv", argv):
            with contextlib.redirect_stdout(io.StringIO()):
                return send_feeling_lucky.main()

    def test_planted_hardlink_at_fixed_temp_name_untouched(self):
        victim = os.path.join(self.root, "victim")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("victim")
        os.link(victim, self.target + ".tmp")
        self.assertEqual(self._run_main(), 0)
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "victim")
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), self._expected())

    def test_symlink_target_replaced_not_followed_mode_0644(self):
        victim = os.path.join(self.root, "victim.txt")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("before")
        os.symlink(victim, self.target)
        self.assertEqual(self._run_main(), 0)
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
        self.assertEqual(self._run_main(), 0)
        self.assertEqual(self._mode(self.target), 0o751)

    def test_new_file_mode_0644_under_restrictive_umask(self):
        self.assertEqual(self._run_main(), 0)
        self.assertEqual(self._mode(self.target), 0o644)
        self.assertEqual(sorted(os.listdir(self.out_dir)),
                         ["feeling_lucky_message.txt"])

    def test_failed_replace_keeps_old_target_cleans_own_temp_reraises(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("before")

        def refused_replace(src, dst):
            raise OSError("replace refused")

        with mock.patch.object(send_feeling_lucky.os, "replace",
                               refused_replace):
            with self.assertRaises(OSError):
                self._run_main()
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "before")
        self.assertEqual(sorted(os.listdir(self.out_dir)),
                         ["feeling_lucky_message.txt"])

    def test_census_ratchet(self):
        self.assertNotIn("send_feeling_lucky.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 18)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0],
                         "send_telegram.py")
        with open(_MODULE, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(
            [line for line in lines if census.is_fixed_temp_line(line)], [])


if __name__ == "__main__":
    unittest.main()
