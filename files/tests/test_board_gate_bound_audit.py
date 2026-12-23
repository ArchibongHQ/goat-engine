"""Bound audit label regression, 23 Dec 2026.

A reverted swap ships the swap target pick under KEEP_LABELLED.
The stale evidence audit is UNVERIFIABLE and the bound swap
target audit is WEAKLY_SUPPORTED. The gate label must follow
the bound audit, matching gate_labels, or promotion withholds
the board on an unlabelled audit_unverifiable violation.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate
import coherence_gate


def verdict():
    v = {"verdict": "SELECTION", "home": "Home FC",
         "away": "Away FC", "eventId": "sr:match:1",
         "league": "Premier League",
         "market": "1st Half - Over/Under",
         "specifier": "total=0.5", "outcome": "Over 0.5",
         "market_family": "halves", "odds": 1.47,
         "raw_prob": 68.0, "implied_prob": 63.0,
         "confidence": 65.6, "value_edge": 3.6,
         "raw_edge": 3.6, "level": "Senior",
         "thin_data": False, "story_data_100": 55,
         "goal_verifier": {
             "action": "KEEP_LABELLED",
             "evidence_audit": {
                 "verdict": "UNVERIFIABLE",
                 "accepted_verdict": "UNVERIFIABLE",
                 "evidence_key": {
                     "eventId": "sr:match:1",
                     "market": "Both Halves Under X.5",
                     "outcome": "No", "specifier": "total=1.5",
                     "odds": 1.71}},
             "swap_target_audit": {
                 "verdict": "WEAKLY_SUPPORTED",
                 "accepted_verdict": "WEAKLY_SUPPORTED",
                 "evidence_key": {
                     "eventId": "sr:match:1",
                     "market": "1st Half - Over/Under",
                     "outcome": "Over 0.5",
                     "specifier": "total=0.5", "odds": 1.47}}}}
    return v


class BoundAuditLabel(unittest.TestCase):
    def test_bound_audit_governs_label(self):
        v = verdict()
        coherence_gate.normalise(v)
        violations = board_gate.selection_violations(v)
        self.assertIn("audit_weakly_supported", violations)
        self.assertNotIn("audit_unverifiable", violations)


if __name__ == "__main__":
    unittest.main()
