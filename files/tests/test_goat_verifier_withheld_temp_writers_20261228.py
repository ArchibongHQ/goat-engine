"""Lane 5079: withheld event writer must not follow links.

Purpose: write_withheld_event wrote withheld_<date>.json through a
fixed path plus .tmp name, so a planted hardlink or symlink at that
name truncated an outside file. The write now goes through an
exclusive mkstemp inode in the target folder plus os.replace.

Inputs: temp folders with planted links and small event arguments.
Outputs: assertions on the outside file, bytes and modes, the
unserialisable refusal, and the census ratchet. Failure behaviour:
any regression fails by name here.
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixed_temp_census as census
from engine import goat_verifier_withheld as withheld

FILES = Path(__file__).resolve().parents[1]
DATE = "2026-12-28"


def write_event(run_dir, failing_codes=("D1",)):
    return withheld.write_withheld_event(
        str(run_dir), DATE, "main", list(failing_codes),
        "verdict.json")


class GoatVerifierWithheldTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.target = self.root / ("withheld_%s.json" % DATE)

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_tmp_is_untouched(self):
        os.link(self.outside, str(self.target) + ".tmp")
        path = write_event(self.root)
        self.assertEqual(path, str(self.target))
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        event = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(event["failing_checks"], ["D1"])
        self.assertEqual(event["event_type"], "WITHHELD")

    def test_symlink_at_target_is_replaced_not_followed(self):
        self.target.symlink_to(self.outside)
        write_event(self.root)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(self.target.is_symlink())
        event = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(event["date"], DATE)

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_text("old", encoding="utf-8")
        os.chmod(self.target, 0o4640)
        write_event(self.root)
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode),
                         0o640)

    def test_new_file_mode_is_0644(self):
        write_event(self.root)
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode),
                         0o644)

    def test_unserialisable_keeps_old_target_and_cleans_temp(self):
        self.target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            write_event(self.root, failing_codes=[object()])
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old")
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name.startswith(".goat-verifier-withheld-")]
        self.assertEqual(leftovers, [])

    def test_missing_folder_raises_and_creates_nothing(self):
        with self.assertRaises(OSError):
            write_event(self.root / "missing")
        self.assertFalse((self.root / "missing").exists())

    def test_byte_format_exact(self):
        write_event(self.root)
        raw = self.target.read_bytes()
        event = json.loads(raw.decode("utf-8"))
        self.assertEqual(
            raw,
            json.dumps(event, indent=1, sort_keys=True).encode("utf-8"))
        self.assertEqual(event["run_id"], "main")
        self.assertEqual(event["verdict_file"], "verdict.json")
        self.assertFalse(event["fixed"])
        self.assertEqual(event["fix_attempts"], [])

    def test_census_shrunk_and_no_fixed_temp_line(self):
        self.assertNotIn("engine/goat_verifier_withheld.py",
                         census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 50)
        source = (FILES / "engine" /
                  "goat_verifier_withheld.py").read_text(encoding="utf-8")
        fixed = [line for line in source.splitlines()
                 if census.is_fixed_temp_line(line)]
        self.assertEqual(fixed, [])


if __name__ == "__main__":
    unittest.main()
