"""F-326 coherence gate tests (fresh-board audit 03/04)."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate
import coherence_gate


def sel(**kw):
    v = {"verdict": "SELECTION", "home": "A", "away": "B",
         "eventId": "sr:match:1", "market": "Over/Under",
         "outcome": "Over 2.5", "market_family": "totals",
         "odds": 1.8, "raw_prob": 65.0, "implied_prob": 52.0,
         "confidence": 68.0, "value_edge": 16.0, "raw_edge": 13.0,
         "level": "Senior",
         # F-330 mandatory honesty fields: fresh odds_check + scores
         "score_breakdown": {"data": 85, "news": 100},
         "story_data_100": 75, "story_thin_data": False,
         "story_pick": {"market": "Over/Under", "outcome": "Over 2.5"},
         "odds_check": {"book_odds": 1.8},
         "odds_retrieved_at": (datetime.now(timezone.utc)
                               - timedelta(minutes=30)).isoformat(),
         "news_rows_verified": 3, "xg_kind": "none"}
    v.update(kw)
    return v


class TestCoherence(unittest.TestCase):
    def test_uplift_never_credited(self):
        v = sel()
        coherence_gate.normalise(v)
        self.assertLessEqual(v["c_hat"], v["raw_prob"])
        self.assertEqual(v["confidence"], v["c_hat"])
        self.assertAlmostEqual(v["value_edge"],
                               v["c_hat"] - v["implied_prob"], places=1)
        self.assertEqual(v["edge_basis"], "calibrated_ev")

    def test_raw_nonpositive_labelled_not_blocked(self):
        # F-351 C-plus: coherence violations label + penalty-rank;
        # the assigned story market stands, never No bet.
        v = sel(raw_prob=50.0, confidence=55.0, value_edge=3.0)
        board_gate.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertIn("raw_edge_nonpositive", v["gate_labels"])
        self.assertIn("negative_ev", v["gate_labels"])
        self.assertGreater(v["ranking_penalty_pts"], 0)
        self.assertTrue(v["slip_eligible"])
        self.assertIsNone(v["no_bet_reason_code"])

    def test_negative_ev_blocked(self):
        # c_hat 65 at odds 1.4 -> EV negative despite positive edge pts
        v = sel(odds=1.4)
        coherence_gate.normalise(v)
        self.assertLess(v["ev_value"], 0)
        self.assertIn("negative_ev",
                      coherence_gate.coherence_violations(v))

    def test_both_halves_shrunk(self):
        v = sel(market_family="both_halves", market="Both Halves Under X.5",
                outcome="No", raw_prob=90.0, both_halves_rate=0.90,
                both_halves_n_home=10, both_halves_n_away=10,
                implied_prob=69.0, odds=1.33)
        coherence_gate.normalise(v)
        self.assertLess(v["raw_prob"], 90.0)  # toward 0.65 prior
        self.assertEqual(v["raw_prob_unshrunk"], 90.0)

    def test_evidence_delta_labelled_not_blocked(self):
        # F-351 C-plus: evidence delta is a label + ranking
        # penalty, not a block. Audit 18 Dec 2026: the audit must
        # be bound to the shipped pick, or its delta is ignored
        # and the label downgrades to UNVERIFIABLE.
        audit = {"delta_pts": 12.0, "verdict": "SUPPORTED"}
        v = sel(goal_verifier={"evidence_audit": audit})
        coherence_gate.stamp_evidence_audit(audit, v)
        self.assertIn("evidence_delta_gt_10",
                      coherence_gate.coherence_violations(v))
        board_gate.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertIn("evidence_delta_gt_10", v["gate_labels"])
        self.assertGreater(v["ranking_penalty_pts"], 0)
        self.assertTrue(v["slip_eligible"])

    def test_dc_single_basis_printed(self):
        v = sel(market_family="double_chance",
                market="2nd Half - Double Chance",
                outcome="Home or Draw", raw_prob=75.0,
                implied_prob=70.0, odds=1.35, edge_basis="implied")
        coherence_gate.normalise(v)
        self.assertEqual(v["edge_basis"], "calibrated_ev")
        self.assertEqual(v["p_push"], 0.0)
        # F-351: 2nd-half claim shrunk toward implied (75 -> 71.8)
        self.assertIn("P(win)=71.8%", v["dc_basis"])

    def test_odds_implied_only_blocked(self):
        v = sel(lambda_source="odds-implied")
        self.assertIn("odds_implied_only",
                      coherence_gate.coherence_violations(v))

    def test_fallthrough_story_directed_only(self):
        v = sel(raw_prob=50.0)  # violating pick, no story pick
        cand = {"cands": [{"market": "BTTS", "outcome": "Yes",
                           "family": "btts", "odds": 1.9,
                           "confidence": 60.0, "value_edge": 8.0,
                           "edge": 9.0, "imp": 50.0}]}
        self.assertIsNone(board_gate.fallthrough_candidate(v, cand))
        cand["cands"][0]["story_aligned"] = True
        self.assertIsNotNone(board_gate.fallthrough_candidate(v, cand))

    def test_normalise_claimed_edge_and_p_win_follow_shipped_basis(self):
        # 23 Dec 2026 revised board R33: claimed edge was stamped
        # pre-shrink and p_win_pct undiscounted, so shipped legs
        # failed probability truth although the pick was coherent.
        v = sel(market="1st Half - Double Chance",
                outcome="Draw or Away", market_family="halves",
                odds=1.5, raw_prob=80.7, implied_prob=67.1)
        coherence_gate.normalise(v)
        self.assertAlmostEqual(
            v["claimed_raw_edge_pts"],
            round(v["raw_prob"] - v["implied_prob"], 1), places=1)
        self.assertEqual(v["p_win_pct"], v["c_hat"])
        self.assertAlmostEqual(
            v["p_win_pct"] + v["p_push_pct"] + v["p_lose_pct"],
            100.0, places=1)
        # Quarantine still judges the pre-shrink claim.
        self.assertGreater(coherence_gate.claimed_raw_edge(v),
                           v["claimed_raw_edge_pts"])

    def test_normalise_edge_live_follows_raw_edge(self):
        # 29 Dec 2026 withheld board R33: seven legs carried a
        # stale edge_live_pts beside the recomputed raw_edge.
        v = sel(market="Away To Win Both Halves", outcome="No",
                odds=1.03, raw_prob=93.8, implied_prob=95.7,
                edge_live_pts=-6.2)
        coherence_gate.normalise(v)
        self.assertEqual(v["edge_live_pts"], v["raw_edge"])
        self.assertEqual(v["edge_live_pts"],
                         v["claimed_raw_edge_pts"])

    def test_normalise_suppressed_edge_stays_suppressed(self):
        # 29 Dec 2026 withheld board R33: a push-split-unknown
        # pick pricing suppressed regained claim fields and slip
        # eligibility in normalise.
        v = sel(market="Handicap", outcome="Away (+2.0)",
                market_family="handicap", odds=1.07, raw_prob=89.1,
                implied_prob=91.9, edge_suppressed=True,
                edge_suppressed_reason="push_split_unknown",
                slip_eligible=True)
        coherence_gate.normalise(v)
        self.assertTrue(v["edge_suppressed"])
        for field in ("raw_edge", "value_edge", "edge_live_pts",
                      "claimed_raw_edge_pts", "ev_value",
                      "ev_printed_pts"):
            self.assertIsNone(v[field], field)
        self.assertFalse(v["slip_eligible"])

    def test_normalise_suppressed_dc_no_claim_leak(self):
        # Review of 167b5117: suppression cleared six fields, then
        # later restamps revived dc_basis EV text, lb_ev, signed
        # mirrors and the returned ev_value.
        v = sel(market="Double Chance", outcome="1X",
                market_family="double_chance", odds=1.2,
                raw_prob=85.0, implied_prob=80.0,
                edge_suppressed=True,
                edge_suppressed_reason="dc_no_actual_triple",
                slip_eligible=True, lb_ev=0.05,
                dc_basis="unconditional EV: EV=9.9 pts")
        out = coherence_gate.normalise(v)
        self.assertIsNone(out["ev_value"])
        self.assertIsNone(v["lb_ev"])
        self.assertEqual(v["lb_ev_presuppression"], 0.05)
        # Review of 670c1003: the audit restamp also stamps the
        # related lower-bound and ranking fields, so a suppressed
        # pick could still rank on a withdrawn claim.
        for field in ("lb_chance", "lb_rank_score", "lb_sd",
                      "lb_shrink_weight", "lb_basis",
                      "live_rank_score"):
            self.assertIsNone(v[field], field)
        self.assertNotIn("EV=", v.get("dc_basis") or "")
        self.assertEqual(v["ev_basis"], "suppressed")
        self.assertEqual(v["edge_basis"], "suppressed")
        self.assertFalse(v["slip_eligible"])

    def test_normalise_push_split_unknown_no_lb_claim_leak(self):
        # Push-split-unknown suppression with no incoming lb_ev:
        # a restamp-created lb_ev must be cleared, never
        # relabelled as the presuppression value, and no
        # lower-bound or ranking claim may survive.
        v = sel(market="Handicap", outcome="Away (+2.0)",
                market_family="handicap", odds=1.07, raw_prob=89.1,
                implied_prob=91.9, edge_suppressed=True,
                edge_suppressed_reason="push_split_unknown",
                slip_eligible=True)
        coherence_gate.normalise(v)
        self.assertTrue(v["edge_suppressed"])
        for field in ("lb_ev", "lb_chance", "lb_rank_score",
                      "lb_sd", "lb_shrink_weight", "lb_basis",
                      "live_rank_score"):
            self.assertIsNone(v[field], field)
        self.assertIsNone(v.get("lb_ev_presuppression"))
        self.assertFalse(v["slip_eligible"])


if __name__ == "__main__":
    unittest.main()
