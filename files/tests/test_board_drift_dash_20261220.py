"""20 Dec 2026 board drift port plus dash generator guard.

The board shipped after run-folder patches that never reached the
repo. These tests pin the ported behaviour and the rule that
generated board text carries no em dash or en dash.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_presentation as bp  # noqa: E402
import refresh_selection_odds as refresh  # noqa: E402
import release_gates  # noqa: E402
import run_checklist  # noqa: E402
import send_feeling_lucky  # noqa: E402

EM = "\u2014"
EN = "\u2013"


class DashGuard(unittest.TestCase):
    def test_clean_dashes_replaces_banned_dashes(self):
        text = "A %s B %s C %s D" % (EM, EN, EM)
        out = bp.clean_dashes(text)
        self.assertNotIn(EM, out)
        self.assertNotIn(EN, out)
        self.assertEqual(out, "A - B - C - D")

    def test_clean_dashes_keeps_hyphen_and_none(self):
        self.assertEqual(bp.clean_dashes("well-known"), "well-known")
        self.assertEqual(bp.clean_dashes(None), "")

    def test_feeling_lucky_message_has_no_banned_dash(self):
        slip = {"date": "2026-12-20", "total_odds": 2.0, "legs": [
            {"home": "A", "away": "B", "market": "Over",
             "outcome": "Over 1.5", "odds": 2.0, "value_edge": 9,
             "confidence": 70, "reason": "form %s strong" % EM}]}
        msg = send_feeling_lucky.build_message(slip, {"code": "ABC123"})
        self.assertNotIn(EM, msg)
        self.assertNotIn(EN, msg)


class DriftPort(unittest.TestCase):
    def test_audit_blocked_reads_exact_leg_audit(self):
        verdict = {
            "evidence_audit_accepted_verdict": "WEAKLY_SUPPORTED",
            "goal_verifier": {"evidence_audit": {
                "verdict": "UNVERIFIABLE"}}}
        self.assertTrue(bp.audit_blocked(verdict))

    def test_no_bet_with_stale_slip_stamp_is_not_a_selection(self):
        card = {"verdict": "NO_BET", "slip_eligible": True,
                "card_label": "No bet"}
        self.assertFalse(release_gates._is_selection_card(card))

    def test_proven_empty_inventory_needs_proof(self):
        with tempfile.TemporaryDirectory() as run:
            cov = {"widening": {"results": [
                {"eventId": "e1", "outcome": "refetched_no_new_markets",
                 "detail_after": 0},
                {"eventId": "e2", "outcome": "refetched_no_new_markets",
                 "detail_after": 3}]}}
            with open(os.path.join(run, "inventory_coverage.json"),
                      "w", encoding="utf-8") as fh:
                json.dump(cov, fh)
            verdicts = [{"eventId": "e1", "verdict": "NO_BET"},
                        {"eventId": "e2", "verdict": "NO_BET"}]
            proof = run_checklist.proven_empty_inventory(run, verdicts)
        self.assertIn("e1", proof)
        self.assertNotIn("e2", proof)

    def test_stale_buffer_relabels_kicked_off(self):
        verdict = {"eventId": "e1", "verdict": "NO_BET",
                   "no_bet_reason_code": "buffer",
                   "no_bet_root_cause": "buffer",
                   "kickoff_wat": "2026-12-20T11:30:00+01:00"}
        now = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)
        refresh.convert_dead_to_no_bet([verdict], now=now)
        self.assertEqual(verdict["no_bet_reason_code"], "kicked_off")
        self.assertEqual(verdict["no_bet_root_cause"], "kicked_off")

    def test_dc_repair_suppresses_stale_triple(self):
        verdict = {"verdict": "SELECTION",
                   "market_family": "double_chance",
                   "outcome": "Home or Draw", "odds": 1.50,
                   "dc_odds": {"1X": 1.20, "12": 1.30, "X2": 1.40},
                   "raw_edge": 5.0, "value_edge": 5.0,
                   "slip_eligible": True}
        priced, suppressed = refresh._repair_dc_selections([verdict])
        self.assertEqual((priced, suppressed), (0, 1))
        self.assertTrue(verdict["edge_suppressed"])


if __name__ == "__main__":
    unittest.main()
