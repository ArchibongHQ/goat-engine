#!/usr/bin/env python3
"""Regression tests for prep seeding (files/prep_football_data.py).

The 13 Dec 2026 prep copy hardcoded its run date and assumed
football_data_refresh_<date>/refresh.py already existed; its first
run failed on the missing refresh.py, and copying it forward would
have refreshed the wrong day. These tests pin: date from the run
folder basename, seeding of loader/refresh + both refresh.py dirs,
and stale copied-forward modules being overwritten from live.
No network: seeding only.
Run (from files/): python3 tests/test_prep_football_data.py
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import prep_football_data as prep


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def _read(path):
    with open(path) as f:
        return f.read()


class TestPrepSeeding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.live = os.path.join(self.tmp.name, "live")
        self.work = os.path.join(self.tmp.name, "2026-12-15")
        _write(os.path.join(self.live, "football_data_loader.py"), "LOADER2")
        _write(os.path.join(self.live, "football_data_refresh.py"), "REFRESH2")
        self._old = os.environ.get("GOAT_LIVE_FILES")
        os.environ["GOAT_LIVE_FILES"] = self.live

    def tearDown(self):
        if self._old is None:
            os.environ.pop("GOAT_LIVE_FILES", None)
        else:
            os.environ["GOAT_LIVE_FILES"] = self._old
        self.tmp.cleanup()

    def test_date_comes_from_run_folder_basename(self):
        self.assertEqual(prep.resolve_run_date(self.work), "2026-12-15")
        self.assertEqual(
            prep.resolve_run_date(self.work, "2026-12-20"), "2026-12-20")
        with self.assertRaises(ValueError):
            prep.resolve_run_date(self.work, "15-12-2026")

    def test_seed_into_empty_run_folder(self):
        report = prep.seed(self.work, "2026-12-15")
        self.assertEqual(report["live_dir"], self.live)
        self.assertEqual(
            _read(os.path.join(self.work, "football_data_loader.py")),
            "LOADER2")
        for sub in ("football_data_refresh_2026-12-15", "football_data"):
            self.assertEqual(
                _read(os.path.join(self.work, sub, "refresh.py")),
                "REFRESH2")

    def test_stale_copied_forward_modules_are_overwritten(self):
        _write(os.path.join(self.work, "football_data_loader.py"), "STALE")
        _write(os.path.join(self.work, "football_data_refresh.py"), "STALE")
        _write(os.path.join(self.work, "football_data", "refresh.py"),
               "STALE")
        report = prep.seed(self.work, "2026-12-15")
        self.assertEqual(report["files"]["football_data_loader.py"],
                         "copied")
        self.assertEqual(
            _read(os.path.join(self.work, "football_data", "refresh.py")),
            "REFRESH2")
        again = prep.seed(self.work, "2026-12-15")
        self.assertTrue(all(v == "in_sync"
                            for v in again["files"].values()))


if __name__ == "__main__":
    unittest.main()
