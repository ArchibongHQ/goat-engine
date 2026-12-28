"""Prune journal aliases write must not follow a planted name.

Purpose: prove main() stores the pruned booking journal through an
exclusive temp inode, so a hardlink or symlink planted at the old
fixed .tmp name, or at the journal itself, never truncates an
outside file, and the written JSON bytes stay exactly as before.
Inputs: a temporary folder per test and a small journal with one
display-name entry and one stale alias sharing a code, using the
real slips config beside the script.
Outputs: assertions only.
Failure behaviour: a failed replace keeps the old journal, removes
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
import prune_journal_aliases as pja

JOURNAL = {"slips": {
    "Corners 10": {"code": "ABC123", "note": "Köln"},
    "corners_10": {"code": "ABC123"},
}}
PRUNED = {"slips": {
    "Corners 10": {"code": "ABC123", "note": "Köln"},
}}
CONFIG = str(Path(__file__).resolve().parents[1] / "slips_config.json")


class PruneJournalAliasesTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / "run"
        self.work.mkdir()
        self.journal = self.work / "booking_journal.json"
        self.write_journal()

    def write_journal(self):
        self.journal.write_text(json.dumps(JOURNAL), encoding="utf-8")

    def run_main(self, journal=None):
        return pja.main([str(journal or self.journal),
                         "--config", CONFIG])

    def expected_bytes(self):
        return json.dumps(PRUNED, indent=2).encode("utf-8")

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, str(self.journal) + ".tmp")
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(self.journal.read_bytes(), self.expected_bytes())
        backup = Path(str(self.journal) + ".pre-d77-prune.bak")
        self.assertTrue(backup.exists())

    def test_symlink_at_journal_replaced_not_followed(self):
        outside = self.root / "outside.json"
        outside.write_text(json.dumps(JOURNAL), encoding="utf-8")
        self.journal.unlink()
        os.symlink(outside, self.journal)
        old_umask = os.umask(0o077)
        try:
            self.assertEqual(self.run_main(), 0)
        finally:
            os.umask(old_umask)
        self.assertEqual(outside.read_text(encoding="utf-8"),
                         json.dumps(JOURNAL))
        self.assertFalse(self.journal.is_symlink())
        self.assertEqual(self.journal.read_bytes(), self.expected_bytes())
        mode = stat.S_IMODE(os.lstat(self.journal).st_mode)
        self.assertEqual(mode, 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        os.chmod(self.journal, 0o4640)
        self.assertEqual(self.run_main(), 0)
        st_mode = os.lstat(self.journal).st_mode
        self.assertEqual(stat.S_IMODE(st_mode), 0o640)
        self.assertEqual(st_mode & 0o7000, 0)
        self.assertEqual(self.journal.read_bytes(), self.expected_bytes())

    def test_bare_filename_journal_in_current_folder(self):
        os.chmod(self.journal, 0o640)
        old_cwd = os.getcwd()
        os.chdir(self.work)
        try:
            self.assertEqual(self.run_main("booking_journal.json"), 0)
        finally:
            os.chdir(old_cwd)
        self.assertEqual(self.journal.read_bytes(), self.expected_bytes())
        mode = stat.S_IMODE(os.lstat(self.journal).st_mode)
        self.assertEqual(mode, 0o640)
        leftovers = sorted(p.name for p in self.work.iterdir())
        self.assertEqual(leftovers, ["booking_journal.json",
                                     "booking_journal.json"
                                     ".pre-d77-prune.bak"])

    def test_failed_replace_keeps_old_and_reraises(self):
        before = self.journal.read_bytes()
        with mock.patch.object(pja.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                self.run_main()
        self.assertEqual(self.journal.read_bytes(), before)
        leftovers = sorted(p.name for p in self.work.iterdir())
        self.assertEqual(leftovers, ["booking_journal.json",
                                     "booking_journal.json"
                                     ".pre-d77-prune.bak"])

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = Path(pja.__file__).read_text(encoding="utf-8")
        lines = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(lines, [])
        self.assertNotIn("prune_journal_aliases.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 28)


if __name__ == "__main__":
    unittest.main()
