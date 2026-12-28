"""Lane 4775: arbiter_producer writer must not follow planted links.

Purpose: _write_json wrote every board record, verdicts and slips
file through a fixed .tmp name. A planted hardlink or symlink at
that name truncated an outside file. The writer now goes through an
exclusive mkstemp inode in the target folder plus os.replace.

Inputs: temp folders with planted links. _write_json is extracted by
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
    """Return _write_json from arbiter_producer.py source."""
    source = (FILES / "arbiter_producer.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    if "_write_json" not in found:
        raise AssertionError("_write_json missing")
    namespace = {"json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found["_write_json"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "arbiter_producer.py", "exec"), namespace)
    return namespace["_write_json"]


class ArbiterProducerTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.write = load_writer()

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "verdicts_arbiter.json"
        os.link(self.outside, str(target) + ".tmp")
        data = {"summary": {"fixtures": 2}, "name": "caf\u00e9"}
        self.write(str(target), data)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps(data, ensure_ascii=False))

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "verdicts_arbiter.json"
        os.symlink(self.outside, target)
        self.write(str(target), {"ok": True})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "verdicts_arbiter.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.write(str(target), {"ok": True})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "verdicts_arbiter.json"
        self.write(str(target), {"n": 1})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["outside.txt", "verdicts_arbiter.json"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "verdicts_arbiter.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.write(str(target), {"bad": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["outside.txt", "verdicts_arbiter.json"])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("arbiter_producer.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 71)


if __name__ == "__main__":
    unittest.main()
