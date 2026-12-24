"""Slice F items 10-11: calibration honesty + shadow bars (16 Dec 2026).

Item 10: rung + sample beside confidence, shrink to de-vigged market
by information-test weight, no edge claim in any tier until bars
clear (7 scored days, 3,000 paired picks, paired interval, CLV
coverage). Item 11: goals-rich harm, corners and APWin stay gated
until pre-registered bars clear; no promotion, no pick change.
"""
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import audit_live_wiring as alw
import board_gate
import claims_policy as cp
import corners_pricing as corners
import direction_caps as dc
import goals_rich_harm_monitor as harm
import information_test as it
import p0_live
import promotion_bars as pb
import slip_builder

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestEdgeClaimBars(unittest.TestCase):
    OK = {"kind": "forecasting_edge", "text": "edge in obscure leagues",
          "information_test_passed": True, "days": 7, "tier": "obscure",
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
            logloss_diff_ci=[-0.02, -0.002], clv_coverage=0.80,
            family_share=0.30)
        self.assertTrue(ok, unmet)
        self.assertEqual(unmet, [])
        for kw in ({"days": 6}, {"paired_picks": 2999},
                   {"w_ci": [-0.1, 0.4]}, {"w_ci": None},
                   {"brier_diff_ci": [-0.01, 0.0]},
                   {"logloss_diff_ci": None}, {"clv_coverage": 0.79}):
            base = dict(days=7, paired_picks=3000, w_ci=[0.1, 0.4],
                        brier_diff_ci=[-0.01, -0.001],
                        logloss_diff_ci=[-0.02, -0.002],
                        clv_coverage=0.80, family_share=0.30)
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
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT supersedes flag-OFF; corners default ON, so an empty
        # env reports the flag ON (still no edge claim).
        self.assertTrue(claims["corners_flag_on"])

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

    def test_corners_default_on_and_proof_bar_fails_closed(self):
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT supersedes flag-OFF ("activate corners... it should
        # be booked"); default is ON, explicit 0 is the kill
        # switch, and the proof bar still fails closed as a label.
        old = os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
        try:
            self.assertTrue(corners.enabled())
            self.assertTrue(corners.slip_allowed())
            os.environ["GOAT_BATCHC_CORNERS_NB"] = "0"
            self.assertFalse(corners.enabled())
            self.assertFalse(corners.slip_allowed())
        finally:
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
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
        # Test-change-reason: Peter 24 Dec 2026 correction; named-list
        # goal-rich bonus in Three Odds, Enhanced and Goal Rush only.
        self.assertEqual(sorted(cfg["promoted_categories"]),
                         ["goal_rush", "three_odds", "three_odds_enhanced"])  # Peter 24 Dec named-list slips
        self.assertFalse(cfg["kill_switch"])

    def test_shrink_prints_rung_and_n_and_claims_no_above_market(self):
        out = dc.calibration_shrink(70, 60, w_hat=0.0,
                                    w_ci=[-0.1, 0.1],
                                    rung="identity_only", family_n=91)
        self.assertEqual(out["effective_w"], 0.0)
        self.assertEqual(out["shrunk_confidence_pct"], 60.0)
        self.assertIn("identity_only", out["printed"])
        self.assertIn("n=91", out["printed"])


class TestBlockFindingsFiniteTypeScope(unittest.TestCase):
    """Verifier BLOCK fixes: non-finite / wrong-type values and an
    unscoped claim must fail closed, never pass or crash."""

    OK = TestEdgeClaimBars.OK

    def test_edge_claim_rejects_nonfinite_and_wrong_types(self):
        for patch in (
                {"information_test_passed": "true"}, {"tier": ""},
                {"tier": None, "family": None, "scope": None},
                {"days": math.inf}, {"days": "7"}, {"days": True},
                {"days": 7.5}, {"paired_picks": math.inf},
                {"paired_picks": "3000"}, {"paired_picks": True},
                {"paired_ci_upper": math.nan},
                {"paired_ci_upper": -math.inf},
                {"paired_ci_upper": "-0.001"},
                {"clv_coverage": math.nan}, {"clv_coverage": math.inf},
                {"clv_coverage": 1.5}, {"clv_coverage": True}):
            self.assertTrue(cp.check_claim({**self.OK, **patch}), patch)

    def test_other_claim_kinds_reject_nonfinite_and_wrong_types(self):
        self.assertTrue(cp.check_claim(
            {"kind": "hit_rate", "text": "x", "n_per_bin": math.inf,
             "days": 7, "ci": [0.6, 0.7]}))
        self.assertTrue(cp.check_claim(
            {"kind": "hit_rate", "text": "x", "n_per_bin": 300,
             "days": "7", "ci": [0.6, 0.7]}))
        self.assertTrue(cp.check_claim(
            {"kind": "hit_rate", "text": "x", "n_per_bin": 300,
             "days": 7, "ci": [math.nan, 0.7]}))
        self.assertTrue(cp.check_claim(
            {"kind": "clv", "text": "x", "coverage": math.nan,
             "labelled_soft": True}))
        self.assertTrue(cp.check_claim(
            {"kind": "roi", "text": "x", "ci": [-math.inf, 1]}))

    def test_promotion_bars_met_rejects_nonfinite_types_inverted(self):
        base = dict(days=7, paired_picks=3000, w_ci=[0.1, 0.4],
                    brier_diff_ci=[-0.01, -0.001],
                    logloss_diff_ci=[-0.02, -0.002], clv_coverage=0.80,
                    family_share=0.30)
        self.assertTrue(it.promotion_bars_met(**base)[0])
        for kw in ({"days": math.inf}, {"days": "7"}, {"days": True},
                   {"paired_picks": math.nan},
                   {"w_ci": [math.nan, 0.4]}, {"w_ci": [0.4, 0.1]},
                   {"w_ci": [True, 0.4]}, {"w_ci": "0.1"},
                   {"brier_diff_ci": [-0.01, math.nan]},
                   {"brier_diff_ci": [-0.001, -0.01]},
                   {"logloss_diff_ci": [-0.02, -math.inf]},
                   {"clv_coverage": math.nan}, {"clv_coverage": 1.5},
                   {"family_share": 0.36}, {"family_share": math.nan},
                   {"family_share": None}):
            ok, unmet = it.promotion_bars_met(**{**base, **kw})
            self.assertFalse(ok, kw)
            self.assertTrue(unmet, kw)

    def test_evaluate_and_proof_bar_reject_nonfinite_types(self):
        bar = next(b for b in pb.load()["bars"]
                   if b["id"] == "calibration-edge-claim")
        good = {"days": 7, "paired_picks": 3000,
                "paired_ci_upper": -0.001, "family_share": 0.30,
                "clv_coverage": 0.85, "owner_approved": True}
        self.assertEqual(pb.evaluate(bar, good), (True, []))
        for patch in ({"days": math.inf}, {"days": "7"},
                      {"paired_ci_upper": math.nan},
                      {"family_share": math.nan},
                      {"family_share": None},
                      {"clv_coverage": math.nan},
                      {"owner_approved": "true"}):
            ok, reasons = pb.evaluate(bar, {**good, **patch})
            self.assertFalse(ok, patch)
            self.assertTrue(reasons, patch)
        self.assertTrue(corners.proof_bar_passes(
            held_days=7, brier=0.20, brier_implied=0.21,
            roi_pct=1.0, fair_clv_pct=1.0))
        for kw in ({"held_days": math.inf}, {"held_days": True},
                   {"brier": -math.inf}, {"roi_pct": math.inf},
                   {"fair_clv_pct": math.nan}, {"brier": "0.2"}):
            base = dict(held_days=7, brier=0.20, brier_implied=0.21,
                        roi_pct=1.0, fair_clv_pct=1.0)
            self.assertFalse(
                corners.proof_bar_passes(**{**base, **kw}), kw)


class TestBlockAuditRecomputeAndPromotionGate(unittest.TestCase):
    """Audit recomputes bars from raw numbers (recorded booleans in
    information_test.json are not proof) and promotion is gated by
    promotion_bars.evaluate / corners proof bar, scope labelled."""

    def _claims(self, info, env=None):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "information_test.json"),
                      "w") as fh:
                json.dump(info, fh)
            return alw.apply_live([], run_dir=tmp,
                                  env=env or {})["claims"]

    GOOD = {"w_hat": 0.2, "days_primary": 7, "n_primary": 3000,
            "clv_coverage_decisive": 0.85, "owner_approved": True,
            "overall": {"w_ci": [0.1, 0.4],
                        "brier_diff_ci": [-0.01, -0.001],
                        "logloss_diff_ci": [-0.02, -0.002]},
            "by_family": {"totals": {"n": 900},
                          "result": {"n": 900},
                          "btts": {"n": 900},
                          "handicap": {"n": 300}}}

    def test_forged_recorded_booleans_do_not_license_claim(self):
        claims = self._claims({
            "passed": True,
            "r12_bars": {"days_met": True, "picks_met": True,
                         "clv_met": True, "interval_met": True},
            "overall": {"w_ci": [0.1, 0.3]}})
        self.assertFalse(claims["edge_claim_allowed"])
        self.assertTrue(claims["edge_claim_unmet"])

    def test_recomputed_numbers_license_overall_scope_only(self):
        # No passed/r12_bars booleans at all: raw numbers decide.
        claims = self._claims(self.GOOD)
        self.assertTrue(claims["edge_claim_allowed"], claims)
        self.assertEqual(claims["edge_claim_scope"], "overall")
        self.assertEqual(claims["edge_claim_unmet"], [])

    def test_owner_approval_and_family_share_gate_promotion(self):
        for patch in ({"owner_approved": False},
                      {"owner_approved": "true"},
                      {"by_family": {"totals": {"n": 2000},
                                     "result": {"n": 1000}}},
                      {"by_family": {}}):
            claims = self._claims({**self.GOOD, **patch})
            self.assertFalse(claims["edge_claim_allowed"], patch)
            self.assertTrue(claims["edge_claim_unmet"], patch)

    def test_corners_flag_on_is_not_promotion_without_proof(self):
        claims = self._claims(
            {}, env={"GOAT_BATCHC_CORNERS_NB": "1"})
        self.assertTrue(claims["corners_flag_on"])
        self.assertFalse(claims["corners_promoted"])
        self.assertIn("not promoted", claims["note"])
        proof = {"corners_proof": {"held_days": 7, "brier": 0.20,
                                   "brier_implied": 0.21,
                                   "roi_pct": 1.0,
                                   "fair_clv_pct": 1.0}}
        claims = self._claims(
            proof, env={"GOAT_BATCHC_CORNERS_NB": "1"})
        self.assertTrue(claims["corners_promoted"])

    def test_apwin_promotion_gated_by_evaluate(self):
        self.assertFalse(self._claims({})["apwin_promoted"])
        good = {"apwin_promotion": {
            "days": 7, "paired_picks": 3000,
            "paired_ci_upper": -0.001, "family_share": 0.30,
            "clv_coverage": 0.85, "owner_approved": True}}
        self.assertTrue(self._claims(good)["apwin_promoted"])
        bad = {"apwin_promotion": {**good["apwin_promotion"],
                                   "paired_ci_upper": float("nan")}}
        # json round-trip keeps NaN; evaluate must reject it.
        self.assertFalse(self._claims(bad)["apwin_promoted"])


class TestCornersOnByPeterDecision(unittest.TestCase):
    """Test-change-reason: Peter 16 Dec 2026 09:23 WAT supersedes
    the flag-OFF / proof-bar gate ("Do not flag off, activate
    corners. Most fixtures come with corner data. We have the
    data, so it should be booked."). Every duplicate gate path
    (board_gate, slip_builder, p0_live, validator) now releases
    corners legs on the flag alone (default ON); only the
    explicit kill switch (0/false/no/off) blocks them, even with
    a passing proof record. The proof bar survives as the honest
    promotion label only: a recorded boolean or failing metrics
    never read as promoted, and booking is not blocked.
    """

    GOOD = {"held_days": 7, "brier": 0.20, "brier_implied": 0.21,
            "roi_pct": 1.0, "fair_clv_pct": 1.0}
    VERDICT = {"eventId": "sr:match:9001", "home": "H", "away": "A",
               "league": "Test League", "level": "Senior",
               "verdict": "SELECTION",
               "market": "Corners - Over/Under",
               "market_family": "corners", "market_id": "166",
               "specifier": "total=6.5", "outcome": "Over 6.5",
               "odds": 1.90, "confidence": 60.0, "value_edge": 10.0}

    def _gates(self, record, flag="1"):
        """(slip_allowed, board_gate, slip_builder, p0_live,
        eligibility) under flag + recorded proof `record`
        (None = no record file at all)."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "corners_proof.json")
            if record is not None:
                with open(path, "w") as fh:
                    json.dump(record, fh)
            env = {"GOAT_BATCHC_CORNERS_NB": flag,
                   "GOAT_CORNERS_PROOF_FILE": path}
            old = {k: os.environ.get(k) for k in env}
            os.environ.update(env)
            try:
                return (corners.slip_allowed(),
                        board_gate._corners_flag_on(),
                        slip_builder.corners_flag_on(),
                        p0_live._corners_flag_on(env),
                        slip_builder.eligibility(
                            dict(self.VERDICT),
                            slip_builder.load_config()))
            finally:
                for k, v in old.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

    def test_flag_on_alone_slips_corners(self):
        # No proof record at all: booked anyway (Peter decision),
        # on every duplicate gate path.
        allowed, bg, sb, p0, elig = self._gates(None)
        self.assertTrue(allowed)
        self.assertTrue(bg)
        self.assertTrue(sb)
        self.assertTrue(p0)
        self.assertTrue(elig[0], elig)

    def test_kill_switch_blocks_even_with_passing_proof(self):
        for flag in ("0", "false", "no", "off"):
            allowed, bg, sb, p0, elig = self._gates(
                {"corners_proof": self.GOOD}, flag=flag)
            self.assertFalse(allowed, flag)
            self.assertFalse(bg, flag)
            self.assertFalse(sb, flag)
            self.assertFalse(p0, flag)
            self.assertEqual(elig, (False, "corners_flag_off"), flag)

    def test_failing_proof_slips_but_never_reads_promoted(self):
        for record in ({"passed": True},
                       {"corners_proof": {"passed": True}},
                       {"corners_proof": {**self.GOOD,
                                          "roi_pct": -4.4}},
                       {"corners_proof": {**self.GOOD,
                                          "held_days": 6}},
                       "not a dict"):
            allowed, bg, sb, p0, elig = self._gates(record)
            # Booking not blocked by the unmet bar (Peter decision);
            # the promotion label still fails closed on the record.
            self.assertTrue(allowed, record)
            self.assertTrue(bg, record)
            self.assertTrue(sb, record)
            self.assertTrue(p0, record)
            self.assertTrue(elig[0], record)
            self.assertFalse(
                corners.recorded_proof_passes(proof=record)
                if isinstance(record, dict) else False, record)

    def test_flag_and_recorded_passing_proof_release(self):
        allowed, bg, sb, p0, elig = self._gates(
            {"corners_proof": self.GOOD})
        self.assertTrue(allowed)
        self.assertTrue(bg)
        self.assertTrue(sb)
        self.assertTrue(p0)
        self.assertTrue(elig[0], elig)
        # Passing proof with the kill switch set still slips
        # nothing: the explicit OFF wins over the record.
        allowed, bg, sb, p0, elig = self._gates(
            {"corners_proof": self.GOOD}, flag="0")
        self.assertFalse(allowed)
        self.assertFalse(bg)
        self.assertFalse(sb)
        self.assertFalse(p0)
        self.assertEqual(elig, (False, "corners_flag_off"))

    def test_no_duplicate_env_reads_in_gate_paths(self):
        # One definition (corners_pricing); every duplicate path
        # delegates, so no gate module reads the flag env itself.
        for name in ("board_gate.py", "slip_builder.py",
                     "p0_live.py", "validate_board.py",
                     "audit_live_wiring.py"):
            with open(os.path.join(HERE, name)) as fh:
                src = fh.read()
            self.assertNotIn(
                'environ.get("GOAT_BATCHC_CORNERS_NB"', src, name)
            self.assertNotIn(
                ".get(\n        \"GOAT_BATCHC_CORNERS_NB\"", src, name)


if __name__ == "__main__":
    unittest.main()
