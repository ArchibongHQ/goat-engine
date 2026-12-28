"""Lane 4911: daily bundle ledger writer must not follow planted links.

Purpose: _write_json_atomic wrote the fingerprint receipt and score
records through a fixed path plus .tmp name, so a planted hardlink
or symlink at that name truncated an outside file. The write now
goes through an exclusive mkstemp inode in the target folder plus
os.replace.

Inputs: temp folders with planted links. The writer helper is
extracted by syntax tree and run directly, so no ledger or signing
work runs. Outputs: assertions on the outside file, bytes and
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
OUT_NAME = "fingerprint_receipt.json"


def load_writer():
    """Return the writer helper extracted from the module."""
    source = (FILES / "daily_bundle_ledger.py").read_text(
        encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    if "_write_json_atomic" not in found:
        raise AssertionError("_write_json_atomic missing")
    namespace = {"json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found["_write_json_atomic"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "daily_bundle_ledger.py", "exec"), namespace)
    return namespace["_write_json_atomic"], source


class DailyBundleLedgerTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.write, self.source = load_writer()

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / OUT_NAME
        os.link(self.outside, str(target) + ".tmp")
        self.write(str(target), {"kind": "public_fingerprint_receipt"})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(
            json.loads(target.read_text(encoding="utf-8")),
            {"kind": "public_fingerprint_receipt"})

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / OUT_NAME
        os.symlink(self.outside, target)
        self.write(str(target), {})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / OUT_NAME
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.write(str(target), {})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / OUT_NAME
        self.write(str(target), {})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         [OUT_NAME, "outside.txt"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / OUT_NAME
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.write(str(target), {"bad": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         [OUT_NAME, "outside.txt"])

    def test_byte_format_unchanged(self):
        target = self.root / OUT_NAME
        doc = {"kind": "score_against_fingerprint", "note": "café",
               "picks": 2}
        self.write(str(target), doc)
        text = json.dumps(doc, indent=1, sort_keys=True) + "\n"
        self.assertEqual(target.read_bytes(), text.encode("utf-8"))

    def test_no_fixed_temp_line_and_census_shrunk(self):
        for line in self.source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("daily_bundle_ledger.py",
                         census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 60)


if __name__ == "__main__":
    unittest.main()
