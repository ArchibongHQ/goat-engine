#!/usr/bin/env python3
"""Scorecard wiring: preview-search record reaches the night board.

Every fixture is owed a preview search and the count is recorded in
preview_search_<date>.json (searched_ok: eventId to count found).
The night board must surface it, name the fixtures a search found
nothing for, and flag where the verdict rows carry a different
count from the search file. On 17 Dec 2026 the file held 83
searched fixtures (80 with 3 previews, 1 with 1, 2 with none)
while the verdict rows showed 6 fixtures at zero: 4 counts never
reached the verdicts, and no board showed the gap.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
import build_scorecard as builder


def _run_dir(tmp, preview=None, verdicts=None):
    run = os.path.join(tmp, "2026-12-17")
    os.makedirs(run)
    with open(os.path.join(run, "verdicts.json"), "w") as f:
        json.dump({"verdicts": verdicts or []}, f)
    if preview is not None:
        with open(os.path.join(run, "preview_search_2026-12-17.json"),
                  "w") as f:
            json.dump(preview, f)
    return run


VERDICTS = [
    {"eventId": "sr:match:11", "home": "Alpha", "away": "Beta",
     "previews_found": 3},
    {"eventId": "sr:match:12", "home": "Gamma", "away": "Delta",
     "previews_found": 0},
    {"eventId": "sr:match:13", "home": "Epsilon", "away": "Zeta",
     "previews_found": 0},
    {"eventId": "sr:match:14", "home": "Eta", "away": "Theta",
     "previews_found": 0},
]
PREVIEW = {
    "searched_ok": {"sr:match:11": 3, "sr:match:12": 0,
                    "sr:match:13": 3},
    "previews": {"sr:match:11": [{}, {}, {}], "sr:match:12": [],
                 "sr:match:13": [{}, {}, {}]},
}


class TestScorecardPreviewSearchWiring(unittest.TestCase):
    def test_record_rendered_with_zero_and_mismatch_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, PREVIEW, VERDICTS), "main"))
        self.assertIn("Preview search", doc)
        self.assertIn("3 of 4", doc)          # verdict fixtures searched
        self.assertIn("Gamma", doc)           # searched, found none
        self.assertIn("Eta", doc)             # never searched
        self.assertIn("Epsilon", doc)         # count mismatch named
        self.assertIn("sr:match:13", doc)

    def test_missing_file_is_honest_not_full_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, None, VERDICTS), "main"))
        self.assertIn("Preview search", doc)
        self.assertIn("not available", doc)
        self.assertIn("never read as every fixture searched", doc)

    def test_counts_derived_not_trusted(self):
        # A file claiming full coverage in a summary field must not
        # override the per-fixture counts it actually carries.
        preview = dict(PREVIEW, searched=4, coverage_pct=100.0)
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, preview, VERDICTS), "main"))
        self.assertIn("3 of 4", doc)
        self.assertNotIn("100.0%", doc)

    def test_all_searched_with_previews_reads_plainly(self):
        verdicts = [dict(v, previews_found=3) for v in VERDICTS]
        preview = {"searched_ok": {v["eventId"]: 3 for v in VERDICTS}}
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, preview, verdicts), "main"))
        self.assertIn("4 of 4", doc)
        self.assertIn("found none: none", doc)

    def test_hostile_values_escaped_and_typed(self):
        verdicts = [{"eventId": "sr:match:11",
                     "home": "<b>Alpha</b>", "away": "Beta",
                     "previews_found": "3"}]
        preview = {"searched_ok": {"sr:match:11": 0,
                                   "sr:match:99": "<script>x</script>",
                                   "sr:match:98": True,
                                   "sr:match:97": -2}}
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, preview, verdicts), "main"))
        self.assertNotIn("<b>Alpha</b>", doc)
        self.assertIn("&lt;b&gt;Alpha&lt;/b&gt;", doc)
        self.assertNotIn("<script>x</script>", doc)
        self.assertIn("not recorded", doc)


if __name__ == "__main__":
    unittest.main()
