"""Lane 4741: acceptance suite result writer must not follow planted links.

Purpose: record_suite_result wrote the suite result JSON through a
fixed .tmp name. A planted hardlink or symlink at that name
truncated an outside file. It now goes through an exclusive
mkstemp inode in the target folder plus os.replace.

Inputs: temp folders with planted links. The module is never
imported; record_suite_result is extracted by syntax tree and run
directly. Outputs: assertions on the outside file, written bytes
and modes, and the census ratchet. Failure behaviour: any
regression fails by name here.
"""

import ast
import datetime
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
    """Return record_suite_result from acceptance.py source."""
    source = (FILES / "acceptance.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    if "record_suite_result" not in found:
        raise AssertionError("record_suite_result missing")
    namespace = {"datetime": datetime, "json": json, "os": os,
                 "stat": stat, "tempfile": tempfile}
    body = [found["record_suite_result"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "acceptance.py", "exec"), namespace)
    return namespace["record_suite_result"]


class AcceptanceTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.record = load_writer()

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "suite_result.json"
        os.link(self.outside, str(target) + ".tmp")
        rec = self.record(str(target), "hash1", "PASS", 0)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps(rec, indent=2, sort_keys=True) + "\n")

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "suite_result.json"
        os.symlink(self.outside, target)
        self.record(str(target), "hash1", "FAIL", 1, cause="red")
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "suite_result.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.record(str(target), "hash1", "PASS", 0)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "nested" / "suite_result.json"
        rec = self.record(str(target), "hash1", "PASS", 0,
                          ran_line="Ran 10 tests",
                          result_line="OK")
        self.assertEqual(rec["board_code_hash"], "hash1")
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual([p.name for p in target.parent.iterdir()],
                         ["suite_result.json"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "suite_result.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.record(str(target), "hash1", "FAIL", 1,
                        cause=object())
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["outside.txt", "suite_result.json"])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("acceptance.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 75)


if __name__ == "__main__":
    unittest.main()
