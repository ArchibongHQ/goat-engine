"""Lane 5030: early integrity shadow writer must not follow links.

Purpose: run wrote early_integrity_shadow.json through a fixed
out plus .tmp name, so a planted hardlink or symlink at that name
truncated an outside file. The write now goes through one
atomic_write_json helper using an exclusive mkstemp inode in the
target folder plus os.replace.

Inputs: temp folders with planted links and a small verdicts file.
Outputs: assertions on the outside file, bytes and modes, the run
summary, and the census ratchet. Failure behaviour: any regression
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

import early_integrity_shadow as shadow
import fixed_temp_census as census

FILES = Path(__file__).resolve().parents[1]
VERDICTS = {"verdicts": [{"eventId": 1, "home": "Café FC",
                          "away": "Away FC", "verdict": "NO_BET"}]}


class EarlyIntegrityShadowTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        (self.root / "early_verdicts.json").write_text(
            json.dumps(VERDICTS), encoding="utf-8")
        helper = getattr(shadow, "atomic_write_json", None)

        def atomic_write_json(*args, **kwargs):
            self.assertIsNotNone(
                helper,
                "atomic_write_json helper missing: base writer still "
                "uses the fixed .tmp name")
            return helper(*args, **kwargs)

        self.atomic_write_json = atomic_write_json

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_tmp_is_untouched(self):
        out = self.root / "early_integrity_shadow.json"
        os.link(self.outside, str(out) + ".tmp")
        summary = shadow.run(str(self.root))
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(doc["summary"]["fixtures"], 1)
        self.assertTrue(doc["rows"][0]["record_only"])

    def test_symlink_at_target_is_replaced_not_followed(self):
        out = self.root / "early_integrity_shadow.json"
        out.symlink_to(self.outside)
        shadow.run(str(self.root))
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(out.is_symlink())
        self.assertEqual(json.loads(
            out.read_text(encoding="utf-8"))["summary"]["status"], "ok")

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "sidecar.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4640)
        self.atomic_write_json(str(target), {"a": 1})
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o640)

    def test_new_file_mode_is_0644(self):
        target = self.root / "sidecar.json"
        self.atomic_write_json(str(target), {"a": 1})
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o644)

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "sidecar.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.atomic_write_json(str(target), {"bad": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name.startswith(".early-integrity-shadow-")]
        self.assertEqual(leftovers, [])

    def test_missing_folder_raises_and_creates_nothing(self):
        target = self.root / "missing" / "sidecar.json"
        with self.assertRaises(OSError):
            self.atomic_write_json(str(target), {"a": 1})
        self.assertFalse((self.root / "missing").exists())

    def test_missing_input_still_fail_open(self):
        empty = self.root / "empty"
        empty.mkdir()
        self.assertEqual(shadow.run(str(empty)),
                         {"record_only": True,
                          "status": "inputs_missing"})
        self.assertFalse(
            (empty / "early_integrity_shadow.json").exists())

    def test_byte_format_exact_and_census_shrunk(self):
        target = self.root / "sidecar.json"
        data = {"name": "Café FC", "n": 1}
        self.atomic_write_json(str(target), data)
        self.assertEqual(target.read_bytes(),
                         json.dumps(data, indent=1).encode("utf-8"))
        self.assertNotIn("early_integrity_shadow.py",
                         census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 53)
        source = (FILES / "early_integrity_shadow.py").read_text(
            encoding="utf-8")
        fixed = [line for line in source.splitlines()
                 if census.is_fixed_temp_line(line)]
        self.assertEqual(fixed, [])


if __name__ == "__main__":
    unittest.main()
