#!/usr/bin/env python3
"""Lane 5484: rebook booking writes use exclusive temp inodes.

The merged booking record must never be written through a name planted
at the old fixed temp path, a symlink target must be replaced rather
than followed, existing permissions must survive with special bits
masked, a replaced link must land 0o644, and a failed replace must
keep the old booking file, clean only its own temp, and re-raise.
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
import rebook_commit as rc

DATE = "2026-12-28"
BOOKING_NAME = "booking_%s.json" % DATE


class TestRebookCommitTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.run = os.path.join(self.root, DATE)
        os.makedirs(self.run)
        self.booking_path = os.path.join(self.run, BOOKING_NAME)
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def _seed(self, booking_path=None):
        # Codes agree, but the drop summary is stale, so
        # reconcile_booking() rewrites the booking record in place.
        with open(os.path.join(self.run, "codes.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"date": DATE,
                       "codes": {"Lottery ticket": "ABC123"}}, f)
        booking = {
            "date": DATE,
            "note": "café record",
            "slips": {"Lottery ticket": {
                "code": "ABC123", "booked": 3, "requested": 3,
                "category": "lottery_ticket", "booked_legs": [],
                "unmatched": []}},
            "drops": [],
            "drop_summary": {"instances": 5},
        }
        with open(booking_path or self.booking_path, "w",
                  encoding="utf-8") as f:
            json.dump(booking, f)
        return booking

    def _expected(self, booking):
        expected = dict(booking)
        expected["drops"] = []
        expected["drop_summary"] = {
            "unique_tuples": 0, "instances": 0, "fixtures": 0,
            "mint_instances": 0, "by_reason": {}}
        return expected

    def test_planted_hardlink_at_fixed_temp_name_untouched(self):
        booking = self._seed()
        victim = os.path.join(self.root, "victim")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("victim")
        os.link(victim, self.booking_path + ".tmp")
        self.assertEqual(rc.reconcile_booking(self.run, DATE), [])
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), "victim")
        with open(self.booking_path, "rb") as f:
            self.assertEqual(
                f.read(),
                json.dumps(self._expected(booking),
                           indent=1).encode("utf-8"))

    def test_symlink_target_replaced_not_followed_mode_0644(self):
        victim = os.path.join(self.root, "victim.json")
        self._seed(booking_path=victim)
        with open(victim, encoding="utf-8") as f:
            before = f.read()
        os.symlink(victim, self.booking_path)
        self.assertEqual(rc.reconcile_booking(self.run, DATE), [])
        with open(victim, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)
        self.assertFalse(os.path.islink(self.booking_path))
        self.assertEqual(self._mode(self.booking_path), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        self._seed()
        os.chmod(self.booking_path, 0o4751)
        self.assertEqual(rc.reconcile_booking(self.run, DATE), [])
        self.assertEqual(self._mode(self.booking_path), 0o751)

    def test_replaced_link_mode_0644_under_restrictive_umask(self):
        victim = os.path.join(self.root, "victim.json")
        self._seed(booking_path=victim)
        os.symlink(victim, self.booking_path)
        self.assertEqual(rc.reconcile_booking(self.run, DATE), [])
        self.assertEqual(self._mode(self.booking_path), 0o644)
        self.assertEqual(sorted(os.listdir(self.run)),
                         [BOOKING_NAME, "codes.json"])

    def test_failed_replace_keeps_old_target_cleans_own_temp_reraises(self):
        self._seed()
        with open(self.booking_path, encoding="utf-8") as f:
            before = f.read()

        def refused_replace(src, dst):
            raise OSError("replace refused")

        with mock.patch.object(rc.os, "replace", refused_replace):
            with self.assertRaises(OSError):
                rc.reconcile_booking(self.run, DATE)
        with open(self.booking_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(sorted(os.listdir(self.run)),
                         [BOOKING_NAME, "codes.json"])

    def test_census_ratchet(self):
        self.assertNotIn("rebook_commit.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 26)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0],
                         "recut_early_board.py")
        with open(rc.__file__, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(
            [line for line in lines if census.is_fixed_temp_line(line)], [])


if __name__ == "__main__":
    unittest.main()
