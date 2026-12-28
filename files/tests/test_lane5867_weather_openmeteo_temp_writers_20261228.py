#!/usr/bin/env python3
"""Lane 5867: Open-Meteo cache JSON writes use exclusive temp inodes.

Purpose: the _save_cache writes must never be written through a name
planted at the old fixed temp path, a symlink target must be replaced
rather than followed, existing permissions must survive with special
bits masked, a new file must land 0o644, and a failed replace must
keep the old target, clean only its own temp, and stay swallowed
under the existing OSError contract.

Inputs: temp folders with planted links. _save_cache is extracted by
syntax tree and run directly, so no board generation import runs.
Outputs: assertions on the outside file, written bytes and modes, and
the census ratchet. Failure behaviour: any regression fails by name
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
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixed_temp_census as census

FILES = Path(__file__).resolve().parents[1]
_MODULE = FILES / "weather_openmeteo.py"


def load_writer():
    """Return _save_cache from weather_openmeteo.py, unimported."""
    source = _MODULE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = {node.name: node for node in tree.body
             if isinstance(node, ast.FunctionDef)}
    if "_save_cache" not in found:
        raise AssertionError("_save_cache missing")
    namespace = {"json": json, "os": os, "stat": stat,
                 "tempfile": tempfile}
    body = [found["_save_cache"]]
    exec(compile(ast.Module(body=body, type_ignores=[]),
                 "weather_openmeteo.py", "exec"), namespace)
    return namespace["_save_cache"], namespace


class TestWeatherOpenmeteoTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.folder = os.path.join(self.root, "run")
        os.makedirs(self.folder)
        self.target = os.path.join(self.folder, "openmeteo_cache.json")
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)
        self.write, self.namespace = load_writer()

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def _write(self, doc=None):
        self.write(self.target,
                   {"date": "2026-12-28"} if doc is None else doc)

    def test_planted_hardlink_at_fixed_temp_name_untouched(self):
        victim = os.path.join(self.root, "victim.bin")
        with open(victim, "wb") as f:
            f.write(b"victim")
        os.link(victim, self.target + ".tmp")
        self._write()
        with open(victim, "rb") as f:
            self.assertEqual(f.read(), b"victim")
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"date": "2026-12-28"})

    def test_symlink_target_replaced_not_followed(self):
        victim = os.path.join(self.root, "victim.bin")
        with open(victim, "wb") as f:
            f.write(b"victim")
        os.symlink(victim, self.target)
        self._write()
        self.assertFalse(os.path.islink(self.target))
        with open(victim, "rb") as f:
            self.assertEqual(f.read(), b"victim")
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"date": "2026-12-28"})
        self.assertEqual(self._mode(self.target), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("old")
        os.chmod(self.target, 0o4751)
        self._write()
        self.assertEqual(self._mode(self.target), 0o751)

    def test_new_file_mode_and_bytes_exact(self):
        doc = {"name": "Atlético", "legs": [1, 2]}
        self._write(doc)
        self.assertEqual(self._mode(self.target), 0o644)
        with open(self.target, "rb") as f:
            self.assertEqual(
                f.read(),
                json.dumps(doc, ensure_ascii=False,
                           sort_keys=True).encode("utf-8"))

    def test_failed_replace_keeps_old_cleans_own_temp_swallowed(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("old")
        with mock.patch.object(os, "replace",
                               side_effect=OSError("replace refused")):
            self.assertIsNone(self._write())
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "old")
        self.assertEqual(sorted(os.listdir(self.folder)),
                         ["openmeteo_cache.json"])

    def test_census_ratchet(self):
        self.assertNotIn("weather_openmeteo.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 6)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0],
                         "withheld_prevention.py")
        lines = _MODULE.read_text(encoding="utf-8").splitlines()
        self.assertFalse(any(census.is_fixed_temp_line(line)
                             for line in lines))


if __name__ == "__main__":
    unittest.main()
