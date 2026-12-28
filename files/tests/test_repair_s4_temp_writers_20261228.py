"""Lane 4709: repair s4 writers must not follow planted links.

Purpose: fetch_one let curl write through a fixed .repair_tmp name
and rebuild_events_odds dumped events.json through the same fixed
suffix. A planted hardlink or symlink at that name truncated an
outside file. Both now go through exclusive mkstemp inodes in the
target folder plus os.replace.

Inputs: temp folders with planted links. The driver is never
imported; the helpers are extracted by syntax tree and run
directly. Outputs: assertions on the outside file, written bytes
and modes, and the census ratchet. Failure behaviour: any
regression fails by name here.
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
HELPERS = ("_target_mode", "_exclusive_temp", "_promote_temp",
           "_discard_temp", "_atomic_write_json")


def load_helpers():
    """Return the temp helpers from repair_s4.py source.

    Raises AssertionError naming the first missing helper, so a
    base tree without the fix fails by name.
    """
    source = (FILES / "repair_s4.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    for name in HELPERS:
        if name not in found:
            raise AssertionError("%s missing in repair_s4.py" % name)
    namespace = {"json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found[name] for name in HELPERS]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "repair_s4.py", "exec"), namespace)
    return namespace


class RepairS4TempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.helpers = load_helpers()

    def tearDown(self):
        self.tmp.cleanup()

    def assert_outside_kept(self):
        self.assertEqual(
            self.outside.read_text(encoding="utf-8"), "keep me\n")

    def test_curl_temp_ignores_planted_hardlink_at_old_fixed_name(self):
        target = self.root / "123.json"
        os.link(self.outside, self.root / "123.json.repair_tmp")
        tmp_path = self.helpers["_exclusive_temp"](str(target))
        # curl -o truncates the temp this run created, nothing else.
        Path(tmp_path).write_bytes(b'{"bizCode": 10000}')
        self.helpers["_promote_temp"](tmp_path, str(target))
        self.assert_outside_kept()
        self.assertEqual(target.read_bytes(), b'{"bizCode": 10000}')

    def test_events_write_ignores_planted_hardlink(self):
        target = self.root / "events.json"
        os.link(self.outside, self.root / "events.json.repair_tmp")
        payload = [{"eventId": "sr:match:1", "name": "caf\u00e9"}]
        self.helpers["_atomic_write_json"](str(target), payload)
        self.assert_outside_kept()
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps(payload, ensure_ascii=False, indent=1))

    def test_symlink_at_target_is_replaced_not_followed(self):
        target = self.root / "events.json"
        os.symlink(self.outside, target)
        self.helpers["_atomic_write_json"](str(target), {"ok": True})
        self.assert_outside_kept()
        self.assertFalse(target.is_symlink())
        self.assertEqual(
            json.loads(target.read_text(encoding="utf-8")),
            {"ok": True})

    def test_existing_mode_kept_and_new_file_mode(self):
        target = self.root / "123.json"
        target.write_text("{}\n", encoding="utf-8")
        os.chmod(target, 0o640)
        tmp_path = self.helpers["_exclusive_temp"](str(target))
        Path(tmp_path).write_bytes(b"{}")
        self.helpers["_promote_temp"](tmp_path, str(target))
        self.assertEqual(
            stat.S_IMODE(os.lstat(target).st_mode), 0o640)
        fresh = self.root / "fresh.json"
        self.helpers["_atomic_write_json"](str(fresh), {"ok": True})
        self.assertEqual(
            stat.S_IMODE(os.lstat(fresh).st_mode), 0o644)

    def test_failure_keeps_old_target_and_leaves_no_temp(self):
        target = self.root / "events.json"
        target.write_text("old\n", encoding="utf-8")
        with self.assertRaises(TypeError):
            self.helpers["_atomic_write_json"](
                str(target), {"bad": object()})
        self.assertEqual(
            target.read_text(encoding="utf-8"), "old\n")
        tmp_path = self.helpers["_exclusive_temp"](str(target))
        self.helpers["_discard_temp"](tmp_path)
        self.helpers["_discard_temp"](tmp_path)
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name not in ("events.json", "outside.txt")]
        self.assertEqual(leftovers, [])

    def test_no_fixed_temp_line_left_and_census_entry_removed(self):
        source = (FILES / "repair_s4.py").read_text(
            encoding="utf-8")
        found = [line for line in source.splitlines()
                 if census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])
        self.assertNotIn("repair_s4.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 77)


if __name__ == "__main__":
    unittest.main()
