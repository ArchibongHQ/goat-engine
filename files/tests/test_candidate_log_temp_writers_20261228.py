"""Lane 4856: candidate_log writer must not follow planted links.

Purpose: the full gzip JSONL write went through a fixed .tmp name,
so a planted hardlink or symlink at that name truncated an outside
file. The write now routes through _atomic_write_gzip_jsonl, which
goes through an exclusive mkstemp inode in the target folder plus
os.replace.

Inputs: temp folders with planted links. The writer function is
extracted by syntax tree and run directly, so no candidate logic
or database write runs. Outputs: assertions on the outside file,
decompressed bytes and modes, and the census ratchet. Failure
behaviour: any regression fails by name here.
"""

import ast
import gzip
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
    """Return _atomic_write_gzip_jsonl extracted from the module."""
    source = (FILES / "candidate_log.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    if "_atomic_write_gzip_jsonl" not in found:
        raise AssertionError("_atomic_write_gzip_jsonl missing")
    namespace = {"gzip": gzip, "json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found["_atomic_write_gzip_jsonl"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "candidate_log.py", "exec"), namespace)
    return namespace["_atomic_write_gzip_jsonl"], source


def read_rows(path):
    """Return the decompressed text of a gzip JSONL file."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return f.read()


class CandidateLogTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.write, self.source = load_writer()

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "candidate_log_2026-12-28.jsonl.gz"
        os.link(self.outside, str(target) + ".tmp")
        rows = [{"event_id": "1", "outcome": "Over 2.5"}]
        self.write(str(target), rows)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(read_rows(target),
                         json.dumps(rows[0]) + "\n")

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "candidate_log_2026-12-28.jsonl.gz"
        os.symlink(self.outside, target)
        self.write(str(target), [{"ok": True}])
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "candidate_log_2026-12-28.jsonl.gz"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.write(str(target), [{"ok": True}])
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "candidate_log_2026-12-28.jsonl.gz"
        self.write(str(target), [{"n": 1}])
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["candidate_log_2026-12-28.jsonl.gz",
                          "outside.txt"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "candidate_log_2026-12-28.jsonl.gz"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.write(str(target), [{"bad": object()}])
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["candidate_log_2026-12-28.jsonl.gz",
                          "outside.txt"])

    def test_decompressed_byte_format_unchanged(self):
        target = self.root / "candidate_log_2026-12-28.jsonl.gz"
        rows = [{"name": "caf\u00e9"}, {"n": 2}]
        self.write(str(target), rows)
        self.assertEqual(read_rows(target),
                         "".join(json.dumps(r) + "\n" for r in rows))

    def test_write_log_uses_writer_and_census_ratchet_shrunk(self):
        self.assertIn("_atomic_write_gzip_jsonl(full_path, rows)",
                      self.source)
        for line in self.source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("candidate_log.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 65)


if __name__ == "__main__":
    unittest.main()
