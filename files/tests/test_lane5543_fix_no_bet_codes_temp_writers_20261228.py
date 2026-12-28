#!/usr/bin/env python3
"""Lane 5543: fix no bet codes writes use exclusive temp inodes.

The verdicts.json write must never be written through a name planted
at the old fixed temp path, a symlink target must be replaced rather
than followed, existing permissions must survive with special bits
masked, a new file must land 0o644, and a failed replace must keep
the old target, clean only its own temp, and re-raise.
"""
import importlib.util
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fixed_temp_census as census

_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "run-archive", "fix_no_bet_codes.py")
_spec = importlib.util.spec_from_file_location("fix_no_bet_codes", _SCRIPT)
fnbc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fnbc)


class TestFixNoBetCodesTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.target = os.path.join(self.root, "verdicts.json")
        self.data = {"verdicts": [{"eventId": "e0", "note": "café"}]}
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def _expected(self, data=None):
        return json.dumps(
            self.data if data is None else data, indent=2).encode("utf-8")

    def _write_run_folder(self):
        items = [{"eventId": "e%d" % i} for i in range(720)]
        items[0]["no_bet_reason_code"] = "data_void"
        items[0]["rationale"] = "old"
        with open(self.target, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=2)
        summary = os.path.join(self.root, "rebuild_events_odds_summary.json")
        with open(summary, "w", encoding="utf-8") as f:
            json.dump({"genuine_empty_markets": ["e0"]}, f)
        fnbc.VERDICTS = self.target
        fnbc.SUMMARY = summary
        expected = [dict(item) for item in items]
        expected[0]["no_bet_reason_code"] = "no_markets"
        expected[0]["rationale"] = (
            "Bookie returned no markets for this fixture "
            "(verified S4 response with an empty markets list); no bet.")
        return expected

    def test_planted_hardlink_at_fixed_temp_name_untouched(self):
        expected = self._write_run_folder()
        victim = os.path.join(self.root, "victim")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("victim")
        os.link(victim, self.target + ".tmp")
        self.assertEqual(fnbc.main(), 0)
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "victim")
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), self._expected(expected))

    def test_symlink_target_replaced_not_followed_mode_0644(self):
        victim = os.path.join(self.root, "victim.json")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("before")
        os.symlink(victim, self.target)
        fnbc._atomic_write_json(self.target, self.data)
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
        fnbc._atomic_write_json(self.target, self.data)
        self.assertEqual(self._mode(self.target), 0o751)

    def test_new_file_mode_0644_under_restrictive_umask(self):
        fnbc._atomic_write_json(self.target, self.data)
        self.assertEqual(self._mode(self.target), 0o644)
        self.assertEqual(sorted(os.listdir(self.root)), ["verdicts.json"])

    def test_failed_replace_keeps_old_target_cleans_own_temp_reraises(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("before")

        def refused_replace(src, dst):
            raise OSError("replace refused")

        with mock.patch.object(fnbc.os, "replace", refused_replace):
            with self.assertRaises(OSError):
                fnbc._atomic_write_json(self.target, self.data)
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "before")
        self.assertEqual(sorted(os.listdir(self.root)), ["verdicts.json"])

    def test_census_ratchet(self):
        self.assertNotIn("run-archive/fix_no_bet_codes.py",
                         census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 21)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0], "scored_share.py")
        with open(_SCRIPT, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(
            [line for line in lines if census.is_fixed_temp_line(line)], [])


if __name__ == "__main__":
    unittest.main()
