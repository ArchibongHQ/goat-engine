"""Prep snapshot write must not follow a planted name.

Purpose: prove main() stores the snapshot document through an
exclusive temp inode, so a hardlink or symlink planted at the old
fixed .tmp name, or at the snapshot target itself, never truncates
an outside file, and the written JSON bytes stay exactly as before.
Inputs: a temporary run folder per test holding one early-pass
fixture, so no network call runs and only the writer is exercised.
Outputs: assertions only.
Failure behaviour: a failed replace keeps the old target, removes
only its own temp, and re-raises under the existing contract.
"""

import contextlib
import io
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
import prep_snapshot_odds as pso

FIXTURE = {
    "eventId": "sr:match:1",
    "ko": "2026-12-06T01:00:00Z",
    "league": "Test League",
    "home": "Köln",
    "away": "Away",
    "early_pass_window": True,
}
STAMP = "2026-12-28T00:00:00Z"


class MainTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / "run"
        self.work.mkdir()
        (self.work / "fixtures.json").write_text(
            json.dumps([FIXTURE]), encoding="utf-8")
        self.target = self.work / ("snapshot_odds_%s.json" % pso.DATE)

    def run_main(self):
        patches = [
            mock.patch.object(pso, "WORK", str(self.work)),
            mock.patch.object(
                pso, "ODDS_DIR", str(self.work / "raw" / "odds")),
            mock.patch.object(pso, "TS", lambda: STAMP),
            mock.patch.object(pso.time, "sleep", lambda seconds: None),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        with contextlib.redirect_stdout(io.StringIO()):
            pso.main()

    def expected_bytes(self):
        doc = {
            "preliminary": True,
            "date": pso.DATE,
            "generated_at_utc": STAMP,
            "note": "PRELIMINARY first odds snapshot (prep job). Final odds are "
                    "re-fetched by the 02:00 run's odds pass 1.",
            "fixtures_in_fixtures_json": 1,
            "totals": {"attempted": 0, "with_odds": 0, "zero_markets": 0,
                       "failed": 0, "bizCode_19411_exhausted": 0,
                       "skipped_early_pass_window": 1},
            "failures": [],
            "rows": [{"eventId": "sr:match:1",
                      "ko": "2026-12-06T01:00:00Z",
                      "league": "Test League",
                      "home": "Köln",
                      "away": "Away",
                      "skipped": "early_pass_window"}],
        }
        text = json.dumps(doc, ensure_ascii=False, indent=1)
        return text.encode("utf-8")

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, str(self.target) + ".tmp")
        self.run_main()
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        old_umask = os.umask(0o077)
        try:
            self.run_main()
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
        self.run_main()
        st_mode = os.lstat(self.target).st_mode
        self.assertEqual(stat.S_IMODE(st_mode), 0o640)
        self.assertEqual(st_mode & 0o7000, 0)
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_new_file_mode_is_0644(self):
        old_umask = os.umask(0o077)
        try:
            self.run_main()
        finally:
            os.umask(old_umask)
        mode = stat.S_IMODE(os.lstat(self.target).st_mode)
        self.assertEqual(mode, 0o644)
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_failed_replace_keeps_old_and_reraises(self):
        self.target.write_text("old", encoding="utf-8")
        with mock.patch.object(pso.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                self.run_main()
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old")
        leftovers = sorted(p.name for p in self.work.iterdir())
        self.assertEqual(
            leftovers,
            ["fixtures.json", "raw", self.target.name])

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = Path(pso.__file__).read_text(encoding="utf-8")
        lines = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(lines, [])
        self.assertNotIn("prep_snapshot_odds.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 31)


if __name__ == "__main__":
    unittest.main()
