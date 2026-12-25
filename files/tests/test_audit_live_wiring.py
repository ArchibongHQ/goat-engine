#!/usr/bin/env python3
"""Audit shadow->live wiring (14 Dec 2026): each formerly record-only
slice executes in the driver/selection path, with kill switches, and
evidence-gated claims stay gated (w_hat not applied, corners/APWin
unpromoted, fitted calibration never auto-applied)."""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
import audit_live_wiring as alw


def verdict(eid="E1", conf=75, odds=1.60, combined=70.0, xg="real",
            family="totals"):
    return {"eventId": eid, "verdict": "SELECTION", "market": "Over/Under",
            "outcome": "Over 1.5", "market_family": family,
            "confidence": conf, "raw_prob": conf + 2, "odds": odds,
            "implied_prob": 100.0 / odds - 3, "combined_score": combined,
            "thin_data": False, "verdict_data_score": 80,
            # Slice 5: news delta needs verified rows behind it.
            "news_rows_verified": 2,
            "xg_kind": xg, "kickoff_wat": "2026-12-15 15:00",
            "score_breakdown": {"edge": 60, "confidence": conf, "data": 80,
                                "lowvar": 70, "news": 90,
                                "weights": {"edge": 0.40, "confidence": 0.20,
                                            "data": 0.15, "lowvar": 0.15,
                                            "news": 0.10}}}


CANDS = {"E1": {"cands": [
    {"market": "Over/Under", "outcome": "Over 1.5", "family": "totals",
     "odds": 1.60, "raw": 77, "imp": 59.5},
    {"market": "Over/Under", "outcome": "Under 2.5", "family": "totals",
     "odds": 1.50, "raw": 80, "imp": 63.0},
]}}


class ApplyLiveTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="audit_live_")
        with open(os.path.join(self.dir, "information_test.json"), "w") as fh:
            json.dump({"w_hat": 0.0, "n_primary": 872, "days_primary": 9,
                       "by_family": {"totals": {"n": 91, "days": 9},
                                     "asian_handicap": {"n": 400}}}, fh)

    def test_stamps_every_live_item(self):
        v = verdict()
        rep = alw.apply_live([v], CANDS, self.dir, "2026-12-15", env={})
        self.assertEqual(rep["track"], "live")
        for field in ("lb_chance", "lb_ev", "lb_rank_score",
                      "live_rank_score", "weights_shrunk_score",
                      "weights_equal_score", "news_neutral_score",
                      "news_delta_pts", "cal_rung", "cal_family_n",
                      "cal_applied", "confidence_calibrated", "xg_bucket",
                      "lb_best_market", "lb_agrees_with_pick"):
            self.assertIn(field, v, field)
        self.assertEqual(v["cal_rung"], "identity_only")  # n=91 < 100
        self.assertEqual(v["cal_applied"], "identity")
        self.assertEqual(v["confidence_calibrated"], v["confidence"])
        self.assertEqual(v["xg_bucket"], "xg_real")
        self.assertTrue(v["lb_agrees_with_pick"])  # Under excluded
        self.assertGreater(v["news_delta_pts"], 0)  # news 90 > neutral
        self.assertTrue(os.path.exists(
            os.path.join(self.dir, "audit_live_report.json")))
        # gated claims stay gated
        self.assertFalse(rep["claims"]["edge_claim_allowed"])
        self.assertFalse(rep["claims"]["w_hat_applied_live"])
        self.assertEqual(rep["claims"]["w_hat"], 0.0)

    def test_fitted_calibration_never_auto_applied(self):
        v = verdict(family="asian_handicap")  # n=400: eligible rung
        alw.apply_live([v], {}, self.dir, "2026-12-15", env={})
        self.assertEqual(v["cal_rung"], "beta_platt_eligible")
        self.assertEqual(v["cal_applied"], "identity")

    def test_lb_ranking_input_reorders(self):
        # Same combined score; the pick with the worse bound ranks lower.
        good = verdict("E1", conf=80, odds=1.60)
        bad = verdict("E2", conf=55, odds=1.60)
        alw.apply_live([good, bad], {}, self.dir, "2026-12-15", env={})
        self.assertGreater(good["lb_ev"], bad["lb_ev"])
        self.assertGreater(good["live_rank_score"], bad["live_rank_score"])
        ranked = sorted([bad, good],
                        key=lambda v: -v["live_rank_score"])
        self.assertEqual(ranked[0]["eventId"], "E1")

    def test_xg_fallback_widens_sd_and_buckets(self):
        real = verdict("E1", xg="real")
        fall = verdict("E2", xg="none")
        rep = alw.apply_live([real, fall], {}, self.dir, "2026-12-15",
                             env={})
        self.assertEqual(fall["xg_bucket"], "xg_fallback")
        self.assertGreater(fall["lb_sd"], real["lb_sd"])
        self.assertLess(fall["lb_ev"], real["lb_ev"])
        self.assertEqual(rep["xg_buckets"],
                         {"xg_real": 1, "xg_fallback": 1})

    def test_kill_switches(self):
        v = verdict()
        rep = alw.apply_live([v], CANDS, self.dir, "2026-12-15",
                             env={"GOAT_AUDIT_LIVE": "0"})
        self.assertEqual(rep["killed"], "GOAT_AUDIT_LIVE")
        self.assertNotIn("lb_ev", v)
        v2 = verdict()
        alw.apply_live([v2], CANDS, self.dir, "2026-12-15",
                       env={"GOAT_AUDIT_LB_RANKING": "0"})
        self.assertNotIn("lb_ev", v2)
        self.assertNotIn("live_rank_score", v2)
        self.assertIn("cal_rung", v2)  # other items still live

    def test_ledger_verified_and_broken(self):
        import daily_bundle_ledger as ledger
        path = os.path.join(self.dir, "bundle_ledger.jsonl")
        bundle = {"date": "2026-12-15", "picks": [{"eventId": "E1"}]}
        ledger.append_commitment(path, bundle,
                                 committed_at="2026-12-15T00:00:00Z",
                                 env={"GOAT_BUNDLE_LEDGER": "on"})
        rep = alw.apply_live([verdict()], {}, self.dir, "2026-12-15",
                             env={})
        self.assertEqual(rep["ledger"]["status"], "verified")
        self.assertEqual(rep["ledger"]["entries"], 1)
        with open(path) as fh:
            entry = json.loads(fh.read())
        entry["picks"] = 99  # tamper
        with open(path, "w") as fh:
            fh.write(json.dumps(entry) + "\n")
        rep = alw.apply_live([verdict()], {}, self.dir, "2026-12-15",
                             env={})
        self.assertEqual(rep["ledger"]["status"], "broken")
        self.assertTrue(rep["ledger"]["problems"])


class BoardAndSlipTest(unittest.TestCase):
    def test_joint_fallback_and_board_section(self):
        import build_report
        run_dir = tempfile.mkdtemp(prefix="audit_live_board_")
        v = verdict()
        alw.apply_live([v], CANDS, run_dir, "2026-12-15", env={})
        with open(os.path.join(run_dir, "news_ablation_shadow.json"),
                  "w") as fh:
            json.dump({"selections_scored": 68, "rank_changed": 78,
                       "pick_changed": 2}, fh)
        with open(os.path.join(run_dir, "delta_readings_shadow.json"),
                  "w") as fh:
            json.dump({"draw_prior_diagnostic": {"n": 2694,
                                                 "logloss_gain_nats": 0.0098},
                       "clv_hierarchy": {"hierarchy_coverage": 0.2534},
                       "identity_precision_recall": {"status": "not_available"}},
                      fh)
        html = build_report.audit_live_section(run_dir=run_dir)
        self.assertIn("live ranking input", html)
        self.assertIn("no forecasting-edge claim", html)
        self.assertIn("News ablation", html)
        self.assertIn("Delta readings", html)
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT corners
        # ON and booked; honest label stays not promoted.
        # Test-change-reason (lane 119): the corners flag
        # state prints in lower case plain words with its
        # reason, at the same strength.
        self.assertIn(
            "corners flag on and not promoted, because the "
            "proof requirement is not met", html)
        # slip row with no joint_honesty gets it computed live
        legs = [dict(verdict("E%d" % i), confidence=80, odds=1.4)
                for i in range(3)]
        slip = {"name": "Top", "category": "top_5", "legs": legs,
                "leg_summaries": [], "combined_odds": 2.744,
                "hit_rate": 0.512, "note": "", "empty_reason": None,
                "joint_honesty": None}
        table = build_report.slip_table([slip], {}, display={})
        self.assertIn(
            "Chance all legs win together: simple estimate 51.2%.",
            table)
        self.assertIn(
            "Adjusted estimate 48.5% after allowing for legs moving "
            "together and for confidence being too high.", table)
        self.assertIn("Cautious lower estimate 41.3%.", table)
        self.assertIn(
            "The adjustment is interim and has not been fitted from "
            "settled results yet.", table)

    def test_slip_rank_tie_break_on_lb(self):
        import slip_builder
        a = dict(verdict("E1"), ranking_edge=5.0, lb_ev=0.10)
        b = dict(verdict("E2"), ranking_edge=5.0, lb_ev=-0.20)
        self.assertLess(slip_builder.cplus_rank_key(a),
                        slip_builder.cplus_rank_key(b))
        # no stamp (kill switch upstream) ties at the worst bound
        c = dict(verdict("E3"), ranking_edge=5.0)
        self.assertLess(slip_builder.cplus_rank_key(b),
                        slip_builder.cplus_rank_key(c))


class VerifierLowerBoundTest(unittest.TestCase):
    def test_maths_agree_across_modules(self):
        from engine.goat_verifier_swap import ev_lower_bound as eng_lb
        import verifier_agent as va
        for p, odds, fair in ((0.75, 1.85, None), (0.581, 1.85, None),
                              (0.7, 1.6, 0.59), (0.4, 2.8, 0.34)):
            expected = alw.ev_lower_bound(p, odds, fair)
            self.assertAlmostEqual(eng_lb(p, odds, fair), expected,
                                   places=4)
            block = {"probability": p, "odds": odds,
                     "implied_prob": (fair * 100 if fair else None)}
            self.assertAlmostEqual(va._swap_ev_lower_bound(block),
                                   expected, places=4)

    def _agent(self):
        import verifier_agent as va
        agent = object.__new__(va.VerifierAgent)
        agent.args = {"verifier_dir": tempfile.mkdtemp()}
        agent.verdict_hash = "x"
        agent._log = lambda *a, **k: None
        return agent

    def _swap(self, trigger="S2", prob=0.581, odds=1.85):
        return {"swap_id": "V-1", "event_id": "E1", "kind": "swap",
                "trigger": trigger,
                "original": {"market": "Home Win", "outcome": "1",
                             "odds": 2.44, "probability": 0.61},
                "swapped": {"market": "Over 2.5 Goals", "outcome": "Over",
                            "odds": odds, "probability": prob},
                "delta": {"d_combined_score": 2.8, "d_p_mm": 0.076}}

    def test_swap_only_on_lower_bound_positive(self):
        params = {"swap_min_score_gain": 2.0, "swap_min_pmm_gain": 0.04}
        agent = self._agent()
        # point EV positive (0.581*1.85-1 > 0) but lower bound <= 0
        approved, refused = agent.approve_swaps(
            [self._swap()], params, None)
        self.assertEqual((len(approved), len(refused)), (0, 1))
        # lower bound > 0 approves
        approved, refused = agent.approve_swaps(
            [self._swap(prob=0.75)], params, None)
        self.assertEqual((len(approved), len(refused)), (1, 0))
        # S4 compliance swap exempt from the edge gate
        approved, refused = agent.approve_swaps(
            [self._swap(trigger="S4")], params, None)
        self.assertEqual((len(approved), len(refused)), (1, 0))

    def test_verifier_kill_switch(self):
        params = {"swap_min_score_gain": 2.0, "swap_min_pmm_gain": 0.04}
        old = os.environ.get("GOAT_AUDIT_VERIFIER_LB")
        os.environ["GOAT_AUDIT_VERIFIER_LB"] = "0"
        try:
            approved, refused = self._agent().approve_swaps(
                [self._swap()], params, None)
        finally:
            if old is None:
                del os.environ["GOAT_AUDIT_VERIFIER_LB"]
            else:
                os.environ["GOAT_AUDIT_VERIFIER_LB"] = old
        self.assertEqual((len(approved), len(refused)), (1, 0))


if __name__ == "__main__":
    unittest.main()
