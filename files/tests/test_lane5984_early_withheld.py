"""Lane 5984: early withheld board census roots, 29 Dec 2026.

The early board withheld on three census defects: early slips
carried no fixture coverage census, the scored-share census
could not derive from early file names, and the early driver
persisted priced candidates only in candidates-only mode.
"""
import json
import os
import sys
import tempfile
import unittest

FILES_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES_DIR)

import merge_early  # noqa: E402
import run_checklist  # noqa: E402
import suite_gate  # noqa: E402


class FixtureCoverageStamp(unittest.TestCase):
    def test_selected_covered_and_named_uncovered(self):
        selections = [{"eventId": "sr:match:1"},
                      {"eventId": "sr:match:2"}]
        legs = [{"eventId": "sr:match:1"}]
        cov = merge_early._fixture_coverage(
            selections, legs,
            {"sr:match:2": "keep_labelled:GOAL_STORY"})
        self.assertEqual(cov["selected"], 2)
        self.assertEqual(cov["covered"], 1)
        self.assertEqual(cov["uncovered"], [{
            "eventId": "sr:match:2",
            "reason": "keep_labelled:GOAL_STORY"}])
        status, _evidence = run_checklist.fixture_coverage_check(
            {"fixture_coverage": cov, "slips": []})
        self.assertEqual(status, "PASS")

    def test_uncovered_without_reason_is_named_not_silent(self):
        cov = merge_early._fixture_coverage(
            [{"eventId": "sr:match:9"}], [], {})
        self.assertEqual(cov["covered"], 0)
        self.assertTrue(cov["uncovered"][0]["reason"])


class EarlyScoredShare(unittest.TestCase):
    def test_derives_from_early_files_and_candidates(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "early_verdicts.json"),
                      "w") as fh:
                json.dump({"verdicts": [
                    {"eventId": "sr:match:1"}]}, fh)
            with open(os.path.join(td, "early_events.json"),
                      "w") as fh:
                json.dump([{"eventId": "sr:match:1",
                            "odds": {"markets": [{
                                "name": "1X2",
                                "outcomes": {"Home": 2.0}}]}}], fh)
            with open(os.path.join(td, "early_candidates.json"),
                      "w") as fh:
                json.dump({"sr:match:1": {"candidates": [{
                    "market": "1X2", "outcome": "Home"}]}}, fh)
            status, evidence = run_checklist.scored_share_for_run(
                td, board_fixtures=1, early=True)
            self.assertNotIn("unavailable", evidence)
            self.assertIn("1 of 1 markets scored", evidence)
            self.assertTrue(os.path.exists(
                os.path.join(td, "scored_share.json")))


class CandidatesPersistedEveryRun(unittest.TestCase):
    def test_run_folder_dump_precedes_candidates_only_exit(self):
        with open(os.path.join(FILES_DIR,
                               "build_early_analysis.py")) as fh:
            src = fh.read()
        dump_at = src.index(
            'os.path.join(BASE, "early_candidates.json")')
        only_at = src.index('EARLY_CANDIDATES_ONLY')
        self.assertLess(dump_at, only_at)

    def test_missing_live_market_is_named_not_a_crash(self):
        # Suite red 29 Dec 2026: the every-run dump called
        # pick_meta_from_label unguarded and the driver died when
        # a priced label had no live market entry.
        with open(os.path.join(FILES_DIR,
                               "build_early_analysis.py")) as fh:
            src = fh.read()
        self.assertIn("market_missing", src)
        self.assertIn("market_missing_reason", src)
        self.assertIn("except ValueError", src)
        # The fallback identity comes from label_to_book, the
        # same identity the verdict binds, never a blank
        # specifier invented for a line that carries one.
        self.assertIn('label_to_book(b["label"])', src)


class SparseSuiteCheckout(unittest.TestCase):
    def test_sparse_checkout_is_named(self):
        with tempfile.TemporaryDirectory() as td:
            files_dir = os.path.join(td, "files")
            os.makedirs(files_dir)
            with self.assertRaises(ValueError) as ctx:
                suite_gate.suite_provenance(files_dir)
            self.assertIn("sparse", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
