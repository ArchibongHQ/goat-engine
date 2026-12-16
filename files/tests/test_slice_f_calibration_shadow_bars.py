"""Slice F items 10-11: calibration honesty + shadow bars (16 Dec 2026).

Item 10: rung + sample beside confidence, shrink to de-vigged market
by information-test weight, no edge claim in any tier until bars
clear (7 scored days, 3,000 paired picks, paired interval, CLV
coverage). Item 11: goals-rich harm, corners and APWin stay gated
until pre-registered bars clear; no promotion, no pick change.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import audit_live_wiring as alw
import claims_policy as cp
import corners_pricing as corners
import direction_caps as dc
import goals_rich_harm_monitor as harm
import information_test as it
import promotion_bars as pb

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestEdgeClaimBars(unittest.TestCase):
    OK = {"kind": "forecasting_edge", "text": "edge in obscure leagues",
          "information_test_passed": True, "days": 7,
          "paired_picks": 3000, "paired_ci_upper": -0.001,
          "clv_coverage": 0.80}

    def test_boolean_alone_never_licenses_edge_claim(self):
        self.assertTrue(cp.check_claim(
            {"kind": "forecasting_edge", "text": "proven edge",
             "information_test_passed": True}))

    def test_full_bars_pass_each_bar_blocks(self):
        self.assertEqual(cp.check_claim(self.OK), [])
        for patch in ({"information_test_passed": False}, {"days": 6},
                      {"paired_picks": 2999},
                      {"paired_ci_upper": 0.0},
                      {"paired_ci_upper": None},
                      {"clv_coverage": 0.79}, {"clv_coverage": None}):
            self.assertTrue(cp.check_claim({**self.OK, **patch}), patch)


class TestInformationTestPassedComputed(unittest.TestCase):
    def test_bars_helper(self):
        ok, unmet = it.promotion_bars_met(
            days=7, paired_picks=3000, w_ci=[0.1, 0.4],
            brier_diff_ci=[-0.01, -0.001],
            logloss_diff_ci=[-0.02, -0.002], clv_coverage=0.80)
        self.assertTrue(ok, unmet)
        self.assertEqual(unmet, [])
        for kw in ({"days": 6}, {"paired_picks": 2999},
                   {"w_ci": [-0.1, 0.4]}, {"w_ci": None},
                   {"brier_diff_ci": [-0.01, 0.0]},
                   {"logloss_diff_ci": None}, {"clv_coverage": 0.79}):
            base = dict(days=7, paired_picks=3000, w_ci=[0.1, 0.4],
                        brier_diff_ci=[-0.01, -0.001],
                        logloss_diff_ci=[-0.02, -0.002],
                        clv_coverage=0.80)
            base.update(kw)
            ok, unmet = it.promotion_bars_met(**base)
            self.assertFalse(ok, kw)
            self.assertTrue(unmet, kw)

    def test_build_report_status_derived_not_hardcoded(self):
        rows = [{"date": "2026-12-15", "tier": "obscure",
                 "family": "totals", "p_engine": 0.6, "p_market": 0.55,
                 "p_market_raw_implied": 0.57, "y": 1,
                 "clv_log": 0.01, "profit_units": 0.8,
                 "c_hat": 60}]
        rep = it.build_report(rows, {}, resamples=10)
        self.assertFalse(rep["passed"])
        self.assertIn("3000", rep["status"])
        self.assertFalse(rep["r12_bars"]["picks_met"])
        self.assertIn("clv_met", rep["r12_bars"])
        self.assertIn("interval_met", rep["r12_bars"])
        self.assertNotIn("w-hat CI includes 0 and paired",
                         rep["status"])


class TestAuditClaimsDerived(unittest.TestCase):
    def _report(self, info, env=None):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "information_test.json"),
                      "w") as fh:
                json.dump(info, fh)
            return alw.apply_live([], run_dir=tmp, env=env or {})

    def test_no_info_no_edge_claim_and_note_says_unknown(self):
        claims = self._report({})["claims"]
        self.assertFalse(claims["edge_claim_allowed"])
        self.assertNotIn("w_hat=0", claims["note"])
        self.assertFalse(claims["corners_flag_on"])

    def test_passed_without_bars_still_blocked(self):
        claims = self._report({"passed": True, "w_hat": 0.2,
                               "overall": {"w_ci": [0.1, 0.3]}})["claims"]
        self.assertFalse(claims["edge_claim_allowed"])

    def test_corners_flag_env_reported_truthfully(self):
        claims = self._report(
            {}, env={"GOAT_BATCHC_CORNERS_NB": "1"})["claims"]
        self.assertTrue(claims["corners_flag_on"])
        self.assertIn("ON", claims["note"])


class TestShadowBars(unittest.TestCase):
    def test_registry_carries_calibration_corners_apwin_bars(self):
        reg = pb.load()
        self.assertEqual(pb.check_registry(reg), [])
        bars = {b["id"]: b for b in reg["bars"]}
        for bid in ("calibration-edge-claim", "corners-nb", "apwin-xg",
                    "p0-goals-rich"):
            self.assertIn(bid, bars)
        self.assertEqual(bars["calibration-edge-claim"]["min_days"], 7)
        self.assertEqual(
            bars["calibration-edge-claim"]["min_paired_picks"], 3000)
        self.assertEqual(bars["apwin-xg"]["min_paired_picks"], 3000)
        self.assertEqual(bars["corners-nb"]["min_days"], 7)
        good = {"days": 7, "paired_picks": 3000,
                "paired_ci_upper": -0.001, "family_share": 0.30,
                "clv_coverage": 0.85, "owner_approved": True}
        self.assertEqual(
            pb.evaluate(bars["calibration-edge-claim"], good), (True, []))
        self.assertFalse(pb.evaluate(
            bars["apwin-xg"], {**good, "paired_picks": 10})[0])

    def test_corners_default_off_and_proof_bar_fails_closed(self):
        old = os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
        try:
            self.assertFalse(corners.enabled())
        finally:
            if old is not None:
                os.environ["GOAT_BATCHC_CORNERS_NB"] = old
        self.assertFalse(corners.proof_bar_passes())
        self.assertFalse(corners.proof_bar_passes(
            held_days=6, brier=0.20, brier_implied=0.21,
            roi_pct=1.0, fair_clv_pct=1.0))

    def test_goals_rich_harm_insufficient_below_30_and_no_promotion(self):
        self.assertEqual(harm.monitor([])["status"], "INSUFFICIENT")
        with open(os.path.join(HERE, "slips_config.json")) as fh:
            cfg = json.load(fh)["global"]["goals_rich"]
        # Peter 15 Dec: priority-first live on these two only, harm
        # monitored. No further category promotion in this slice.
        self.assertEqual(sorted(cfg["promoted_categories"]),
                         ["goal_rush", "three_odds"])
        self.assertFalse(cfg["kill_switch"])

    def test_shrink_prints_rung_and_n_and_claims_no_above_market(self):
        out = dc.calibration_shrink(70, 60, w_hat=0.0,
                                    w_ci=[-0.1, 0.1],
                                    rung="identity_only", family_n=91)
        self.assertEqual(out["effective_w"], 0.0)
        self.assertEqual(out["shrunk_confidence_pct"], 60.0)
        self.assertIn("identity_only", out["printed"])
        self.assertIn("n=91", out["printed"])


if __name__ == "__main__":
    unittest.main()
