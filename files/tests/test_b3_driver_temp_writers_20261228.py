"""Lane 5052: b3 driver report writer must not follow links.

Purpose: _atomic_json wrote driver reports through a fixed path
plus .tmp name, so a planted hardlink or symlink at that name
truncated an outside file. The write now goes through an exclusive
mkstemp inode in the target folder plus os.replace.

Inputs: temp folders with planted links and small report dicts.
Outputs: assertions on the outside file, bytes and modes, and the
census ratchet. Failure behaviour: any regression fails by name
here.
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixed_temp_census as census
from engine import b3_driver

FILES = Path(__file__).resolve().parents[1]


class B3DriverTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_tmp_is_untouched(self):
        out = self.root / "b3_driver_report_2026-12-28_daily.json"
        os.link(self.outside, str(out) + ".tmp")
        b3_driver._atomic_json(str(out), {"verdict": "PASS"})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")),
                         {"verdict": "PASS"})

    def test_symlink_at_target_is_replaced_not_followed(self):
        out = self.root / "b3_driver_report_2026-12-28_daily.json"
        out.symlink_to(self.outside)
        b3_driver._atomic_json(str(out), {"verdict": "PASS"})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(out.is_symlink())
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")),
                         {"verdict": "PASS"})

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "report.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4640)
        b3_driver._atomic_json(str(target), {"a": 1})
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o640)

    def test_new_file_mode_is_0644(self):
        target = self.root / "report.json"
        b3_driver._atomic_json(str(target), {"a": 1})
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o644)

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "report.json"
        target.write_text("old", encoding="utf-8")
        circular = {}
        circular["self"] = circular
        with self.assertRaises(ValueError):
            b3_driver._atomic_json(str(target), circular)
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name.startswith(".b3-driver-")]
        self.assertEqual(leftovers, [])

    def test_missing_folder_raises_and_creates_nothing(self):
        target = self.root / "missing" / "report.json"
        with self.assertRaises(OSError):
            b3_driver._atomic_json(str(target), {"a": 1})
        self.assertFalse((self.root / "missing").exists())

    def test_byte_format_exact_with_default_str(self):
        target = self.root / "report.json"
        data = {"name": "Café FC", "day": date(2026, 12, 28)}
        b3_driver._atomic_json(str(target), data)
        self.assertEqual(
            target.read_bytes(),
            json.dumps(data, indent=2, default=str).encode("utf-8"))

    def test_census_shrunk_and_no_fixed_temp_line(self):
        self.assertNotIn("engine/b3_driver.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 52)
        source = (FILES / "engine" / "b3_driver.py").read_text(
            encoding="utf-8")
        fixed = [line for line in source.splitlines()
                 if census.is_fixed_temp_line(line)]
        self.assertEqual(fixed, [])


if __name__ == "__main__":
    unittest.main()
