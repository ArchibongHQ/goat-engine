"""Lane 4971: early acquire stats writer must not follow planted links.

Purpose: atomic_write wrote early_events_enriched.json and
early_stats_coverage.json through a fixed path plus .tmp name, so a
planted hardlink or symlink at that name truncated an outside file.
The write now goes through an exclusive mkstemp inode in the target
folder plus os.replace.

Inputs: temp folders with planted links. early_acquire_stats.py runs
acquisition at import, so the test extracts atomic_write and the
module imports by syntax tree and runs the real helper directly.
Outputs: assertions on the outside file, bytes and modes, and the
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
DATA = [{"eventId": 1, "name": "Café FC"}]


def load_atomic_write():
    """Return the real atomic_write function without importing the script."""
    source = (FILES / "early_acquire_stats.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    keep = [node for node in tree.body
            if isinstance(node, (ast.Import, ast.ImportFrom))
            or (isinstance(node, ast.FunctionDef)
                and node.name == "atomic_write")]
    namespace = {}
    exec(compile(ast.Module(body=keep, type_ignores=[]),
                 "early_acquire_stats.py", "exec"), namespace)
    return namespace["atomic_write"]


class EarlyAcquireStatsTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.atomic_write = load_atomic_write()

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "early_events_enriched.json"
        os.link(self.outside, str(target) + ".tmp")
        self.atomic_write(str(target), DATA)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(
            json.loads(target.read_text(encoding="utf-8")), DATA)

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "early_events_enriched.json"
        os.symlink(self.outside, target)
        self.atomic_write(str(target), DATA)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "early_events_enriched.json"
        target.write_text("[]", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.atomic_write(str(target), DATA)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "early_events_enriched.json"
        self.atomic_write(str(target), DATA)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted(["early_events_enriched.json",
                                 "outside.txt"]))

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "early_events_enriched.json"
        target.write_text("[]", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.atomic_write(str(target), [{"bad": object()}])
        self.assertEqual(target.read_text(encoding="utf-8"), "[]")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted(["early_events_enriched.json",
                                 "outside.txt"]))

    def test_byte_format_unchanged(self):
        target = self.root / "early_events_enriched.json"
        self.atomic_write(str(target), DATA)
        self.assertEqual(
            target.read_bytes(),
            json.dumps(DATA, ensure_ascii=False,
                       indent=1).encode("utf-8"))

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = (FILES / "early_acquire_stats.py").read_text(
            encoding="utf-8")
        for line in source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("early_acquire_stats.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 57)


if __name__ == "__main__":
    unittest.main()
