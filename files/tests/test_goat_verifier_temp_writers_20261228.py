"""Lane 4629: goat verifier writers must not follow planted links.

Purpose: atomic_write_json and the withheld page write in
_emit_withheld wrote through the fixed target plus .tmp name. A
planted hardlink or symlink at that name truncated an outside
file. Both writers now go through one exclusive mkstemp inode in
the target folder plus os.replace.

Inputs: temp folders with planted links. Outputs: assertions on
the outside file, written bytes and modes, and the census
ratchet. Failure behaviour: any regression fails by name here.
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
from engine import goat_verifier


class GoatVerifierTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def plant_hardlink(self, name):
        os.link(self.outside, self.root / name)

    def assert_outside_kept(self):
        self.assertEqual(
            self.outside.read_text(encoding="utf-8"), "keep me\n")

    def test_verdict_json_ignores_planted_hardlink(self):
        target = self.root / "verifier_result_2026-12-28.json"
        self.plant_hardlink(target.name + ".tmp")
        goat_verifier.atomic_write_json(
            str(target), {"b": 2, "a": 1})
        self.assert_outside_kept()
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps({"a": 1, "b": 2}, indent=1, sort_keys=True))

    def test_page_write_ignores_planted_hardlink(self):
        page_name = "verifier_withheld_2026-12-28.html"
        self.plant_hardlink(page_name + ".tmp")
        saved = (goat_verifier.build_withheld_page,
                 goat_verifier.write_withheld_event)
        goat_verifier.build_withheld_page = lambda result: (
            "<html>withheld</html>", [])
        goat_verifier.write_withheld_event = (
            lambda *a, **k: str(self.root / "event.json"))
        try:
            verdict_path, page_path, problems = (
                goat_verifier._emit_withheld(
                    {}, {"hard_failures": []}, str(self.root),
                    "2026-12-28", "run-1", "2026-12-28T00:00:00Z"))
        finally:
            (goat_verifier.build_withheld_page,
             goat_verifier.write_withheld_event) = saved
        self.assert_outside_kept()
        self.assertEqual(problems, [])
        self.assertEqual(
            Path(page_path).read_text(encoding="utf-8"),
            "<html>withheld</html>")
        self.assertTrue(Path(verdict_path).exists())

    def test_symlink_at_target_is_replaced_not_followed(self):
        target = self.root / "verdict.json"
        os.symlink(self.outside, target)
        goat_verifier.atomic_write_json(str(target), {"ok": True})
        self.assert_outside_kept()
        self.assertFalse(target.is_symlink())
        self.assertEqual(
            json.loads(target.read_text(encoding="utf-8")),
            {"ok": True})

    def test_existing_mode_kept_and_new_file_mode(self):
        target = self.root / "verdict.json"
        target.write_text("{}\n", encoding="utf-8")
        os.chmod(target, 0o640)
        goat_verifier.atomic_write_json(str(target), {"ok": True})
        self.assertEqual(
            stat.S_IMODE(os.lstat(target).st_mode), 0o640)
        fresh = self.root / "fresh.json"
        goat_verifier.atomic_write_json(str(fresh), {"ok": True})
        self.assertEqual(
            stat.S_IMODE(os.lstat(fresh).st_mode), 0o644)

    def test_failure_keeps_old_target_and_leaves_no_temp(self):
        target = self.root / "verdict.json"
        target.write_text("old\n", encoding="utf-8")
        with self.assertRaises(TypeError):
            goat_verifier.atomic_write_json(
                str(target), {"bad": object()})
        self.assertEqual(
            target.read_text(encoding="utf-8"), "old\n")
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name not in ("verdict.json", "outside.txt")]
        self.assertEqual(leftovers, [])

    def test_census_entry_removed(self):
        self.assertNotIn(
            "engine/goat_verifier.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 87)


if __name__ == "__main__":
    unittest.main()
