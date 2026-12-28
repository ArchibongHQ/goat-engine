"""Inventory widening events rewrite must not follow a planted temp name.

Purpose: prove main stores events.json through an exclusive temp
inode, so a hardlink or symlink planted at the old fixed
events.json.tmp name, or at the target itself, never truncates an
outside file.
Inputs: temporary run folders built per test, widening stubbed out.
Outputs: assertions only.
Failure behaviour: a failed replace keeps the old target, removes
only its own temp, and re-raises.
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
import inventory_widening as widening


class InventoryWideningTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.target = self.root / "events.json"
        self.events = [{"eventId": "E1", "home": "caf\u00e9",
                        "away": "Away", "league": "L",
                        "odds": {"markets": []}}]
        self.target.write_text(
            json.dumps(self.events, ensure_ascii=False, indent=1),
            encoding="utf-8")

    def run_main(self):
        with mock.patch.object(widening, "widen_events",
                               return_value={"candidates": 0, "corners_probe": {}}):
            return widening.main([str(self.root)])

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.root / "events.json.tmp")
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(json.loads(self.target.read_text(encoding="utf-8")),
                         self.events)

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        self.target.unlink()
        os.symlink(outside, self.target)
        widening._write_events_atomic(str(self.target), b'{"a":1}')
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.target.read_bytes(), b'{"a":1}')

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_bytes(b"old")
        os.chmod(self.target, 0o4751)
        widening._write_events_atomic(str(self.target), b"new")
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)
        self.assertEqual(self.target.read_bytes(), b"new")

    def test_new_file_mode_0644(self):
        fresh = self.root / "fresh.json"
        widening._write_events_atomic(str(fresh), b"new")
        self.assertEqual(stat.S_IMODE(os.lstat(fresh).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.target.write_bytes(b"old")
        with mock.patch.object(widening.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                widening._write_events_atomic(str(self.target), b"new")
        self.assertEqual(self.target.read_bytes(), b"old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["events.json"])

    def test_events_bytes_exact_no_trailing_newline(self):
        self.assertEqual(self.run_main(), 0)
        expected = json.dumps(self.events, ensure_ascii=False,
                              indent=1).encode("utf-8")
        self.assertEqual(self.target.read_bytes(), expected)
        self.assertTrue((self.root / "inventory_coverage.json").exists())

    def test_no_fixed_temp_line_left(self):
        source = (Path(__file__).resolve().parents[1]
                  / "inventory_widening.py").read_text(encoding="utf-8")
        found = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("inventory_widening.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 43)


if __name__ == "__main__":
    unittest.main()
