#!/usr/bin/env python3
"""Tests for the per-run sidecar archive (D-16).

Covers: snapshot naming + hash correctness, two runs in one day both
surviving (the first is never destroyed by the second), tamper
detection, archiving that never raises, and the retention policy
(indefinite — D-16 adopts the mechanism, not the 45-day policy).

Run from the pipeline files dir:
    python3 -m unittest tests.test_sidecar_archive -v
(or via tests/run_tests.py with the full suite.)
"""
import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import sidecar_archive  # noqa: E402
from sidecar_archive import (  # noqa: E402
    SIDECAR_KEEP_DAYS,
    archive_sidecar,
    snapshot_filename,
    verify_sidecar,
)

T0 = datetime(2026, 12, 10, 6, 0, 12, tzinfo=timezone.utc)
T1 = datetime(2026, 12, 10, 12, 30, 0, tzinfo=timezone.utc)


class TestSidecarArchive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="d16-sidecar-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run_dir = os.path.join(self.tmp, "2026-12-10")
        os.makedirs(self.run_dir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_capture(self, name, obj):
        path = os.path.join(self.run_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return path

    def test_archive_writes_gz_and_matching_hash(self):
        src = self._write_capture("fixtures.json", {"a": [1, 2, 3]})
        res = archive_sidecar(src, self.run_dir, utc_now=T0)
        self.assertTrue(res["ok"], res)
        self.assertTrue(os.path.isfile(res["snapshot"]))
        self.assertTrue(os.path.isfile(res["sha_path"]))
        # The hash file holds the full sha256 as bare hex (ORACLE's
        # format: hash of the raw capture bytes, not the .gz container).
        with open(res["sha_path"], encoding="utf-8") as f:
            self.assertEqual(f.read(), res["sha256"] + "\n")
        # Decompressed bytes are the capture, byte for byte.
        with open(res["snapshot"], "rb") as f:
            raw = gzip.decompress(f.read())
        with open(src, "rb") as f:
            self.assertEqual(raw, f.read())
        self.assertEqual(hashlib.sha256(raw).hexdigest(), res["sha256"])
        self.assertTrue(verify_sidecar(res["snapshot"], res["sha_path"]))

    def test_filename_shape(self):
        name = snapshot_filename("fixtures", "2026-12-10",
                                 "20261210T060012Z", "a1b2c3d4e5f6")
        self.assertEqual(
            name, "fixtures_2026-12-10_20261210T060012Z_a1b2c3d4e5f6.json.gz")

    def test_two_runs_same_day_both_survive(self):
        # Run 1 (06:00) and run 2 (midday) archive different captures.
        src = self._write_capture("events.json", {"run": 1, "legs": [1]})
        first = archive_sidecar(src, self.run_dir, utc_now=T0)
        self.assertTrue(first["ok"], first)
        with open(first["snapshot"], "rb") as f:
            first_bytes = f.read()
        src = self._write_capture("events.json", {"run": 2, "legs": [1, 2]})
        second = archive_sidecar(src, self.run_dir, utc_now=T1)
        self.assertTrue(second["ok"], second)
        # Different content -> different snapshot name; both exist.
        self.assertNotEqual(first["snapshot"], second["snapshot"])
        self.assertTrue(os.path.isfile(first["snapshot"]))
        self.assertTrue(os.path.isfile(second["snapshot"]))
        # The first snapshot is untouched by the second run.
        with open(first["snapshot"], "rb") as f:
            self.assertEqual(f.read(), first_bytes)
        self.assertTrue(verify_sidecar(first["snapshot"]))
        self.assertTrue(verify_sidecar(second["snapshot"]))

    def test_verify_detects_tampering(self):
        src = self._write_capture("fixtures.json", {"a": 1})
        res = archive_sidecar(src, self.run_dir, utc_now=T0)
        self.assertTrue(verify_sidecar(res["snapshot"]))
        # Flip a byte inside the compressed snapshot: verification fails.
        with open(res["snapshot"], "r+b") as f:
            f.seek(20)
            byte = f.read(1)
            f.seek(20)
            f.write(bytes([byte[0] ^ 0xFF]))
        self.assertFalse(verify_sidecar(res["snapshot"]))
        # A corrupted hash file also fails (and never raises).
        with open(res["sha_path"], "w", encoding="utf-8") as f:
            f.write("0" * 64 + "\n")
        self.assertFalse(verify_sidecar(res["snapshot"]))

    def test_verify_missing_files_is_false_not_raise(self):
        self.assertFalse(verify_sidecar(
            os.path.join(self.run_dir, "sidecar", "nope.json.gz")))
        self.assertFalse(verify_sidecar(
            os.path.join(self.run_dir, "sidecar", "nope.json.gz"),
            os.path.join(self.run_dir, "sidecar", "nope.json.gz.sha256")))

    def test_archive_missing_source_returns_not_ok(self):
        res = archive_sidecar(os.path.join(self.run_dir, "gone.json"),
                              self.run_dir, utc_now=T0)
        self.assertFalse(res["ok"])
        self.assertIn("error", res)

    def test_retention_is_indefinite(self):
        # D-16 adopts the mechanism, not the 45-day policy: the
        # GOAT AI side keeps run data indefinitely. None = no pruning.
        self.assertIsNone(SIDECAR_KEEP_DAYS)

    def test_gzip_is_deterministic(self):
        src = self._write_capture("fixtures.json", {"a": [1, 2, 3]})
        one = archive_sidecar(src, self.run_dir, utc_now=T0)
        two = archive_sidecar(src, self.run_dir, utc_now=T0)
        self.assertTrue(one["ok"] and two["ok"])
        self.assertEqual(one["snapshot"], two["snapshot"])
        with open(one["snapshot"], "rb") as f:
            self.assertEqual(one["gz_bytes"], len(f.read()))
        self.assertEqual(one["sha256"], two["sha256"])

    def test_run_date_defaults_to_folder_name(self):
        src = self._write_capture("fixtures.json", {"a": 1})
        res = archive_sidecar(src, self.run_dir, utc_now=T0)
        self.assertIn("2026-12-10", os.path.basename(res["snapshot"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
