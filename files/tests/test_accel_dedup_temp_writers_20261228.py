"""Lane 4736: accel dedup state writer must not follow planted links.

Purpose: save_state_atomic wrote state JSON through a fixed .tmp
name. A planted hardlink or symlink at that name truncated an
outside file. It now goes through an exclusive mkstemp inode in
the target folder plus os.replace.

Inputs: temp folders with planted links. The module is never
imported; save_state_atomic is extracted by syntax tree and run
directly. Outputs: assertions on the outside file, written bytes
and modes, and the census ratchet. Failure behaviour: any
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


def load_writer():
    """Return save_state_atomic from accel_dedup_stage.py source."""
    source = (FILES / "accel_dedup_stage.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    if "save_state_atomic" not in found:
        raise AssertionError("save_state_atomic missing")
    namespace = {"json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found["save_state_atomic"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "accel_dedup_stage.py", "exec"), namespace)
    return namespace["save_state_atomic"]


class AccelDedupTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.save = load_writer()

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "state.json"
        os.link(self.outside, str(target) + ".tmp")
        self.save(str(target), {"b": 1, "a": 2})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(target.read_text(encoding="utf-8"),
                         '{"a": 2, "b": 1}')

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "state.json"
        os.symlink(self.outside, target)
        self.save(str(target), {"a": 1})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "state.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.save(str(target), {"a": 1})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "state.json"
        self.save(str(target), {"a": 1})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual([p.name for p in self.root.iterdir()
                          if p.name != "outside.txt"], ["state.json"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "state.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.save(str(target), {"a": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["outside.txt", "state.json"])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("accel_dedup_stage.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 76)


if __name__ == "__main__":
    unittest.main()
