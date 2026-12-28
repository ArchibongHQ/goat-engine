"""Lane 4767: arbiter_live output writer must not follow planted links.

Purpose: main wrote the live record through a fixed .tmp name. A
planted hardlink or symlink at that name truncated an outside file.
The output write now goes through save_result, an exclusive mkstemp
inode in the target folder plus os.replace.

Inputs: temp folders with planted links. save_result is extracted by
syntax tree and run directly, so no Arbiter logic runs. Outputs:
assertions on the outside file, written bytes and modes, and the
census ratchet. Failure behaviour: any regression fails by name here.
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
    """Return save_result from arbiter_live.py source."""
    source = (FILES / "arbiter_live.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    if "save_result" not in found:
        raise AssertionError("save_result missing")
    namespace = {"json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found["save_result"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "arbiter_live.py", "exec"), namespace)
    return namespace["save_result"]


class ArbiterLiveTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.write = load_writer()

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "arbiter_live.json"
        os.link(self.outside, str(target) + ".tmp")
        data = {"summary": {"fixtures": 2}, "name": "caf\u00e9"}
        self.write(str(target), data)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps(data, indent=2, sort_keys=True) + "\n")

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "arbiter_live.json"
        os.symlink(self.outside, target)
        self.write(str(target), {"ok": True})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "arbiter_live.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.write(str(target), {"ok": True})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "arbiter_live.json"
        self.write(str(target), {"n": 1})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["arbiter_live.json", "outside.txt"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "arbiter_live.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.write(str(target), {"bad": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["arbiter_live.json", "outside.txt"])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("arbiter_live.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 72)


if __name__ == "__main__":
    unittest.main()
