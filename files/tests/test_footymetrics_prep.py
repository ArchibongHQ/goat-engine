#!/usr/bin/env python3
"""Regression tests for the canonical FootyMetrics prep script.

footymetrics_prep.py existed only as run-folder copies (8-14 Dec
2026), each hardcoding its own WORK/DATE; copying one forward
without editing would write the previous day's output names, and no
live/repo copy existed for the prep to seed from. These tests pin:
date from the run-folder basename (explicit --date wins), no
hardcoded run-folder date in the source, the exact/compact/loose
matching tiers and dated output files, the index-fetch-failure
path (exit 0, 0 matched), and unreadable fixtures (exit 1).
No network: curl_get is stubbed.
Run (from files/): python3 tests/test_footymetrics_prep.py
"""
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import footymetrics_prep as fm

INDEX_HTML = """
<a href="/leagues/3-premier-league">Premier League</a>
<a href="/leagues/8-ligue-1">Ligue 1</a>
<a href="/leagues/10-liga-portugal">Liga Portugal</a>
"""


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class TestFootymetricsPrep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = os.path.join(self.tmp.name, "2026-12-15")
        os.makedirs(self.work)

    def tearDown(self):
        self.tmp.cleanup()

    def _fixtures(self, leagues):
        _write(os.path.join(self.work, "fixtures.json"),
               json.dumps([{"league": lg} for lg in leagues]))

    def _fake_curl(self, index_ok=True):
        def fake(url, out_path, max_attempts=3):
            if url.endswith("/leagues"):
                if not index_ok:
                    return False
                _write(out_path, INDEX_HTML)
            else:
                _write(out_path, "<html>league</html>")
            return True
        return fake

    def test_date_comes_from_run_folder_basename(self):
        self.assertEqual(fm.resolve_run_date(self.work), "2026-12-15")
        self.assertEqual(
            fm.resolve_run_date(self.work, "2026-12-20"), "2026-12-20")
        with self.assertRaises(ValueError):
            fm.resolve_run_date(self.work, "15-12-2026")

    def test_no_hardcoded_run_date_in_source(self):
        src = open(fm.__file__, encoding="utf-8").read()
        self.assertIsNone(re.search(r"daily-runs/20\d\d-\d\d-\d\d", src))
        self.assertIsNone(re.search(r'^DATE = "20', src, flags=re.M))

    def test_matching_tiers_and_dated_outputs(self):
        # exact: Premier League; compact: Ligue1; loose: Liga Portugal 2
        self._fixtures(["Premier League", "Ligue1", "Liga Portugal 2",
                        "Obscure Cup"])
        with mock.patch.object(fm, "curl_get", self._fake_curl()):
            rc = fm.main(["--run-dir", self.work])
        self.assertEqual(rc, 0)
        out = json.load(open(os.path.join(
            self.work, "footymetrics_prep_2026-12-15.json")))
        self.assertEqual(out["date"], "2026-12-15")
        self.assertTrue(out["index_ok"])
        self.assertEqual(out["leagues_indexed"], 3)
        self.assertEqual(out["matched"], 3)
        self.assertEqual(out["matched_exact"], 1)
        self.assertEqual(out["matched_compact"], 1)
        self.assertEqual(len(out["loose_matches"]), 1)
        self.assertEqual(out["loose_matches"][0]["fixture"],
                         "Liga Portugal 2")
        self.assertEqual(out["pages_fetched"], 3)
        self.assertEqual(out["failed"], 0)
        self.assertEqual(out["unmatched_fixture_leagues"], ["Obscure Cup"])
        self.assertTrue(os.path.isfile(os.path.join(
            self.work, "footymetrics_prep_2026-12-15.log")))
        for name in out["page_files"]:
            self.assertTrue(os.path.isfile(
                os.path.join(self.work, "raw", name)))

    def test_index_fetch_failure_continues_with_zero_matched(self):
        self._fixtures(["Premier League"])
        with mock.patch.object(fm, "curl_get", self._fake_curl(False)):
            rc = fm.main(["--run-dir", self.work, "--date", "2026-12-16"])
        self.assertEqual(rc, 0)
        out = json.load(open(os.path.join(
            self.work, "footymetrics_prep_2026-12-16.json")))
        self.assertEqual(out["date"], "2026-12-16")
        self.assertFalse(out["index_ok"])
        self.assertEqual(out["matched"], 0)
        self.assertEqual(out["failed"], 1)

    def test_unreadable_fixtures_exit_1(self):
        with mock.patch.object(fm, "curl_get", self._fake_curl()):
            rc = fm.main(["--run-dir", self.work])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
