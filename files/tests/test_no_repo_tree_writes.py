"""Measurement writers never write into the repository tree.

A board built with the repository files directory as its base used
to dirty the tracked candidate log and drop paired files beside the
code, which then failed the gate clean-tree proof. The writers now
refuse that directory and still write into a real run folder.
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import candidate_log  # noqa: E402
import paired_settlement  # noqa: E402
import three_odds_enhanced  # noqa: E402


class NoRepoTreeWrites(unittest.TestCase):
    def test_candidate_log_refuses_repo_tree(self):
        out = os.path.join(FILES, "candidate_log")
        self.assertIsNone(candidate_log.write_log(
            [{"event_id": "1", "priced": True}], out, "files", force=True))

    def test_paired_refuses_repo_tree(self):
        self.assertIsNone(paired_settlement.record_pending(
            FILES, "2026-12-23", "goal_rush", [], []))
        self.assertIsNone(paired_settlement.record_shadow_slip(
            FILES, "2026-12-23", "goal_rush", [], []))

    def test_three_odds_refuses_repo_tree(self):
        self.assertIsNone(three_odds_enhanced.record_shadow(
            FILES, "2026-12-23", [], []))

    def test_candidate_log_still_writes_run_folder(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "candidate_log")
            written = candidate_log.write_log([], out, "2026-12-23", force=True)
            self.assertTrue(os.path.exists(written["full_log"]))


if __name__ == "__main__":
    unittest.main()
