"""Lane 4787: board_generation writers must not follow planted links.

Purpose: bind_record_to_final_board wrote the governing record
through a fixed .tmp name, so a planted hardlink or symlink at
that name truncated an outside file. The write now routes
through _atomic_write_json, which goes through an exclusive
mkstemp inode in the target folder plus os.replace.

Inputs: temp folders with planted links. The two writer
functions are extracted by syntax tree and run directly, with
the fingerprint stubbed, so no board logic runs. Outputs:
assertions on the outside file, written bytes and modes, and
the census ratchet. Failure behaviour: any regression fails
by name here.
"""

import ast
import json
import os
import secrets
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixed_temp_census as census

FILES = Path(__file__).resolve().parents[1]


def load_writers():
    """Return _atomic_write_json and bind_record_to_final_board."""
    source = (FILES / "board_generation.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    for name in ("_atomic_write_json", "bind_record_to_final_board"):
        if name not in found:
            raise AssertionError(name + " missing")
    namespace = {
        "json": json, "os": os, "secrets": secrets, "stat": stat,
        "tempfile": tempfile,
        "BOARD_FILES": {False: ("verdicts.json", "slips.json"),
                        True: ("early_verdicts.json", "early_slips.json")},
        "GENERATION_KEYS": ("generation_id",),
        "board_content_fingerprint": lambda verdicts, slips: "fp-1",
    }
    body = [found["_atomic_write_json"],
            found["bind_record_to_final_board"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "board_generation.py", "exec"), namespace)
    return namespace["_atomic_write_json"], \
        namespace["bind_record_to_final_board"]


class BoardGenerationTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.write, self.bind = load_writers()

    def tearDown(self):
        self.tmp.cleanup()

    def test_bind_planted_hardlink_at_fixed_name_untouched(self):
        for name in ("record.json", "verdicts.json", "slips.json"):
            (self.root / name).write_text(
                json.dumps({"generation_id": "gen-1"}), encoding="utf-8")
        os.link(self.outside, str(self.root / "record.json") + ".tmp")
        self.assertTrue(self.bind(str(self.root), "record.json"))
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        record = {"board_content_fingerprint": "fp-1",
                  "generation_id": "gen-1"}
        self.assertEqual(
            (self.root / "record.json").read_text(encoding="utf-8"),
            json.dumps(record, indent=2, sort_keys=True) + "\n")

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "board_generation.json"
        os.symlink(self.outside, target)
        self.write(str(target), {"ok": True})
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "board_generation.json"
        target.write_text("old", encoding="utf-8")
        os.chmod(target, 0o4755)
        self.write(str(target), {"ok": True})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "board_generation.json"
        self.write(str(target), {"n": 1})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["board_generation.json", "outside.txt"])

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "board_generation.json"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.write(str(target), {"bad": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["board_generation.json", "outside.txt"])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("board_generation.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 70)


if __name__ == "__main__":
    unittest.main()
