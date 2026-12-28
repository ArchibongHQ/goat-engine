#!/usr/bin/env python3
"""Lane 5527: rss news writes use exclusive temp inodes.

The rss news JSON write must never be written through a name planted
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
import rss_news as rn


class TestRssNewsTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.target = os.path.join(self.root, "rss_news_2026-12-28.json")
        self.data = {"teams": {"Café FC": [{"title": "naïve café"}]}}
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def _expected(self):
        return json.dumps(
            self.data, ensure_ascii=False, indent=1).encode("utf-8")

    def test_planted_hardlink_at_fixed_temp_name_untouched(self):
        victim = os.path.join(self.root, "victim")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("victim")
        os.link(victim, self.target + ".tmp")
        rn._atomic_write(self.target, self.data)
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "victim")
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), self._expected())

    def test_symlink_target_replaced_not_followed_mode_0644(self):
        victim = os.path.join(self.root, "victim.json")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("before")
        os.symlink(victim, self.target)
        rn._atomic_write(self.target, self.data)
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "before")
        self.assertFalse(os.path.islink(self.target))
        self.assertEqual(self._mode(self.target), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("before")
        os.chmod(self.target, 0o4751)
        rn._atomic_write(self.target, self.data)
        self.assertEqual(self._mode(self.target), 0o751)

    def test_new_file_mode_0644_under_restrictive_umask(self):
        rn._atomic_write(self.target, self.data)
        self.assertEqual(self._mode(self.target), 0o644)
        self.assertEqual(sorted(os.listdir(self.root)),
                         ["rss_news_2026-12-28.json"])

    def test_failed_replace_keeps_old_target_cleans_own_temp_reraises(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("before")

        def refused_replace(src, dst):
            raise OSError("replace refused")

        with mock.patch.object(rn.os, "replace", refused_replace):
            with self.assertRaises(OSError):
                rn._atomic_write(self.target, self.data)
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "before")
        self.assertEqual(sorted(os.listdir(self.root)),
                         ["rss_news_2026-12-28.json"])

    def test_census_ratchet(self):
        self.assertNotIn("rss_news.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 22)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0],
                         "run-archive/fix_no_bet_codes.py")
        with open(rn.__file__, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(
            [line for line in lines if census.is_fixed_temp_line(line)], [])


if __name__ == "__main__":
    unittest.main()
