"""Tests for compress_old_runs.py (G.O.A.T. storage fix, Gap A).

Hermetic: everything runs in tmp dirs, never touches ~/workspace/daily-runs.
Run: python3 -m unittest tests.test_compress_old_runs -v
(or via tests/run_tests.py discovery).
"""
import gzip
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import compress_old_runs as cor  # noqa: E402


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class TestCandidates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_json_big_is_candidate(self):
        p = _write(self.root / "a.json", b'{"x": 1}' * 200000)
        self.assertTrue(cor.is_candidate(p))

    def test_small_json_not_candidate(self):
        p = _write(self.root / "a.json", b"{}")
        self.assertFalse(cor.is_candidate(p))

    def test_gz_never_candidate(self):
        p = _write(self.root / "a.json.gz", b"x" * 2_000_000)
        self.assertFalse(cor.is_candidate(p))

    def test_binary_so_not_candidate(self):
        p = _write(self.root / "a.so", b"\x7fELF\x00\x01" + b"\x00" * 2_000_000)
        self.assertFalse(cor.is_candidate(p))

    def test_bak_text_is_candidate(self):
        p = _write(self.root / "events.json.bak", b'{"x": 1}' * 200000)
        self.assertTrue(cor.is_candidate(p))

    def test_bak_binary_not_candidate(self):
        p = _write(self.root / "x.bak", b"\x00\x01\x02" + b"\x00" * 2_000_000)
        self.assertFalse(cor.is_candidate(p))

    def test_unknown_suffix_text_sniff(self):
        p = _write(
            self.root / "report.html.stale-codes-backup",
            b"<html></html>" * 200000,
        )
        self.assertTrue(cor.is_candidate(p))

    def test_jsonl_is_candidate(self):
        p = _write(self.root / "outcomes.jsonl", b'{"a": 1}\n' * 200000)
        self.assertTrue(cor.is_candidate(p))

    def test_venv_skipped_even_if_text(self):
        p = _write(
            self.root / "d" / ".venv" / "lib" / "big.json",
            b'{"x": 1}' * 200000,
        )
        self.assertFalse(cor.is_candidate(p))

    def test_symlink_skipped(self):
        target = _write(self.root / "real.json", b'{"x": 1}' * 200000)
        link = self.root / "link.json"
        link.symlink_to(target)
        self.assertFalse(cor.is_candidate(link))


class TestEligibleFolders(unittest.TestCase):
    def test_cutoff_keeps_today_and_yesterday_raw(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            today = date(2026, 12, 6)
            for d in ["2026-12-04", "2026-12-05", "2026-12-06", "databases"]:
                (root / d).mkdir()
            got = [d.isoformat() for d, _ in cor.eligible_folders(root, today, 2)]
            self.assertEqual(got, ["2026-12-04"])

    def test_non_date_dirs_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "databases").mkdir()
            (root / "2026-12-01").mkdir()
            got = [d.isoformat() for d, _ in
                   cor.eligible_folders(root, date(2026, 12, 6), 2)]
            self.assertEqual(got, ["2026-12-01"])


class TestCompressRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.manifest = self.root / "manifest.jsonl"
        self.log = self.root / "log.txt"

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip_and_manifest_entry(self):
        data = (b'{"eventId": "sr:match:1", "x": "y"}' * 50000)
        p = _write(self.root / "2026-12-03" / "events.json", data)
        ok, o, g, sha_o, sha_g = cor.compress_one(p, None)
        self.assertTrue(ok)
        self.assertEqual(o, len(data))
        self.assertEqual(sha_o, hashlib.sha256(data).hexdigest())
        self.assertFalse(p.exists())
        gz = self.root / "2026-12-03" / "events.json.gz"
        self.assertTrue(gz.exists())
        self.assertEqual(
            hashlib.sha256(gzip.decompress(gz.read_bytes())).hexdigest(),
            sha_o,
        )
        self.assertLess(g, o // 5)  # JSON compresses hard

    def test_restore_verified_against_manifest(self):
        data = b'{"a": 1}' * 200000
        p = _write(self.root / "2026-12-03" / "events.json", data)
        ok, o, g, sha_o, sha_g = cor.compress_one(p, None)
        self.assertTrue(ok)
        with open(self.manifest, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "file": "2026-12-03/events.json",
                "original_bytes": o,
                "compressed_bytes": g,
                "sha256_original": sha_o,
                "sha256_compressed": sha_g,
            }) + "\n")
        gz = self.root / "2026-12-03" / "events.json.gz"
        self.assertEqual(cor.restore(gz, self.root, self.manifest, None), 0)
        self.assertEqual(p.read_bytes(), data)
        self.assertFalse(gz.exists())

    def test_restore_refuses_when_original_exists(self):
        p = _write(self.root / "2026-12-03" / "events.json", b"{}" * 300000)
        gz = self.root / "2026-12-03" / "events.json.gz"
        gz.write_bytes(gzip.compress(b"{}" * 300000))
        self.assertEqual(cor.restore(gz, self.root, self.manifest, None), 0)
        self.assertTrue(gz.exists())  # kept: original was already there


class TestMainDryRun(unittest.TestCase):
    def test_dry_run_never_touches_today_or_yesterday(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            today = date.today()
            for delta in (0, 1, 3):
                d = today - timedelta(days=delta)
                _write(
                    root / d.isoformat() / "events.json",
                    b'{"x": 1}' * 200000,
                )
                # old mtime so the 24h guard does not skip the old folder
                from datetime import datetime as _dt
                os.utime(
                    root / d.isoformat() / "events.json",
                    (0, _dt.combine(
                        today - timedelta(days=10), _dt.min.time()
                    ).timestamp()),
                )
            rc = cor.main([
                "--root", str(root),
                "--manifest", str(root / "m.jsonl"),
                "--log", str(root / "c.log"),
                "--dry-run",
            ])
            self.assertEqual(rc, 0)
            # only the 3-days-old file is listed as a candidate
            self.assertTrue((root / (today - timedelta(days=3)).isoformat()
                             / "events.json").exists())
            self.assertFalse((root / "m.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
