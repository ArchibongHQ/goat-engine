"""Lane 5012: early football data writer must not follow planted links.

Purpose: the script wrote the attached events through a fixed
events_path plus .fd_tmp name, so a planted hardlink or symlink at
that name truncated an outside file, and it wrote the payload by
opening its target directly, so a planted symlink at the target was
followed. Both writes now go through one atomic_write_json helper
using an exclusive mkstemp inode in the target folder plus
os.replace.

Inputs: temp folders with planted links. early_football_data.py runs
the loader at import, so the test extracts atomic_write_json and the
plain standard library imports by syntax tree and runs the real
helper directly. Outputs: assertions on the outside file, bytes and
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
DATA = [{"eventId": 1, "name": "Café FC"}]
PLAIN_IMPORTS = {"json", "os", "stat", "tempfile"}


def load_atomic_write_json():
    """Return the real atomic_write_json without importing the script."""
    source = (FILES / "early_football_data.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    keep = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            aliases = [alias for alias in node.names
                       if alias.name.split(".")[0] in PLAIN_IMPORTS]
            if aliases:
                keep.append(ast.Import(names=aliases))
        elif (isinstance(node, ast.FunctionDef)
              and node.name == "atomic_write_json"):
            keep.append(node)
    namespace = {}
    exec(compile(ast.fix_missing_locations(
                     ast.Module(body=keep, type_ignores=[])),
                 "early_football_data.py", "exec"), namespace)
    return namespace["atomic_write_json"]


class EarlyFootballDataTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        try:
            helper = load_atomic_write_json()
        except KeyError:
            helper = None

        def atomic_write_json(*args, **kwargs):
            self.assertIsNotNone(
                helper,
                "atomic_write_json helper missing: base writer still "
                "uses the fixed .fd_tmp name and opens its target "
                "directly")
            return helper(*args, **kwargs)

        self.atomic_write_json = atomic_write_json

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "early_events_enriched.json"
        os.link(self.outside, str(target) + ".fd_tmp")
        self.atomic_write_json(str(target), DATA, ensure_ascii=False)
        self.assertEqual(self.outside.read_text(encoding="utf-8"), "keep me\n")
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), DATA)

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "early_football_data.json"
        os.symlink(self.outside, target)
        self.atomic_write_json(str(target), DATA)
        self.assertEqual(self.outside.read_text(encoding="utf-8"), "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), DATA)

    def test_byte_format_exact_both_writes(self):
        payload = self.root / "early_football_data.json"
        self.atomic_write_json(str(payload), DATA)
        self.assertEqual(payload.read_bytes(),
                         json.dumps(DATA, indent=1).encode("utf-8"))
        events = self.root / "early_events_enriched.json"
        self.atomic_write_json(str(events), DATA, ensure_ascii=False)
        self.assertEqual(
            events.read_bytes(),
            json.dumps(DATA, ensure_ascii=False, indent=1).encode("utf-8"))

    def test_mode_preserved_special_masked_new_file_0644(self):
        target = self.root / "early_events_enriched.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.atomic_write_json(str(target), DATA, ensure_ascii=False)
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o755)
        fresh = self.root / "early_football_data.json"
        self.atomic_write_json(str(fresh), DATA)
        self.assertEqual(stat.S_IMODE(os.lstat(fresh).st_mode), 0o644)

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "early_events_enriched.json"
        target.write_text("old bytes", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.atomic_write_json(str(target), {"bad": object()},
                                   ensure_ascii=False)
        self.assertEqual(target.read_text(encoding="utf-8"), "old bytes")
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name not in ("outside.txt", target.name)]
        self.assertEqual(leftovers, [])

    def test_missing_folder_raises_and_creates_nothing(self):
        target = self.root / "missing" / "early_football_data.json"
        with self.assertRaises(OSError):
            self.atomic_write_json(str(target), DATA)
        self.assertFalse((self.root / "missing").exists())

    def test_census_ratchet_shrunk_and_no_fixed_temp_line(self):
        self.assertNotIn("early_football_data.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 54)
        source = (FILES / "early_football_data.py").read_text(
            encoding="utf-8")
        bad = [line for line in source.splitlines()
               if census.is_fixed_temp_line(line)]
        self.assertEqual(bad, [])
        self.assertNotIn(".fd_tmp", source)


if __name__ == "__main__":
    unittest.main()
