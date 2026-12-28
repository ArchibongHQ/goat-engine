"""Regenerate board fixed temp writers, lane 4541.

Purpose: prove every JSON write in regenerate_board.py goes through an
exclusive temp inode, so a planted hardlink or symlink at the old fixed
temp name or at the target name is never written through, and the lane
4530 census ratchet shrank in the same change. The module runs pipeline
imports at import time, so the helper is extracted by syntax tree and
run alone, the same shape lane 4492 used.
"""

import ast
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

FILES = Path(__file__).resolve().parent.parent
SOURCE = (FILES / "regenerate_board.py").read_text(encoding="utf-8")


def load_helper():
    tree = ast.parse(SOURCE)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and \
                node.name == "_atomic_write_json":
            code = compile(ast.Module(body=[node], type_ignores=[]),
                           "regenerate_board.py", "exec")
            namespace = {"json": json, "os": os, "stat": stat,
                         "tempfile": tempfile}
            exec(code, namespace)
            return namespace["_atomic_write_json"]
    raise AssertionError("_atomic_write_json helper absent")


class RegenerateTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.helper = load_helper()
        self.dir = tempfile.mkdtemp()

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w") as fh:
            fh.write("keep me")
        target = os.path.join(self.dir, "verdicts.json")
        os.link(outside, target + ".tmp")
        os.link(outside, target + ".lane207.tmp")
        self.helper(target, {"a": 1}, indent=2)
        with open(outside) as fh:
            self.assertEqual(fh.read(), "keep me")
        with open(target) as fh:
            self.assertEqual(json.load(fh), {"a": 1})

    def test_planted_symlink_at_target_replaced_not_followed(self):
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w") as fh:
            fh.write("keep me")
        target = os.path.join(self.dir, "codes.json")
        os.symlink(outside, target)
        self.helper(target, [1, 2])
        with open(outside) as fh:
            self.assertEqual(fh.read(), "keep me")
        self.assertFalse(os.path.islink(target))
        with open(target) as fh:
            self.assertEqual(json.load(fh), [1, 2])

    def test_mode_preserved_and_new_file_0644(self):
        target = os.path.join(self.dir, "manifest.json")
        with open(target, "w") as fh:
            fh.write("{}")
        os.chmod(target, 0o640)
        self.helper(target, {"b": 2}, indent=2)
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o640)
        fresh = os.path.join(self.dir, "fresh.json")
        self.helper(fresh, {"c": 3})
        self.assertEqual(stat.S_IMODE(os.stat(fresh).st_mode), 0o644)

    def test_no_fixed_temp_assignment_remains(self):
        for line in SOURCE.splitlines():
            stripped = line.strip()
            if ".tmp" in stripped and "=" in stripped and \
                    "mkstemp" not in stripped and \
                    "suffix=" not in stripped:
                self.fail("fixed temp assignment remains: " + stripped)

    def test_census_ratchet_shrunk(self):
        census = (FILES / "fixed_temp_census.py").read_text(
            encoding="utf-8")
        self.assertNotIn('"regenerate_board.py"', census)


if __name__ == "__main__":
    unittest.main()
