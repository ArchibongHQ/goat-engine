"""Lane 4892: corners shadow writer must not follow planted links.

Purpose: the corners coverage shadow log streamed rows through a
fixed .rows.tmp name, so a planted hardlink or symlink at that name
truncated an outside file, and assembled the final log by opening
the target directly, following a planted symlink there. Rows now
stream through an exclusive mkstemp inode and the final log is
assembled through a second exclusive inode plus os.replace.

Inputs: temp folders with planted links. The writer helpers are
extracted by syntax tree and run directly, so no shadow scan runs.
Outputs: assertions on the outside file, bytes and modes, and the
census ratchet. Failure behaviour: any regression fails by name
here.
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
LOG_NAME = "corners_coverage_shadow.jsonl"


def load_writer():
    """Return the writer helpers extracted from the module."""
    source = (FILES / "corners_coverage_shadow.py").read_text(
        encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    for name in ("_rows_temp", "_atomic_write_shadow"):
        if name not in found:
            raise AssertionError(name + " missing")
    namespace = {"json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found["_rows_temp"], found["_atomic_write_shadow"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "corners_coverage_shadow.py", "exec"), namespace)
    return namespace["_rows_temp"], namespace["_atomic_write_shadow"], source


class CornersShadowTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.rows_temp, self.write, self.source = load_writer()

    def tearDown(self):
        self.tmp.cleanup()

    def run_writer(self, target, meta, rows):
        """Stream rows then assemble, mirroring main exactly."""
        fd, tmp = self.rows_temp(str(self.root))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                for row in rows:
                    fh.write(json.dumps(row) + "\n")
            self.write(str(target), meta, tmp)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / LOG_NAME
        os.link(self.outside, str(target) + ".rows.tmp")
        meta = {"kind": "corners_coverage_shadow", "rows": 1}
        self.run_writer(target, meta, [{"eventId": 7}])
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps(meta) + "\n" + json.dumps({"eventId": 7}) + "\n")

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / LOG_NAME
        os.symlink(self.outside, target)
        self.run_writer(target, {"rows": 0}, [])
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / LOG_NAME
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.run_writer(target, {"rows": 0}, [])
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / LOG_NAME
        self.run_writer(target, {"rows": 1}, [{"eventId": 1}])
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         [LOG_NAME, "outside.txt"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / LOG_NAME
        target.write_text("old", encoding="utf-8")
        fd, tmp = self.rows_temp(str(self.root))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"eventId": 1}) + "\n")
            with self.assertRaises(TypeError):
                self.write(str(target), {"bad": object()}, tmp)
        finally:
            os.unlink(tmp)
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         [LOG_NAME, "outside.txt"])

    def test_byte_format_unchanged(self):
        target = self.root / LOG_NAME
        meta = {"note": "café", "rows": 2}
        rows = [{"eventId": 1}, {"eventId": 2, "kind": "team"}]
        self.run_writer(target, meta, rows)
        expected = json.dumps(meta) + "\n" + "".join(
            json.dumps(row) + "\n" for row in rows)
        self.assertEqual(target.read_bytes(), expected.encode("utf-8"))

    def test_main_uses_writer_and_census_shrunk(self):
        self.assertIn("_rows_temp(", self.source)
        self.assertIn("_atomic_write_shadow(path, meta, tmp)",
                      self.source)
        for line in self.source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("corners_coverage_shadow.py",
                         census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 62)


if __name__ == "__main__":
    unittest.main()
