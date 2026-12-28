"""Fallback queue write must not follow a planted name.

Purpose: prove run_preview_pass stores the fallback queue through an
exclusive temp inode, so a hardlink or symlink planted at the old
fixed .tmp name, or at the queue target itself, never truncates an
outside file, and the written JSON bytes stay exactly as before.
Inputs: a temporary folder per test and one fixture with no search
function, so no network call runs and only the writer is exercised.
Outputs: assertions only.
Failure behaviour: a failed replace keeps the old target, removes
only its own temp, and re-raises under the existing contract.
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
import preview_search as ps

FIXTURE = {"eventId": "sr:match:1", "query": "Köln vs Away preview"}


class FallbackQueueTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / "run"
        self.work.mkdir()
        self.target = self.work / "fallback_queue.json"

    def run_pass(self):
        return ps.run_preview_pass(
            [dict(FIXTURE)], fallback_queue_path=str(self.target))

    def expected_bytes(self):
        queue = [{"eventId": "sr:match:1",
                  "query": "Köln vs Away preview",
                  "reason": "preflight-insufficient-credits"}]
        return json.dumps(queue, indent=1).encode("utf-8")

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, str(self.target) + ".tmp")
        self.run_pass()
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        old_umask = os.umask(0o077)
        try:
            self.run_pass()
        finally:
            os.umask(old_umask)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())
        mode = stat.S_IMODE(os.lstat(self.target).st_mode)
        self.assertEqual(mode, 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_text("old", encoding="utf-8")
        os.chmod(self.target, 0o4640)
        self.run_pass()
        st_mode = os.lstat(self.target).st_mode
        self.assertEqual(stat.S_IMODE(st_mode), 0o640)
        self.assertEqual(st_mode & 0o7000, 0)
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_new_file_mode_is_0644(self):
        old_umask = os.umask(0o077)
        try:
            self.run_pass()
        finally:
            os.umask(old_umask)
        mode = stat.S_IMODE(os.lstat(self.target).st_mode)
        self.assertEqual(mode, 0o644)
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_failed_replace_keeps_old_and_reraises(self):
        self.target.write_text("old", encoding="utf-8")
        with mock.patch.object(ps.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                self.run_pass()
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old")
        leftovers = sorted(p.name for p in self.work.iterdir())
        self.assertEqual(leftovers, [self.target.name])

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = Path(ps.__file__).read_text(encoding="utf-8")
        lines = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(lines, [])
        self.assertNotIn("preview_search.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 30)


if __name__ == "__main__":
    unittest.main()
