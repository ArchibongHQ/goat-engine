"""Producer health write must not follow a planted name.

Purpose: prove main() stores producer_health.json through an
exclusive temp inode, so a hardlink or symlink planted at the old
fixed .tmp name, or at the target itself, never truncates an
outside file, and the written JSON bytes stay exactly as before.
Inputs: a temporary folder per test and a fixed report standing in
for build_report, so only the writer is exercised.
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
import producer_health as ph

REPORT = {"kind": "producer_health", "date": "2026-12-28",
          "note": "Köln", "sources": [], "dead_sources": []}


class ProducerHealthTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / "run"
        self.work.mkdir()
        self.target = self.work / "producer_health.json"

    def run_main(self):
        with mock.patch.object(ph, "build_report",
                               return_value=dict(REPORT)):
            return ph.main([str(self.work), "--date", "2026-12-28"])

    def expected_bytes(self):
        text = json.dumps(REPORT, indent=1, sort_keys=True) + "\n"
        return text.encode("utf-8")

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, str(self.target) + ".tmp")
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        old_umask = os.umask(0o077)
        try:
            self.assertEqual(self.run_main(), 0)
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
        self.assertEqual(self.run_main(), 0)
        st_mode = os.lstat(self.target).st_mode
        self.assertEqual(stat.S_IMODE(st_mode), 0o640)
        self.assertEqual(st_mode & 0o7000, 0)
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_new_file_mode_is_0644(self):
        old_umask = os.umask(0o077)
        try:
            self.assertEqual(self.run_main(), 0)
        finally:
            os.umask(old_umask)
        mode = stat.S_IMODE(os.lstat(self.target).st_mode)
        self.assertEqual(mode, 0o644)
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_failed_replace_keeps_old_and_reraises(self):
        self.target.write_text("old", encoding="utf-8")
        with mock.patch.object(ph.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                self.run_main()
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old")
        leftovers = sorted(p.name for p in self.work.iterdir())
        self.assertEqual(leftovers, [self.target.name])

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = Path(ph.__file__).read_text(encoding="utf-8")
        lines = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(lines, [])
        self.assertNotIn("producer_health.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 29)


if __name__ == "__main__":
    unittest.main()
