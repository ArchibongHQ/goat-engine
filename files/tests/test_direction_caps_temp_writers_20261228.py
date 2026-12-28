"""Lane 4924: direction caps writer must not follow planted links.

Purpose: record_direction_paired rewrote the paired pending jsonl
file through a fixed path plus .tmp name, so a planted hardlink or
symlink at that name truncated an outside file. The write now goes
through an exclusive mkstemp inode in the target folder plus
os.replace.

Inputs: temp folders with planted links, run through the real
record_direction_paired entry point. Outputs: assertions on the
outside file, bytes and modes, and the census ratchet. Failure
behaviour: any regression fails by name here.
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import direction_caps
import fixed_temp_census as census

FILES = Path(__file__).resolve().parents[1]
OUT_NAME = direction_caps.PAIRED_NAME
WITH_LEGS = [{"eventId": 1, "market": "1X2", "outcome": "Home",
              "specifier": None, "odds": 2.0}]
WITHOUT_LEGS = [{"eventId": 1, "market": "1X2", "outcome": "Away",
                 "specifier": None, "odds": 3.0}]


class DirectionCapsTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, with_legs=None):
        return direction_caps.record_direction_paired(
            str(self.root), "2026-12-28", "cat",
            WITH_LEGS if with_legs is None else with_legs,
            WITHOUT_LEGS)

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / OUT_NAME
        os.link(self.outside, str(target) + ".tmp")
        result = self.record()
        self.assertEqual(result["paired"], 1)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        rows = [json.loads(line) for line in
                target.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], "cat")

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / OUT_NAME
        self.outside.write_text(
            json.dumps({"date": "2026-12-27", "category": "old"})
            + "\n", encoding="utf-8")
        os.symlink(self.outside, target)
        self.record()
        self.assertIn('"old"',
                      self.outside.read_text(encoding="utf-8"))
        self.assertNotIn('"cat"',
                         self.outside.read_text(encoding="utf-8"))
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / OUT_NAME
        target.write_text("", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.record()
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / OUT_NAME
        self.record()
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted([OUT_NAME, "outside.txt"]))

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / OUT_NAME
        target.write_text("", encoding="utf-8")
        bad = [dict(WITH_LEGS[0], market=object())]
        with self.assertRaises(TypeError):
            self.record(with_legs=bad)
        self.assertEqual(target.read_text(encoding="utf-8"), "")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted([OUT_NAME, "outside.txt"]))

    def test_byte_format_unchanged(self):
        target = self.root / OUT_NAME
        self.record()
        row = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(
            target.read_bytes(),
            (json.dumps(row, sort_keys=True) + "\n").encode("utf-8"))

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = (FILES / "direction_caps.py").read_text(
            encoding="utf-8")
        for line in source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("direction_caps.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 59)


if __name__ == "__main__":
    unittest.main()
