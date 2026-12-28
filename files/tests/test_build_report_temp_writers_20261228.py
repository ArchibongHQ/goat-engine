"""Lane 4832: build_report writers must not follow planted links.

Purpose: the Oracle native held artefact wrote through a fixed
.tmp name and the repaired verdicts writer through a predictable
process id temp name, so a planted hardlink or symlink at either
name truncated an outside file. Both writes now route through
_atomic_write_json, which goes through an exclusive mkstemp inode
in the target folder plus os.replace.

Inputs: temp folders with planted links. The writer function is
extracted by syntax tree and run directly, so no rendering logic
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
    """Return _atomic_write_json extracted from the module."""
    source = (FILES / "build_report.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    if "_atomic_write_json" not in found:
        raise AssertionError("_atomic_write_json missing")
    namespace = {"json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found["_atomic_write_json"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "build_report.py", "exec"), namespace)
    return namespace["_atomic_write_json"], source


class BuildReportTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.write, self.source = load_writer()

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "oracle_native_categories.json"
        os.link(self.outside, str(target) + ".tmp")
        doc = {"b": 2, "a": 1}
        self.write(str(target), doc)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(target.read_text(encoding="utf-8"),
                         json.dumps(doc, indent=2))

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "oracle_native_categories.json"
        os.symlink(self.outside, target)
        self.write(str(target), {"ok": True})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "verdicts.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.write(str(target), {"ok": True})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "oracle_native_categories.json"
        self.write(str(target), {"n": 1})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["oracle_native_categories.json",
                          "outside.txt"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "verdicts.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.write(str(target), {"bad": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["outside.txt", "verdicts.json"])

    def test_verdicts_byte_format_unchanged(self):
        target = self.root / "verdicts.json"
        doc = {"name": "caf\u00e9"}
        self.write(str(target), doc, indent=1, ensure_ascii=False,
                   trailing_newline=True)
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps(doc, ensure_ascii=False, indent=1) + "\n")

    def test_both_writes_use_writer_and_census_ratchet_shrunk(self):
        self.assertIn("_atomic_write_json(path, held)", self.source)
        self.assertIn("_atomic_write_json(\n        path, doc, indent=1,"
                      " ensure_ascii=False,\n"
                      "        trailing_newline=True)",
                      self.source)
        for line in self.source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("build_report.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 67)


if __name__ == "__main__":
    unittest.main()
