#!/usr/bin/env python3
"""Archived-fixture route for ci_skip helpers (30 Dec 2026).

Archived run folders gzip delivered JSON in place, leaving only the
``.json.gz`` sibling. Guards must count that sibling present, reads
must resolve it, and a plain-path consumer (validator subprocess,
driver stub folder) must get a materialised plain copy in a temp
folder, never a restored plain file in the archived run folder.
"""
import gzip
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ci_skip import (  # noqa: E402
    copy_json_fixture,
    has_path,
    load_json_file,
    materialize_json_file,
)


class ArchivedFixtureRouteTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="ci_skip_arch_")
        self.addCleanup(__import__("shutil").rmtree, self.td,
                        ignore_errors=True)
        self.plain = os.path.join(self.td, "events.json")
        with gzip.open(self.plain + ".gz", "wt", encoding="utf-8") as f:
            json.dump([{"eventId": "sr:match:1"}], f)

    def test_guard_counts_gz_sibling_present(self):
        self.assertFalse(os.path.exists(self.plain))
        self.assertTrue(has_path(self.plain))

    def test_load_resolves_gz_sibling(self):
        self.assertEqual(load_json_file(self.plain),
                         [{"eventId": "sr:match:1"}])

    def test_copy_decompresses_gz_sibling(self):
        dst = os.path.join(self.td, "copy", "events.json")
        os.makedirs(os.path.dirname(dst))
        self.assertEqual(copy_json_fixture(self.plain, dst), dst)
        with open(dst, encoding="utf-8") as f:
            self.assertEqual(json.load(f), [{"eventId": "sr:match:1"}])
        # The archived source folder gains no plain file.
        self.assertFalse(os.path.exists(self.plain))

    def test_materialize_returns_plain_path_in_dest(self):
        dest = os.path.join(self.td, "stub")
        out = materialize_json_file(self.plain, dest)
        self.assertEqual(out, os.path.join(dest, "events.json"))
        with open(out, encoding="utf-8") as f:
            self.assertEqual(json.load(f), [{"eventId": "sr:match:1"}])

    def test_missing_both_forms_refuses_by_name(self):
        missing = os.path.join(self.td, "absent.json")
        self.assertFalse(has_path(missing))
        with self.assertRaises(FileNotFoundError):
            copy_json_fixture(missing, os.path.join(self.td, "x.json"))


if __name__ == "__main__":
    unittest.main()
