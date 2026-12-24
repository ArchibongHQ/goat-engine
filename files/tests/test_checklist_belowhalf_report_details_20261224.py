"""Regression: 24 Dec 2026 final checklist blockers.

1. Bold 20 was suppressed below half its target with no code and an
   empty violations list, yet book-verify failed it with the empty
   evidence "post-backfill gate violations: ". A recorded below-half
   no-code outcome is an explained shortfall, not a gate violation.
   A gate failure with real violations, or with no explanation at
   all, must still fail.
2. Long internal evidence (checklist rows, board-honesty text) was
   printed as visible prose blocks over the postbooking limit.
   Long evidence must render as a short visible note with the full
   text inside a closed details element.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import build_report
import postbooking_quality
import run_checklist


class TestBelowHalfGateProblem(unittest.TestCase):
    def test_below_half_no_code_is_suppression_defect(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Below half books under its achieved
        # name, so no code beside the record is the discarded
        # suppression shape and must be named.
        entry = {
            "code": None, "booked": 0,
            "post_backfill_gate": {
                "ok": False, "violations": [],
                "below_half": {"achieved_odds": 4.56,
                               "target_odds": 20.0, "legs": 6},
                "shortfall": "below half its 20 odds target",
            },
        }
        problem = run_checklist.post_backfill_gate_problem(
            "Bold 20", entry)
        self.assertIn("achieved name", problem)

    def test_real_violations_still_fail(self):
        entry = {
            "code": None,
            "post_backfill_gate": {
                "ok": False, "violations": ["family cap breached"],
                "below_half": {"achieved_odds": 4.56,
                               "target_odds": 20.0, "legs": 6},
            },
        }
        problem = run_checklist.post_backfill_gate_problem(
            "Bold 20", entry)
        self.assertIn("family cap breached", problem)

    def test_unexplained_gate_failure_still_fails(self):
        entry = {"code": None,
                 "post_backfill_gate": {"ok": False, "violations": []}}
        problem = run_checklist.post_backfill_gate_problem(
            "Bold 20", entry)
        self.assertIn("no violation or shortfall recorded", problem)

    def test_below_half_with_a_code_passes(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. A code under the achieved name is
        # the expected shape.
        entry = {
            "code": "ABC123",
            "post_backfill_gate": {
                "ok": False, "violations": [],
                "below_half": {"achieved_odds": 4.56,
                               "target_odds": 20.0, "legs": 6},
            },
        }
        self.assertIsNone(
            run_checklist.post_backfill_gate_problem("Bold 20", entry))

    def test_passing_gate_is_no_problem(self):
        entry = {"code": "ABC123",
                 "post_backfill_gate": {"ok": True, "violations": []}}
        self.assertIsNone(
            run_checklist.post_backfill_gate_problem("Steady 5", entry))


class TestLongEvidenceRendering(unittest.TestCase):
    def test_long_evidence_goes_into_closed_details(self):
        text = "fixture coverage detail " * 80
        cell = build_report.evidence_cell(text)
        self.assertIn("<details>", cell)
        self.assertIn(text.strip()[:60], cell)
        blocks = postbooking_quality._visible_text_blocks(
            "<table><tr><td>%s</td></tr></table>" % cell)
        self.assertTrue(blocks)
        self.assertLessEqual(
            max(len(b) for b in blocks),
            postbooking_quality.MAX_VISIBLE_TEXT_BLOCK)

    def test_short_evidence_stays_visible(self):
        cell = build_report.evidence_cell("all 56 fixtures priced")
        self.assertNotIn("<details>", cell)
        self.assertIn("all 56 fixtures priced", cell)

    def test_details_block_keeps_full_text_closed(self):
        text = "Odds retrieved detail line\n" * 60
        block = build_report.details_block("Board honesty", text)
        self.assertIn("<details>", block)
        visible = postbooking_quality._visible_text_blocks(block)
        self.assertLessEqual(
            max(len(b) for b in visible),
            postbooking_quality.MAX_VISIBLE_TEXT_BLOCK)


if __name__ == "__main__":
    unittest.main()
