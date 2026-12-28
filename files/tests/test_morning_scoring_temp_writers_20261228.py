"""Lane 4621: morning scoring writers must not follow planted links.

Purpose: atomic_write_json and atomic_write_text used fixed
path-plus-.tmp names. A planted hardlink or symlink at that name
truncated an outside file. Both writers now go through an exclusive
mkstemp inode in the target folder plus os.replace.

Inputs: temp folders with planted links. Outputs: assertions on the
outside file, the target bytes and modes, and the census ratchet.
Failure behaviour: any regression fails by name here.
"""

import json
import os
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# morning_scoring imports sibling modules at load time. Stub them so
# this test exercises only the two writers, wherever it runs.
for _name in ("safety_gates", "claimed_probability", "calibration_sample"):
    sys.modules.setdefault(_name, types.ModuleType(_name))

import fixed_temp_census as census
import morning_scoring as scoring


class MorningScoringTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def plant_hardlink(self, fixed_name):
        outside = self.root / "outside.txt"
        outside.write_text("do not touch", encoding="utf-8")
        os.link(outside, fixed_name)
        return outside

    def test_json_writer_never_writes_through_planted_hardlink(self):
        target = self.root / "tracker.json"
        outside = self.plant_hardlink(str(target) + ".tmp")
        payload = {"day": "2026-12-27", "note": "Lagos"}
        scoring.atomic_write_json(str(target), payload)
        self.assertEqual(outside.read_text(encoding="utf-8"), "do not touch")
        expected = json.dumps(payload, indent=1,
                              ensure_ascii=False) + "\n"
        self.assertEqual(target.read_bytes(), expected.encode("utf-8"))

    def test_text_writer_never_writes_through_planted_hardlink(self):
        target = self.root / "postmortem.html"
        outside = self.plant_hardlink(str(target) + ".tmp")
        scoring.atomic_write_text(str(target), "<p>strip</p>\n")
        self.assertEqual(outside.read_text(encoding="utf-8"), "do not touch")
        self.assertEqual(target.read_bytes(), b"<p>strip</p>\n")

    def test_symlink_at_target_is_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("do not touch", encoding="utf-8")
        target = self.root / "tracker.json"
        os.symlink(outside, target)
        scoring.atomic_write_json(str(target), {"ok": True})
        self.assertEqual(outside.read_text(encoding="utf-8"), "do not touch")
        self.assertFalse(target.is_symlink())

    def test_mode_preserved_and_new_file_0644(self):
        target = self.root / "tracker.json"
        target.write_text("{}", encoding="utf-8")
        os.chmod(target, 0o640)
        scoring.atomic_write_json(str(target), {})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)
        fresh = self.root / "fresh.html"
        scoring.atomic_write_text(str(fresh), "new")
        self.assertEqual(stat.S_IMODE(fresh.stat().st_mode), 0o644)

    def test_failure_keeps_old_target_and_leaves_no_temp(self):
        target = self.root / "tracker.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            scoring.atomic_write_json(str(target), {"bad": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name != "tracker.json"]
        self.assertEqual(leftovers, [])

    def test_census_entry_removed_and_total_91(self):
        self.assertNotIn("morning_scoring.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 91)


if __name__ == "__main__":
    unittest.main()
