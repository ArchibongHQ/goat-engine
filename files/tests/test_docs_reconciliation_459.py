#!/usr/bin/env python3
"""Issue 459: docs must not contradict the merged clean-slip gate.

Register and reconciliation doc state: clean floor push-corrected
lb_ev >= -0.218 (Peter 16 Dec 09:15 WAT, PR #445), point EV is
ranking/label only inside that floor, F7 interim fitted calibration
map is live (old 9 to 33 point band table superseded), kickoff
buffer 30 minutes in the booker, GG-No banned like Under with
GG-Yes whitelisted (Peter 16 Dec 13:24 WAT).
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class TestDocsReconciliation459(unittest.TestCase):
    def test_register_states_merged_gate(self):
        reg = _read("files/DIRECTIVE_REGISTER.md")
        self.assertIn("-0.218", reg)
        self.assertIn("clean_lb_ok", reg)
        self.assertIn("F7", reg)
        self.assertIn("superseded", reg.lower())
        self.assertIn("30-minute kickoff buffer", reg)
        self.assertIn("GG-No banned", reg)

    def test_register_no_unqualified_never_blocks_slips(self):
        reg = _read("files/DIRECTIVE_REGISTER.md")
        # The 12 Dec C-plus text must carry the 15/16 Dec exception.
        self.assertIn("except the clean-slip floor", reg)

    def test_reconciliation_doc_exists_and_matches_code(self):
        doc = _read("docs/audit-reconciliation-2026-12-16.md")
        for needle in ("-0.218", "F7_INTERIM_ENABLED", "30",
                       "GG-Yes", "Lottery", "Overnight"):
            self.assertIn(needle, doc)
        self.assertNotIn("\u2014", doc)


class TestReviewerDocs459(unittest.TestCase):
    """Separate reviewer checks: numbers match code constants."""

    def test_floor_and_buffer_match_code(self):
        import leg_parity
        self.assertEqual(leg_parity.CLEAN_LB_FLOOR, -0.218)
        doc = _read("docs/audit-reconciliation-2026-12-16.md")
        self.assertIn(str(leg_parity.CLEAN_LB_FLOOR), doc)


if __name__ == "__main__":
    unittest.main()
