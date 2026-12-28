"""Lane 5069: swap log writer must not follow links.

Purpose: write_swap_log_atomic wrote the swap log through a fixed
path plus .tmp name, so a planted hardlink or symlink at that name
truncated an outside file. The write now goes through an exclusive
mkstemp inode in the target folder plus os.replace.

Inputs: temp folders with planted links and small record lists.
Outputs: assertions on the outside file, bytes and modes, the schema
refusal, and the census ratchet. Failure behaviour: any regression
fails by name here.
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
from engine import goat_verifier_swap as swap

FILES = Path(__file__).resolve().parents[1]


class GoatVerifierSwapTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_tmp_is_untouched(self):
        out = self.root / "swap_log.json"
        os.link(self.outside, str(out) + ".tmp")
        swap.write_swap_log_atomic(str(out), [])
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")),
                         {"records": []})

    def test_symlink_at_target_is_replaced_not_followed(self):
        out = self.root / "swap_log.json"
        out.symlink_to(self.outside)
        swap.write_swap_log_atomic(str(out), [])
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(out.is_symlink())
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")),
                         {"records": []})

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "swap_log.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4640)
        swap.write_swap_log_atomic(str(target), [])
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o640)

    def test_new_file_mode_is_0644(self):
        target = self.root / "swap_log.json"
        swap.write_swap_log_atomic(str(target), [])
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o644)

    def test_invalid_log_keeps_old_target_and_cleans_temp(self):
        target = self.root / "swap_log.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(ValueError):
            swap.write_swap_log_atomic(str(target), [{"kind": "bogus"}])
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name.startswith(".goat-verifier-swap-")]
        self.assertEqual(leftovers, [])

    def test_missing_folder_raises_and_creates_nothing(self):
        target = self.root / "missing" / "swap_log.json"
        with self.assertRaises(OSError):
            swap.write_swap_log_atomic(str(target), [])
        self.assertFalse((self.root / "missing").exists())

    def test_byte_format_exact(self):
        target = self.root / "swap_log.json"
        swap.write_swap_log_atomic(str(target), [])
        self.assertEqual(
            target.read_bytes(),
            json.dumps({"records": []}, indent=1,
                       sort_keys=True).encode("utf-8"))

    def test_census_shrunk_and_no_fixed_temp_line(self):
        self.assertNotIn("engine/goat_verifier_swap.py",
                         census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 51)
        source = (FILES / "engine" / "goat_verifier_swap.py").read_text(
            encoding="utf-8")
        fixed = [line for line in source.splitlines()
                 if census.is_fixed_temp_line(line)]
        self.assertEqual(fixed, [])


if __name__ == "__main__":
    unittest.main()
