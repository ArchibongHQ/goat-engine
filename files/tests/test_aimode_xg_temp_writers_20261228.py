"""Lane 4758: aimode_xg cache writer must not follow planted links.

Purpose: main wrote the cache through a fixed .tmp name. A planted
hardlink or symlink at that name truncated an outside file. The
cache write now goes through save_cache, an exclusive mkstemp inode
in the target folder plus os.replace.

Inputs: temp folders with planted links. save_cache is extracted by
syntax tree and run directly, so no query, answer or cache logic
runs. Outputs: assertions on the outside file, written bytes and
modes, and the census ratchet. Failure behaviour: any regression
fails by name here.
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
    """Return save_cache from aimode_xg.py source."""
    source = (FILES / "aimode_xg.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    if "save_cache" not in found:
        raise AssertionError("save_cache missing")
    namespace = {"json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found["save_cache"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "aimode_xg.py", "exec"), namespace)
    return namespace["save_cache"]


class AimodeXgTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.write = load_writer()

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "cache.json"
        os.link(self.outside, str(target) + ".tmp")
        data = {"team|league": {"xg_for_per_match": 1.5,
                                "name": "caf\u00e9"}}
        self.write(str(target), data)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps(data, indent=1, ensure_ascii=False))

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "cache.json"
        os.symlink(self.outside, target)
        self.write(str(target), {"ok": True})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "cache.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.write(str(target), {"ok": True})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "cache.json"
        self.write(str(target), {"n": 1})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["cache.json", "outside.txt"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "cache.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.write(str(target), {"bad": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["cache.json", "outside.txt"])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("aimode_xg.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 73)


if __name__ == "__main__":
    unittest.main()
