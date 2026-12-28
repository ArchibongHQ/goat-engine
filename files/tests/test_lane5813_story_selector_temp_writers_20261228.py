#!/usr/bin/env python3
"""Lane 5813: story selector JSON writes use exclusive temp inodes.

The _atomic_write_json writes must never be written through a name
planted at the old fixed temp path, a symlink target must be replaced
rather than followed, existing permissions must survive with special
bits masked, a new file must land 0o644, and a failed replace must
keep the old target, clean only its own temp, and re-raise under the
existing contract.
"""
import importlib.util
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fixed_temp_census as census

_MODULE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "story_selector.py")


def _load_story_selector():
    spec = importlib.util.spec_from_file_location(
        "story_selector_lane5813", _MODULE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ss = _load_story_selector()


class TestStorySelectorTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.folder = os.path.join(self.root, "run")
        os.makedirs(self.folder)
        self.target = os.path.join(self.folder, "story_verdicts.json")
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def _write(self, doc=None):
        ss._atomic_write_json(
            self.target,
            {"run_date": "2026-12-28"} if doc is None else doc)

    def test_planted_hardlink_at_fixed_temp_name_untouched(self):
        victim = os.path.join(self.root, "victim.bin")
        with open(victim, "wb") as f:
            f.write(b"victim")
        os.link(victim, self.target + ".tmp")
        self._write()
        with open(victim, "rb") as f:
            self.assertEqual(f.read(), b"victim")
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"run_date": "2026-12-28"})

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
            self.assertEqual(json.load(f), {"run_date": "2026-12-28"})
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
                json.dumps(doc, indent=1,
                           ensure_ascii=False).encode("utf-8"))

    def test_failed_replace_keeps_old_cleans_own_temp_reraises(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("old")
        with mock.patch.object(ss.os, "replace",
                               side_effect=OSError("replace refused")):
            with self.assertRaises(OSError):
                self._write()
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "old")
        self.assertEqual(sorted(os.listdir(self.folder)),
                         ["story_verdicts.json"])

    def test_census_ratchet(self):
        self.assertNotIn("story_selector.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 12)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0], "sweep.py")
        with open(_MODULE, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertFalse(any(census.is_fixed_temp_line(line)
                             for line in lines))


if __name__ == "__main__":
    unittest.main()
