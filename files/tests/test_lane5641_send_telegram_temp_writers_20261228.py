#!/usr/bin/env python3
"""Lane 5641: chat file writes use exclusive temp inodes.

The chat file write must never be written through a name planted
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
import send_telegram

_MODULE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "send_telegram.py")


class TestSendTelegramTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.folder = os.path.join(self.root, "hidden")
        self.target = os.path.join(self.folder, "telegram.json")
        patcher = mock.patch.object(send_telegram, "CHAT_FILE", self.target)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def _save(self):
        send_telegram.save_chat_id(12345, "user_name", "Ad\u00e1eze")

    def _expected(self):
        with open(self.target, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["chat_id"], 12345)
        self.assertEqual(data["username"], "user_name")
        self.assertEqual(data["first_name"], "Ad\u00e1eze")
        self.assertEqual(data["source"],
                         "getUpdates, most recent private message")
        self.assertIn("saved_at_utc", data)
        return json.dumps(data, indent=2).encode("utf-8")

    def test_planted_hardlink_at_fixed_temp_name_untouched(self):
        os.makedirs(self.folder)
        victim = os.path.join(self.root, "victim")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("victim")
        os.link(victim, self.target + ".tmp")
        self._save()
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "victim")
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), self._expected())

    def test_symlink_target_replaced_not_followed_mode_0644(self):
        os.makedirs(self.folder)
        victim = os.path.join(self.root, "victim.json")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("before")
        os.symlink(victim, self.target)
        self._save()
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "before")
        self.assertFalse(os.path.islink(self.target))
        self.assertEqual(self._mode(self.target), 0o644)
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), self._expected())

    def test_existing_mode_preserved_special_bits_masked(self):
        os.makedirs(self.folder)
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("before")
        os.chmod(self.target, 0o4751)
        self._save()
        self.assertEqual(self._mode(self.target), 0o751)

    def test_new_file_mode_0644_under_restrictive_umask(self):
        self._save()
        self.assertEqual(self._mode(self.target), 0o644)
        self.assertEqual(sorted(os.listdir(self.folder)), ["telegram.json"])
        with open(self.target, "rb") as f:
            raw = f.read()
        self.assertEqual(raw, self._expected())
        self.assertFalse(raw.endswith(b"\n"))

    def test_failed_replace_keeps_old_target_cleans_own_temp_reraises(self):
        os.makedirs(self.folder)
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("before")

        def refused_replace(src, dst):
            raise OSError("replace refused")

        with mock.patch.object(send_telegram.os, "replace",
                               refused_replace):
            with self.assertRaises(OSError):
                self._save()
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "before")
        self.assertEqual(sorted(os.listdir(self.folder)), ["telegram.json"])

    def test_census_ratchet(self):
        self.assertNotIn("send_telegram.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 17)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0], "shadow.py")
        with open(_MODULE, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(
            [line for line in lines if census.is_fixed_temp_line(line)], [])


if __name__ == "__main__":
    unittest.main()
