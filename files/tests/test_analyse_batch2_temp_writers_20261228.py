"""Lane 4654: analyse batch2 writers must not follow planted links.

Purpose: _write_candidates and the final batch_2.json write in
analyse_batch2.py wrote through fixed .tmp names. A planted hardlink
or symlink at that name truncated an outside file. Both writers now
go through one exclusive mkstemp inode in the target folder plus
os.replace.

Inputs: temp folders with planted links. The driver runs analysis at
import, so the helper is extracted by syntax tree and run directly,
never imported. Outputs: assertions on the outside file, written
bytes and modes, and the census ratchet. Failure behaviour: any
regression fails by name here.
"""

import ast
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixed_temp_census as census

FILES = Path(__file__).resolve().parents[1]


def load_helper():
    """Return _atomic_write_json from analyse_batch2.py source.

    Raises AssertionError naming the helper when it is absent, so a
    base tree without the fix fails by name.
    """
    source = (FILES / "analyse_batch2.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and \
                node.name == "_atomic_write_json":
            namespace = {"json": json, "os": os, "stat": stat,
                         "tempfile": tempfile}
            exec(compile(ast.Module(body=[node], type_ignores=[]),
                         "analyse_batch2.py", "exec"), namespace)
            return namespace["_atomic_write_json"]
    raise AssertionError("_atomic_write_json missing in analyse_batch2.py")


class AnalyseBatch2TempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.write = load_helper()

    def tearDown(self):
        self.tmp.cleanup()

    def assert_outside_kept(self):
        self.assertEqual(
            self.outside.read_text(encoding="utf-8"), "keep me\n")

    def test_ignores_planted_hardlink_at_old_fixed_name(self):
        target = self.root / "batch_2.json"
        os.link(self.outside, self.root / "batch_2.json.tmp")
        self.write(str(target), {"batch": 2, "verdicts": []})
        self.assert_outside_kept()
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps({"batch": 2, "verdicts": []}, indent=1))

    def test_candidates_name_ignores_planted_hardlink(self):
        target = self.root / "batch_2_candidates.json"
        os.link(self.outside, self.root / "batch_2_candidates.json.tmp")
        self.write(str(target), {"e1": [1, 2]})
        self.assert_outside_kept()
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps({"e1": [1, 2]}, indent=1))

    def test_symlink_at_target_is_replaced_not_followed(self):
        target = self.root / "batch_2.json"
        os.symlink(self.outside, target)
        self.write(str(target), {"ok": True})
        self.assert_outside_kept()
        self.assertFalse(target.is_symlink())
        self.assertEqual(
            json.loads(target.read_text(encoding="utf-8")),
            {"ok": True})

    def test_existing_mode_kept_and_new_file_mode(self):
        target = self.root / "batch_2.json"
        target.write_text("{}\n", encoding="utf-8")
        os.chmod(target, 0o640)
        self.write(str(target), {"ok": True})
        self.assertEqual(
            stat.S_IMODE(os.lstat(target).st_mode), 0o640)
        fresh = self.root / "fresh.json"
        self.write(str(fresh), {"ok": True})
        self.assertEqual(
            stat.S_IMODE(os.lstat(fresh).st_mode), 0o644)

    def test_failure_keeps_old_target_and_leaves_no_temp(self):
        target = self.root / "batch_2.json"
        target.write_text("old\n", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.write(str(target), {"bad": object()})
        self.assertEqual(
            target.read_text(encoding="utf-8"), "old\n")
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name not in ("batch_2.json", "outside.txt")]
        self.assertEqual(leftovers, [])

    def test_no_fixed_temp_line_left_and_census_entry_removed(self):
        source = (FILES / "analyse_batch2.py").read_text(
            encoding="utf-8")
        found = [line for line in source.splitlines()
                 if census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])
        self.assertNotIn("analyse_batch2.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 83)


if __name__ == "__main__":
    unittest.main()
